import importlib
import sys
import time

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow, QLineEdit, QMessageBox, QPushButton

import app_logging
import error_dialog
import screens
from db import authenticate

log = app_logging.get("main")
SETTINGS_ORG, SETTINGS_APP = "EnglishSpelling", "EnglishApp"
MIN_WINDOW = (1024, 768)  # минимальный размер окна по требованиям

SCREEN_TITLES = {
    "login": "Вход", "registration": "Регистрация", "twofa": "Код подтверждения", "user_main": "Проверка", "user_exercise": "Упражнения",
    "user_history": "История", "user_progress": "Прогресс", "prepod_results": "Результаты", "prepod_rule": "Правила",
    "prepod_exercise": "Упражнения", "prepod_import": "Импорт/Экспорт", "prepod_trash": "Корзина", "admin_main": "Главная",
    "admin_edit_user": "Пользователи", "admin_results": "Результаты", "admin_rule": "Справочники", "admin_copies": "Копии",
    "admin_logs": "Журналы", "admin_api": "Внешнее API", "admin_trash_users": "Корзина", "admin_trash_rule": "Корзина",
}
ROLE_TITLES = {"user": "Ученик", "prepod": "Преподаватель", "admin": "Администратор"}

SCREENS = {
    "login": "ui_log",
    "registration": "ui_registration",
    "twofa": "ui_2fa",

    "user_main": "ui_user_main",
    "user_exercise": "ui_user_exercise",
    "user_history": "ui_user_history",
    "user_progress": "ui_user_progress",
    "user_export": "ui_user_export",

    "prepod_results": "ui_prepod_results",
    "prepod_rule": "ui_prepod_rule",
    "prepod_exercise": "ui_prepod_exercise",
    "prepod_import": "ui_prepod_import",
    "prepod_trash": "ui_prepod_trash",

    "admin_main": "ui_admin_main",
    "admin_edit_user": "ui_admin_edit_user",
    "admin_results": "ui_admin_results",
    "admin_rule": "ui_admin_rule",
    "admin_copies": "ui_admin_copies",
    "admin_logs": "ui_admin_logs",
    "admin_api": "ui_admin_api",
    "admin_trash_users": "ui_admin_trash_users",
    "admin_trash_rule": "ui_admin_trash_rule",
    "admin_export": "ui_admin_export",
}

START_SCREEN = {
    "admin": "admin_main",
    "prepod": "prepod_results",
    "user": "user_main",
}

SIDEBAR = {
    "user": {
        "Проверка": "user_main",
        "Упражнения": "user_exercise",
        "История": "user_history",
        "Прогресс": "user_progress",
    },
    "prepod": {
        "Результаты": "prepod_results",
        "Правила": "prepod_rule",
        "Упражнения": "prepod_exercise",
        "Импорт/Экспорт": "prepod_import",
    },
    "admin": {
        "Главная": "admin_main",
        "Пользователи": "admin_edit_user",
        "Результаты": "admin_results",
        "Справочники": "admin_rule",
        "Копии": "admin_copies",
        "Журналы": "admin_logs",
        "API": "admin_api",
    },
}


EXTRA = {
    "user_history": {"Экспорт": "user_export"},
    "user_progress": {"Экспорт": "user_export"},
    "prepod_rule": {"button_trash": "prepod_trash"},
    "prepod_exercise": {"button_trash": "prepod_trash"},
    "admin_edit_user": {"Экспорт": "admin_export", "button_trash": "admin_trash_users"},
    "admin_rule": {"button_trash": "admin_trash_rule"},
    "admin_results": {"Экспорт": "admin_export"},
    "admin_logs": {"Экспорт": "admin_export"},
}

DIALOGS = {"user_export", "admin_export"}


class Navigator:
    def __init__(self):
        self.window = None
        self.dialog = None
        self.login = ""
        self.full_name = ""
        self.user = None
        self.current_key = None
        self.dialog_origin = None  #экран, с которого открыт диалог экспорта
        self.history, self.hist_pos = [], -1  # история переходов (назад/вперёд)

    def _build(self, key, parent=None):
        module = importlib.import_module(SCREENS[key])
        win = QMainWindow(parent)
        win.ui = module.Ui_MainWindow()
        win.ui.setupUi(win)
        self._wire(win, key)
        return win

    def _save_geometry(self, win):
        if win is not None:
            QSettings(SETTINGS_ORG, SETTINGS_APP).setValue("geometry", win.saveGeometry())

    def go(self, key, _history=False):
        if self.dialog:
            self.dialog.close()
            self.dialog = None

        new = self._build(key)
        self.current_key = key
        if self.user is None:
            self.history, self.hist_pos = [], -1
        elif not _history and (not self.history or self.history[self.hist_pos] != key):
            self.history = self.history[: self.hist_pos + 1] + [key]
            self.hist_pos = len(self.history) - 1
        old = self.window
        new.setMinimumSize(*MIN_WINDOW)

        if old is not None:
            new.resize(old.size())
            new.move(old.pos())
        else:  #первый запуск: размер и положение, сохранённые при прошлом закрытии (в т.ч. на другом мониторе)
            saved = QSettings(SETTINGS_ORG, SETTINGS_APP).value("geometry")
            if saved is not None:
                new.restoreGeometry(saved)
        self.window = new
        if old is not None and old.isMaximized():
            new.showMaximized()
        else:
            new.show()
        if old is not None:
            self._save_geometry(old)
            old.close()

    def open_dialog(self, key):
        if self.dialog:
            self.dialog.close()
        self.dialog_origin = self.current_key
        self.dialog = self._build(key, parent=self.window)
        self.dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.dialog.show()

    def _wire(self, win, key):
        ui = win.ui

        if key == "login":
            ui.pushButton.clicked.connect(lambda: self.try_login(win))
            ui.lineEdit_3.returnPressed.connect(lambda: self.try_login(win))
            ui.lineEdit_4.returnPressed.connect(lambda: self.try_login(win))
            ui.lineEdit_4.setEchoMode(QLineEdit.EchoMode.Password)  # пароль точками
            ui.pushButton_2.clicked.connect(lambda: self.go("registration"))
            return

        if key == "registration":
            ui.pushButton.clicked.connect(screens.slot(win, lambda: screens.try_register(self, win)))
            ui.pushButton_2.clicked.connect(lambda: self.go("login"))
            return

        role = key.split("_")[0]
        sidebar = SIDEBAR.get(role, {})
        extra = EXTRA.get(key, {})

        for btn in win.findChildren(QPushButton):
            text, name = btn.text(), btn.objectName()

            if text == "Выйти":
                btn.clicked.connect(self.logout)
                continue

            target = extra.get(name) or extra.get(text) or sidebar.get(text)
            if not target or target == key:
                continue
            if target in DIALOGS:
                btn.clicked.connect(lambda checked=False, k=target: self.open_dialog(k))
            else:
                btn.clicked.connect(lambda checked=False, k=target: self.go(k))

        if sidebar and hasattr(ui, "label_6"):
            ui.label_6.setText(self.full_name)

        screens.setup(self, win, key)  #данные из БД на экране

    def try_login(self, win):
        login = win.ui.lineEdit_3.text().strip()
        password = win.ui.lineEdit_4.text()

        if not login or not password:
            QMessageBox.warning(win, "Вход", "Введите логин и пароль.")
            return

        try:
            user, error = authenticate(login, password)
        except Exception as e:
            log.exception("Не удалось проверить логин и пароль")
            error_dialog.show_error(win, e)
            return

        if error:
            log.warning("Неудачная попытка входа: login=%s, причина: %s", login, error)
            QMessageBox.warning(win, "Вход", error)
            win.ui.lineEdit_4.clear()
            return

        self.finish_login(win, user)

    def finish_login(self, win, user):
        self.user = user
        self.login = user["login"]
        self.full_name = user["full_name"]
        log.info("Вход выполнен: user_id=%s, роль=%s", user["id"], user["role"])
        self.go(START_SCREEN[user["role"]])

    def logout(self):
        log.info("Выход из приложения: user_id=%s", self.user["id"] if self.user else None)
        self.user = None
        self.login = ""
        self.full_name = ""
        self.go("login")


def main():
    app_logging.setup()
    # масштабирование без округления: чёткое окно на мониторах с дробным масштабом (125%, 150%)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    started = time.monotonic()
    app = QApplication(sys.argv)
    app_logging.install_excepthook(lambda exc: error_dialog.show_error(None, exc))
    applied = migrate.apply_pending()  
    if applied:
        log.info("Применены миграции БД: %s", ", ".join(applied))
    nav = Navigator()
    app.aboutToQuit.connect(lambda: nav._save_geometry(nav.window))
    nav.go("login")
    log.info("Приложение запущено за %.2f с", time.monotonic() - started)
    code = app.exec()
    log.info("Приложение закрыто")
    sys.exit(code)


if __name__ == "__main__":
    main()
