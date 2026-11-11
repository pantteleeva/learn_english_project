import configparser
import functools
import os
import re
import smtplib
import socket
import ssl
from email.message import EmailMessage
from pathlib import Path

import app_logging
import paths

log = app_logging.get("mail")
CONFIG_PATH = paths.DATA_DIR / "mail_config.ini"

DEMO_DOMAINS = {"example.com", "example.org", "example.net", "localhost"}
DEMO_SUFFIXES = (".test", ".example", ".invalid", ".localhost")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+)$")


def load_config():
    cp = configparser.ConfigParser()
    if CONFIG_PATH.exists():
        cp.read(CONFIG_PATH, encoding="utf-8")
    sec = cp["smtp"] if cp.has_section("smtp") else {}

    def get(key, env, default=""):
        return os.environ.get(env) or sec.get(key, default) or default

    cfg = {
        "host": get("host", "MAIL_HOST"),
        "port": int(get("port", "MAIL_PORT", "587") or 587),
        "user": get("user", "MAIL_USER"),
        "password": get("password", "MAIL_PASSWORD"),
        "from_addr": get("from_addr", "MAIL_FROM"),
        "security": get("security", "MAIL_SECURITY", "starttls").lower(),
        "fallback_to": get("fallback_to", "MAIL_FALLBACK_TO"),
        "redirect_to": get("redirect_to", "MAIL_REDIRECT_TO"),
        "debug_show_code": get("debug_show_code", "MAIL_DEBUG_SHOW_CODE", "no").lower() in ("1", "yes", "true", "да"),
        "twofa_roles": [r.strip() for r in get("twofa_roles", "MAIL_TWOFA_ROLES", "user,prepod,admin").split(",") if r.strip()],
    }
    if not cfg["from_addr"]:
        cfg["from_addr"] = cfg["user"]
    return cfg


def is_demo_email(addr):
    domain = addr.rsplit("@", 1)[-1].strip().lower()
    return domain in DEMO_DOMAINS or domain.endswith(DEMO_SUFFIXES)


def mask_email(addr):
    name, _, domain = addr.partition("@")
    return (name[:1] + "***@" + domain) if name else addr


def smtp_configured(cfg):
    return bool(cfg["host"] and cfg["from_addr"])


@functools.lru_cache(maxsize=256)
def domain_accepts_mail(domain):
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        dns = None
    if dns is not None:
        resolver = dns.resolver.Resolver()
        resolver.lifetime = 4
        try:
            if len(resolver.resolve(domain, "MX")) > 0:
                return True
        except dns.resolver.NXDOMAIN:
            return False
        except dns.resolver.NoAnswer:
            pass
        except (dns.exception.Timeout, dns.resolver.NoNameservers):
            return None
        except Exception:
            return None
    try:
        socket.getaddrinfo(domain, None)
        return True
    except socket.gaierror as e:
        return False if e.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -5)) else None
    except OSError:
        return None


def is_real_email(addr):
    m = EMAIL_RE.match(addr.strip())
    if not m or is_demo_email(addr):
        return False
    return domain_accepts_mail(m.group(1).lower()) is not False


PURPOSE_TEXT = {"login": "входа в приложение", "register": "подтверждения регистрации",
                "reset": "восстановления пароля"}


def _send(cfg, to_addr, code, purpose, note):
    msg = EmailMessage()
    msg["Subject"] = f"Код подтверждения: {code}"
    msg["From"] = cfg["from_addr"]
    msg["To"] = to_addr
    msg.set_content(
        f"Ваш код для {PURPOSE_TEXT.get(purpose, 'подтверждения')}: {code}\n\n"
        f"Код действует 10 минут. Никому его не сообщайте.{note}\n\n"
        "Если вы не запрашивали код, просто проигнорируйте это письмо."
    )
    try:
        if cfg["security"] == "ssl":
            server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=15, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
        with server:
            server.ehlo()
            if cfg["security"] == "starttls":
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
            if cfg["user"]:
                server.login(cfg["user"], cfg["password"])
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("Почтовый сервер отклонил логин или пароль. Для Gmail, Яндекса и Mail.ru нужен "
                         "пароль приложения, а не обычный пароль от почты.") from None
    except smtplib.SMTPRecipientsRefused:
        raise
    except (OSError, smtplib.SMTPException) as e:
        raise ValueError(f"Не удалось отправить письмо: {e}") from None


def deliver_code(email, code, purpose, login=""):
    cfg = load_config()
    email = email.strip()
    redirect, fallback = cfg["redirect_to"], cfg["fallback_to"]
    real = is_real_email(email)

    if redirect:
        target, used_fallback = redirect, False
    elif real:
        target, used_fallback = email, False
    elif fallback:
        target, used_fallback = fallback, True
    elif is_demo_email(email):
        return {"sent_to": None, "demo_code": code, "fallback": False, "reason": "demo"}
    else:
        log.warning("Адрес %s не прошёл проверку, резервный адрес не задан", email)
        raise ValueError("Не удалось найти почтовый сервер для этого адреса. Проверьте, что адрес указан верно.")

    if not smtp_configured(cfg):
        if cfg["debug_show_code"]:
            return {"sent_to": None, "demo_code": code, "fallback": used_fallback, "reason": "debug"}
        raise ValueError("Почта для отправки кодов не настроена. Заполните файл mail_config.ini "
                         "(образец: mail_config.example.ini).")

    def note_for(to):
        if redirect or to != email:
            return f"\nАккаунт: {login or '—'}, адрес пользователя: {email}"
        return ""

    try:
        _send(cfg, target, code, purpose, note_for(target))
    except smtplib.SMTPRecipientsRefused:
        if not fallback or target == fallback:
            raise ValueError("Почтовый сервер не принял адрес получателя: такого ящика, скорее всего, нет.") from None
        target, used_fallback = fallback, True
        _send(cfg, target, code, purpose, note_for(target))
    if used_fallback:
        log.warning("Адрес %s недоступен для писем, код (%s) отправлен на резервный адрес %s", email, purpose, target)
    else:
        log.info("Код (%s) отправлен на %s", purpose, target)
    return {"sent_to": target, "demo_code": None, "fallback": used_fallback, "reason": "sent"}
