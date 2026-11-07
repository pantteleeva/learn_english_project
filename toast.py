from collections import deque
from datetime import datetime

import i18n
from PySide6.QtCore import QPropertyAnimation, QTimer, Qt
from PySide6.QtWidgets import (QDialog, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QVBoxLayout)

JOURNAL = deque(maxlen=200)  
TRAY = None  
ENABLED = {"success", "info", "warning", "error"} 
LIFETIME_MS = 5000
STYLES = {
    "success": ("#1B5E20", "#E8F5E9"), "info": ("#9B1C1C", "#FDECEC"),
    "warning": ("#8A5A00", "#FFF4DB"), "error": ("#B71C1C", "#FDE0E0"),
}


def configure(types_csv):
    if types_csv:
        ENABLED.clear()
        ENABLED.update(t.strip() for t in types_csv.split(",") if t.strip())


class Toast(QLabel):
    def __init__(self, window, text, kind):
        super().__init__(text, window)
        fg, bg = STYLES.get(kind, STYLES["info"])
        self.setWordWrap(True)
        self.setMaximumWidth(360)
        self.setStyleSheet(f"background: {bg}; color: {fg}; border: 2px solid {fg}; border-radius: 12px; "
                           "padding: 10px 14px; font-size: 10pt; font-weight: bold;")
        self.adjustSize()
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._window = window
        stack = getattr(window, "_toasts", None)
        if stack is None:
            stack = window._toasts = []
        y = window.height() - 20
        for t in stack:
            y -= t.height() + 8
        self.move(window.width() - self.width() - 20, y - self.height())
        stack.append(self)
        self.show()
        self.raise_()
        QTimer.singleShot(LIFETIME_MS, self._fade)

    def _fade(self):
        anim = QPropertyAnimation(self._effect, b"opacity", self)
        anim.setDuration(400)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.finished.connect(self._remove)
        anim.start()
        self._anim = anim

    def _remove(self):
        stack = getattr(self._window, "_toasts", [])
        if self in stack:
            stack.remove(self)
        self.deleteLater()


def notify(window, text, kind="info"):
    text = i18n.translate(text)
    JOURNAL.appendleft((datetime.now(), kind, text))
    if TRAY is not None and kind in ENABLED and window is not None and not window.isActiveWindow():
        TRAY.showMessage("English", text)  
    if kind in ENABLED and window is not None:
        try:
            Toast(window, text, kind)
        except RuntimeError:
            pass


def show_journal(parent):
    dlg = QDialog(parent)
    dlg.setWindowTitle("Журнал уведомлений")
    dlg.resize(560, 380)
    layout = QVBoxLayout(dlg)
    lst = QListWidget()
    names = {"success": "✔", "info": "ℹ", "warning": "⚠", "error": "✖"}
    for when, kind, text in JOURNAL:
        lst.addItem(f"{when:%H:%M:%S}  {names.get(kind, '')}  {text.replace(chr(10), ' ')}")
    if not JOURNAL:
        lst.addItem("Уведомлений в этом сеансе пока не было.")
    layout.addWidget(lst)
    row = QHBoxLayout()
    clear = QPushButton("Очистить")
    close = QPushButton("Закрыть")
    clear.clicked.connect(lambda: (JOURNAL.clear(), lst.clear()))
    close.clicked.connect(dlg.accept)
    row.addStretch()
    row.addWidget(clear)
    row.addWidget(close)
    layout.addLayout(row)
    dlg.exec()
