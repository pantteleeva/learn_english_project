import json
import logging
import os
import re
import sys
import traceback
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path

import paths

LOG_DIR = paths.DATA_DIR / "logs"
LOG_FILE = LOG_DIR / "app.log"
BACKUPS = 5
LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"]

_EMAIL = re.compile(r"([A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]*@([A-Za-z0-9.\-]+)")
_SECRET = re.compile(r"(?i)\b(password|passwd|пароль|api[_-]?key|token|secret|код)\b(\s*[=:]\s*)(\S+)")


def mask(text):
    text = _EMAIL.sub(r"\1***@\2", str(text))
    return _SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {
            "time": datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": mask(record.getMessage()),
        }
        if record.exc_info:
            data["exception"] = mask("".join(traceback.format_exception(*record.exc_info)))
        return json.dumps(data, ensure_ascii=False)


def setup(level=None):
    root = logging.getLogger("app")
    if root.handlers:
        return root
    name = (level or os.environ.get("APP_LOG_LEVEL") or "INFO").upper()
    root.setLevel(getattr(logging, name, logging.INFO))
    root.propagate = False
    try:
        LOG_DIR.mkdir(exist_ok=True)
        handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=BACKUPS, encoding="utf-8")
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
    except OSError:  # папка только для чтения: приложение должно работать и без журнала
        root.addHandler(logging.NullHandler())
    return root


def get(name):
    return logging.getLogger(f"app.{name}")


def install_excepthook(on_error=None):
    def hook(exc_type, exc, tb):
        logging.getLogger("app").error("Необработанное исключение", exc_info=(exc_type, exc, tb))
        if on_error is not None and not issubclass(exc_type, KeyboardInterrupt):
            try:
                on_error(exc)
            except Exception:   
                pass
        sys.__excepthook__(exc_type, exc, tb)
    sys.excepthook = hook


def read_log(limit=1000, level=None, days=None):
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S") if days else None
    files = [LOG_FILE] + [LOG_FILE.with_name(f"app.log.{i}") for i in range(1, BACKUPS + 1)]
    out = []
    for path in files:
        if not path.exists():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if level and d.get("level") != level:
                continue
            if since and d.get("time", "") < since:
                return out  # дальше только более старые записи
            msg = d.get("message", "")
            if d.get("exception"):
                msg += " | " + d["exception"].strip().splitlines()[-1]
            out.append((d.get("time", ""), d.get("level", ""), d.get("logger", "").replace("app.", "", 1), msg))
            if len(out) >= limit:
                return out
    return out
