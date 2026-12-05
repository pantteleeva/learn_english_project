# -*- mode: python ; coding: utf-8 -*-
import glob
import os
from PyInstaller.utils.hooks import collect_submodules

ui_modules = [os.path.splitext(p)[0] for p in glob.glob("ui_*.py")]
hidden = (collect_submodules("sqlalchemy.dialects.mysql") + ui_modules + [
    "pymysql", "argon2", "bcrypt", "edge_tts", "keyring.backends", "openpyxl", "reportlab", "dns.resolver", "cryptography",
    "PySide6.QtCharts", "PySide6.QtMultimedia", "PySide6.QtTextToSpeech",
])

a = Analysis(
    ["main.py"], pathex=["."],
    datas=[("samples", "samples"), ("db_config.ini", ".")],
    hiddenimports=hidden, hookspath=[], runtime_hooks=[], excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EnglishSpelling", console=False, debug=False)
coll = COLLECT(exe, a.binaries, a.datas, name="EnglishSpelling")
