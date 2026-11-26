import app_logging
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from sqlalchemy import text

from db import SessionLocal, write_audit


def _get(url, key, timeout):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "english-spelling-app"})
    if key:
        req.add_header("X-Api-Key", key)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")


def check_connection(base_url, key, timeout, probe="hello"):
    if not base_url.lower().startswith(("http://", "https://")):
        return False, "Адрес API должен начинаться с http:// или https://"
    url = base_url + urllib.parse.quote(probe)
    try:
        status, _ = _get(url, key, timeout)
        return True, f"Подключение работает (код ответа {status})."
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, f"Ошибка ключа API (код {e.code})."
        if e.code == 404:
            return True, "Сервер отвечает (тестовое слово не найдено, но подключение есть)."
        return False, f"Сервер вернул ошибку {e.code}."
    except TimeoutError:
        return False, "Превышено время ожидания ответа."
    except urllib.error.URLError as e:
        return False, f"Нет связи с сервером: {e.reason}"
    except Exception as e:
        return False, f"Ошибка запроса: {e}"


def refresh_cache(actor, settings, limit=20):
    base = settings.get("api_url", "")
    timeout = int(settings.get("api_timeout") or 10)
    retries = max(int(settings.get("api_retries") or 1), 1)
    ttl = int(settings.get("cache_ttl_days") or 7)
    key = settings.get("api_key", "")
    with SessionLocal() as s:
        words = [r[0] for r in s.execute(text(
            "SELECT w.spelling FROM word w LEFT JOIN api_cache c ON c.type = 'dictionary' AND c.request_key = w.spelling "
            "WHERE c.id IS NULL OR c.status = 'stale' OR c.fetched_at < DATE_SUB(NOW(), INTERVAL c.ttl_days DAY) "
            "ORDER BY w.spelling LIMIT :n"), {"n": limit}).all()]
    ok = fail = 0
    for w in words:
        body = None
        for _ in range(retries):
            try:
                _, body = _get(base + urllib.parse.quote(w), key, timeout)
                json.loads(body)
                break
            except Exception:
                body = None
        if body is None:
            fail += 1
            continue
        with SessionLocal.begin() as s:
            s.execute(text(
                "INSERT INTO api_cache (type, request_key, response, ttl_days, status) VALUES ('dictionary', :k, :r, :t, 'actual') "
                "ON DUPLICATE KEY UPDATE response = :r, fetched_at = NOW(), ttl_days = :t, status = 'actual'"),
                {"k": w, "r": body, "t": ttl})
        ok += 1
    with SessionLocal.begin() as s:
        write_audit(s, actor, "refresh_cache", "api_cache", new={"updated": ok, "failed": fail})
    return ok, fail


log = app_logging.get("api")


class ApiError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def languagetool_check(url, content, language="en-US", timeout=10, retries=2):
    data = urllib.parse.urlencode({"text": content, "language": language}).encode("utf-8")
    last = ApiError("network", "Нет связи с сервером проверки.")
    started = time.monotonic()
    host = urllib.parse.urlparse(url).netloc
    for attempt in range(min(max(retries, 1), 3)):
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Accept": "application/json", "User-Agent": "english-spelling-app",
            "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                result = json.loads(resp.read().decode("utf-8", "replace"))
                log.info("Проверка текста (%s): %s замечаний, %.2f с, попытка %s",
                         host, len(result.get("matches", [])), time.monotonic() - started, attempt + 1)
                return result
        except urllib.error.HTTPError as e:
            log.warning("Проверка текста (%s): ответ сервера %s", host, e.code)
            if e.code == 429:
                raise ApiError("rate", "Превышен лимит публичного API (20 запросов в минуту). Подождите минуту "
                                       "или укажите адрес собственного сервера LanguageTool.") from None
            if e.code in (400, 413):
                raise ApiError("bad", "Сервер не принял текст (слишком длинный или неверный язык).") from None
            last = ApiError("server", f"Сервер проверки вернул ошибку {e.code}.")
        except (TimeoutError, socket.timeout):
            last = ApiError("timeout", "Сервер проверки не ответил вовремя.")
        except urllib.error.URLError as e:
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                last = ApiError("timeout", "Сервер проверки не ответил вовремя.")
            else:
                last = ApiError("network", f"Нет связи с сервером проверки: {e.reason}")
        except json.JSONDecodeError:
            last = ApiError("bad", "Ответ сервера проверки не похож на JSON.")
        log.warning("Проверка текста (%s): попытка %s не удалась: %s", host, attempt + 1, last)
        time.sleep(0.5 * (attempt + 1))
    raise last
