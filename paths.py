import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))

if FROZEN:
    exe_dir = Path(sys.executable).resolve().parent
    if (exe_dir / "portable.flag").exists():
        DATA_DIR = exe_dir / "data"
    elif os.name == "nt":
        DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "EnglishSpelling"
    else:
        DATA_DIR = Path.home() / ".englishspelling"
else:
    DATA_DIR = Path(__file__).resolve().parent

try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass
