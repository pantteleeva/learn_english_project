import traceback

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox

import app_logging


def describe(exc):
    """(код, короткое объяснение) - аналоги «503» и «500» для настольного приложения."""
    text = f"{type(exc).__name__} {exc}"
    if any(w in text for w in ("OperationalError", "Can't connect", "2003", "2013", "Lost connection", "gone away")):
        return "E503", "Нет связи с базой данных. Проверьте, что сервер MySQL запущен и параметры подключения в db.py верны."
    if "Access denied" in text or "1045" in text:
        return "E403", "База данных отклонила логин или пароль. Проверьте DB_USER и DB_PASSWORD в db.py."
    if "PermissionError" in text:
        return "E403", "Нет доступа к файлу или папке. Выберите другое место или запустите приложение с нужными правами."
    return "E500", "Внутренняя ошибка приложения."


def show_error(parent, exc):
    code, short = describe(exc)
    details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle("Что-то пошло не так")
    box.setText(f"Не удалось выполнить действие. Код ошибки: {code}")
    box.setInformativeText(
        f"{short}\n\nЧто можно сделать:\n• повторить действие;\n• перезапустить приложение;\n"
        f"• если ошибка повторяется, передайте администратору файл журнала:\n{app_logging.LOG_FILE}")
    box.setDetailedText(details)
    copy_btn = box.addButton("Копировать подробности", QMessageBox.ButtonRole.ActionRole)
    folder_btn = box.addButton("Открыть папку журнала", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Ok)
    box.exec()
    clicked = box.clickedButton()
    if clicked is copy_btn:
        QApplication.clipboard().setText(app_logging.mask(f"{code}: {exc}\n\n{details}"))
    elif clicked is folder_btn:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(app_logging.LOG_DIR)))
