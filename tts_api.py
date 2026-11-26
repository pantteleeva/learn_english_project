import asyncio
import hashlib
import tempfile
from pathlib import Path

import app_logging

log = app_logging.get("tts")
CACHE_DIR = Path(tempfile.gettempdir()) / "english_app_tts"
DEFAULT_VOICE = "en-US-AriaNeural"
MAX_CHARS = 5000


class TtsError(Exception):
    pass


def cache_path(text, voice):
    key = hashlib.sha256(f"{voice}\n{text}".encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{key}.mp3"


def synthesize(text, voice, path, rate="-10%"):
    try:
        import edge_tts
    except ImportError:
        raise TtsError("Не установлена библиотека edge-tts (pip install edge-tts).") from None
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    timeout = min(120, 20 + len(text) // 40)

    async def run():
        await asyncio.wait_for(edge_tts.Communicate(text, voice, rate=rate).save(str(part)), timeout)

    try:
        asyncio.run(run())
    except asyncio.TimeoutError:
        part.unlink(missing_ok=True)
        log.warning("Озвучка: сервер не ответил за %s с", timeout)
        raise TtsError("Сервер озвучки не ответил вовремя.") from None
    except Exception as e:
        part.unlink(missing_ok=True)
        log.warning("Озвучка: ошибка сервиса: %s", e)
        raise TtsError(f"Не удалось получить озвучку: {e}") from None
    if not part.exists() or part.stat().st_size == 0:
        part.unlink(missing_ok=True)
        raise TtsError("Сервер озвучки вернул пустой звук.")
    part.replace(path)
    return path
