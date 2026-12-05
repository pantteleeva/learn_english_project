
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QLineEdit, QPushButton, QTextEdit

DEFAULTS = {
    "save": "Ctrl+S",
    "search": "Ctrl+F",
    "refresh": "F5",
    "export": "Ctrl+E",
    "import": "Ctrl+I",
    "journal": "Ctrl+Shift+N",
}
PREFIXES = {
    "save": ("сохранить",),
    "refresh": ("обновить", "найти", "применить", "показать"),
    "export": ("экспорт",),
    "import": ("импорт",),
}
NO_SEARCH_SCREENS = {"login", "registration", "twofa"}


def _click(win, prefixes):
    for btn in win.findChildren(QPushButton):
        if btn.isVisible() and btn.isEnabled() and btn.text().strip().lower().startswith(prefixes):
            btn.click()
            return True
    return False


def _focus_search(win, screen_key):
    if screen_key in NO_SEARCH_SCREENS:
        return False
    for name in ("lineEdit_3", "lineEdit"):
        w = getattr(getattr(win, "ui", None), name, None)
        if isinstance(w, QLineEdit) and w.isVisible() and w.echoMode() == QLineEdit.EchoMode.Normal:
            w.setFocus()
            w.selectAll()
            return True
    w = getattr(getattr(win, "ui", None), "textEdit", None)
    if isinstance(w, QTextEdit):
        w.setFocus()
        return True
    return False


def _save_text(win):
    edit = getattr(getattr(win, "ui", None), "textEdit", None)
    if not isinstance(edit, QTextEdit) or not edit.toPlainText().strip():
        return False
    path, _ = QFileDialog.getSaveFileName(win, "Сохранить текст", "text.txt", "Текст (*.txt)")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            f.write(edit.toPlainText())
    return True


def install(win, screen_key, on_journal):
    win._shortcuts = []

    def add(action, handler):
        sc = QShortcut(QKeySequence(DEFAULTS[action]), win)
        sc.activated.connect(handler)
        win._shortcuts.append(sc)

    add("search", lambda: _focus_search(win, screen_key))
    add("journal", on_journal)
    for action, prefixes in PREFIXES.items():
        if action == "save":
            add(action, lambda p=prefixes: _click(win, p) or _save_text(win))
        else:
            add(action, lambda p=prefixes: _click(win, p))
