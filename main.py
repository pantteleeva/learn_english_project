import importlib
import platform
import socket
import sys
import time

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
)

import app_logging
import dialogs
import error_dialog
import hotkeys
import i18n
import perm
import repo
import screens
import table_tools
import toast
import validation
import mailer
import twofa
from db import authenticate, change_password, find_user_for_reset, reset_password_after_recovery
from security import validate_password_strength

log = app_logging.get("main")
SETTINGS_ORG, SETTINGS_APP = "EnglishSpelling", "EnglishApp"
MIN_WINDOW = (1024, 768)

SESSION_CHECK_MS = 15000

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

MAX_FILE_SIZE = 1024 * 1024

class Navigator:
    def __init__(self):
        self.window = None
        self.dialog = None
        self.login = ""
        self.full_name = ""
        self.user = None
        self.current_key = None
        self.challenge = None
        self._last_reset = 0.0
        self.dialog_origin = None
        self.pending_text = None
        self.history, self.hist_pos = [], -1
        self.session_id = None
        self.table_snapshot = None
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)

    def _build(self, key, parent=None):
        module = importlib.import_module(SCREENS[key])
        win = QMainWindow(parent)
        win.ui = module.Ui_MainWindow()
        win.ui.setupUi(win)
        self._wire(win, key)
        return win

    def _guard(self, fn):
        def inner(*_):
            try:
                fn()
            except ValueError as e:
                QMessageBox.warning(self.window, "Внимание", str(e))
            except Exception as e:
                log.exception("Ошибка в пункте меню")
                error_dialog.show_error(self.window, e)
        return inner

    def _decorate(self, win, key):
        self._build_menu(win)
        for tv in win.findChildren(table_tools.QTableView):
            tv._open_export = self.open_export_for_table

    def _build_menu(self, win):
        tr = i18n.translate
        bar = win.menuBar()
        bar.clear()
        bar.setStyleSheet("QMenuBar { background: #FDECEC; color: #9B1C1C; } QMenuBar::item:selected { background: #FAD1D1; } "
                          "QMenu { background: #FFFFFF; color: #2B1114; } QMenu::item:selected { background: #FDECEC; }")
        lang = bar.addMenu(tr("Язык"))
        for code, name in i18n.LANGUAGES.items():
            act = lang.addAction(name)
            act.setCheckable(True)
            act.setChecked(code == i18n.get_language())
            act.triggered.connect(self._guard(lambda c=code: self.set_language(c)))
        if self.user is None:
            return
        go_menu = bar.addMenu(tr("Переходы"))
        back = go_menu.addAction(tr("Назад (Alt+←)"))
        back.setShortcut(QKeySequence("Alt+Left"))
        back.triggered.connect(self._guard(self.go_back))
        forward = go_menu.addAction(tr("Вперёд (Alt+→)"))
        forward.setShortcut(QKeySequence("Alt+Right"))
        forward.triggered.connect(self._guard(self.go_forward))
        if self.user["role"] == "admin":
            admin = bar.addMenu(tr("Администрирование"))
            admin.addAction(tr("Права ролей...")).triggered.connect(self._guard(lambda: dialogs.PermissionsDialog(self.window, self.user["id"]).run()))
            admin.addAction(tr("Сеансы пользователей...")).triggered.connect(
                self._guard(lambda: dialogs.SessionsDialog(self.window, self.user["id"], self.session_id).run()))
            admin.addAction(tr("Кеш API...")).triggered.connect(self._guard(lambda: dialogs.CacheDialog(self.window, self.user["id"]).run()))

    def _snapshot_current(self):
        for tv in (self.window.findChildren(table_tools.QTableView) if self.window else []):
            if tv.model() is not None and tv.isVisible():
                headers, rows, selected = table_tools.snapshot(tv)
                return {"origin": self.current_key, "headers": headers, "rows": rows, "selected": selected}
        return None

    def open_export_for_table(self):
        role = self.user["role"] if self.user else None
        if role == "admin":
            self.open_dialog("admin_export")
        elif role == "prepod":
            self.table_snapshot = self._snapshot_current()
            self.go("prepod_import")

    def set_language(self, code):
        i18n.set_language(code)
        self.go(self.current_key, _history=True)

    def go_back(self):
        if self.hist_pos > 0:
            self.hist_pos -= 1
            self.go(self.history[self.hist_pos], _history=True)

    def go_forward(self):
        if self.hist_pos < len(self.history) - 1:
            self.hist_pos += 1
            self.go(self.history[self.hist_pos], _history=True)

    def _tick(self):
        if self.user is None or not self.session_id:
            return
        try:
            ended = repo.session_touch(self.session_id)
        except Exception:
            log.exception("Ошибка проверки сеанса")
            return
        if ended:
            self.session_id = None
            QMessageBox.warning(self.window, "Сеанс завершён", "Ваш сеанс завершён администратором. Войдите заново.")
            self.logout()

    def _start_session(self, user):
        try:
            device = f"{platform.node()} ({platform.system()} {platform.release()})"
            try:
                ip = socket.gethostbyname(socket.gethostname())
            except OSError:
                ip = "127.0.0.1"
            self.session_id = repo.session_start(user["id"], device, ip)
        except Exception:
            self.session_id = None
            log.warning("Не удалось записать сеанс входа")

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
        validation.install(new, key)
        self._decorate(new, key)
        i18n.apply(new)
        old = self.window
        new.setMinimumSize(*MIN_WINDOW)

        if old is not None:
            new.resize(old.size())
            new.move(old.pos())
        else:
            saved = QSettings(SETTINGS_ORG, SETTINGS_APP).value("geometry")
            if saved is not None:
                new.restoreGeometry(saved)
        self.window = new
        hotkeys.install(new, key, lambda: toast.show_journal(self.window))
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
        self.table_snapshot = self._snapshot_current()
        self.dialog = self._build(key, parent=self.window)
        self.dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.dialog.show()

    def _wire(self, win, key):
        ui = win.ui

        if key == "login":
            ui.pushButton.clicked.connect(lambda: self.try_login(win))
            ui.lineEdit_3.returnPressed.connect(lambda: self.try_login(win))
            ui.lineEdit_4.returnPressed.connect(lambda: self.try_login(win))
            ui.lineEdit_4.setEchoMode(QLineEdit.EchoMode.Password)
            ui.pushButton_2.clicked.connect(lambda: self.go("registration"))
            ui.pushButton_forgot.clicked.connect(lambda: self.start_reset(win))
            return

        if key == "registration":
            ui.pushButton.clicked.connect(screens.slot(win, lambda: screens.try_register(self, win)))
            ui.pushButton_2.clicked.connect(lambda: self.go("login"))
            return

        if key == "twofa":
            self.show_challenge_hint(win)
            ui.pushButton.clicked.connect(lambda: self.confirm_code(win))
            ui.lineEdit.returnPressed.connect(lambda: self.confirm_code(win))
            ui.pushButton_resend.clicked.connect(lambda: self.resend_code(win))
            ui.pushButton_2.clicked.connect(self.cancel_challenge)
            ui.lineEdit.setMaxLength(6)
            ui.lineEdit.setFocus()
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

        if key == "user_main":
            ui.pushButton_9.clicked.connect(lambda: self.load_text_from_file(win))
            ui.pushButton_8.clicked.connect(lambda: self.clear_check_form(win))

        if sidebar and hasattr(ui, "label_6"):
            ui.label_6.setText(self.full_name)

        screens.setup(self, win, key)

    def load_text_from_file(self, win):
        path, _ = QFileDialog.getOpenFileName(
            win,
            "Выберите файл с текстом",
            "",
            "Текстовые файлы (*.txt);;Все файлы (*)",
        )
        if not path:
            return

        try:
            with open(path, "rb") as f:
                raw = f.read(MAX_FILE_SIZE + 1)
        except OSError as e:
            QMessageBox.critical(win, "Загрузка файла", f"Не удалось открыть файл:\n{e}")
            return

        if len(raw) > MAX_FILE_SIZE:
            QMessageBox.warning(win, "Загрузка файла", "Файл слишком большой. Максимум — 1 МБ.")
            return

        for encoding in ("utf-8-sig", "cp1251"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            QMessageBox.warning(win, "Загрузка файла", "Не удалось прочитать файл как текст.")
            return

        win.ui.textEdit.setPlainText(text)

    def clear_check_form(self, win):
        win.ui.textEdit.clear()
        win.ui.textEdit_2.clear()
        win.ui.textEdit.setFocus()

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

        if user["role"] in mailer.load_config()["twofa_roles"]:
            win.ui.lineEdit_4.clear()
            self.begin_challenge("login", user["email"], user)
            return
        self.finish_login(win, user)

    def finish_login(self, win, user):
        if user["must_change_password"] and not self.force_change_password(win, user["id"]):
            self.logout()
            return

        self.user = user
        self.login = user["login"]
        self.full_name = user["full_name"]
        log.info("Вход выполнен: user_id=%s, роль=%s", user["id"], user["role"])
        perm.set_role({"user": 1, "prepod": 2, "admin": 3}[user["role"]])
        self._start_session(user)
        self.go(START_SCREEN[user["role"]])

    def _deliver(self, parent):
        ch = self.challenge
        if ch.purpose == "reset" and ch.payload is None:
            ch.take_code_for_delivery()
            ch.sent_to = ch.demo_code = None
            ch.fallback = False
            return True
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = mailer.deliver_code(ch.email, ch.take_code_for_delivery(), ch.purpose,
                                      (ch.payload or {}).get("login", ""))
        except ValueError as e:
            QMessageBox.warning(parent, "Код подтверждения", str(e))
            return False
        finally:
            QApplication.restoreOverrideCursor()
        ch.sent_to, ch.demo_code = res["sent_to"], res["demo_code"]
        ch.fallback = res.get("fallback", False)
        return True

    def begin_challenge(self, purpose, email, payload):
        parent = self.window
        self.challenge = twofa.Challenge(purpose, email, payload)
        if not self._deliver(parent):
            self.challenge = None
            return
        self.go("twofa")

    def show_challenge_hint(self, win):
        ch = self.challenge
        if ch is None:
            return
        label = win.ui.label_2
        label.setWordWrap(True)
        if ch.demo_code:
            label.setText(f"Адрес {mailer.mask_email(ch.email)} примерный, письмо не отправлено (демо-режим).\n"
                          f"Ваш код: {ch.demo_code}")
        elif ch.purpose == "reset":
            label.setText("Если аккаунт найден, код отправлен на привязанную к нему почту. Он действует 10 минут.")
        elif getattr(ch, "fallback", False):
            label.setText(f"Адрес {mailer.mask_email(ch.email)} недоступен для писем, поэтому код отправлен "
                          f"на резервный адрес {mailer.mask_email(ch.sent_to)}. Он действует 10 минут.")
        else:
            label.setText(f"Код отправлен на {mailer.mask_email(ch.sent_to)}. Он действует 10 минут.")

    def resend_code(self, win):
        ch = self.challenge
        if ch is None:
            return self.go("login")
        try:
            ch.reissue()
        except ValueError as e:
            QMessageBox.information(win, "Код подтверждения", str(e))
            return
        if self._deliver(win):
            self.show_challenge_hint(win)
            win.ui.lineEdit.clear()
            QMessageBox.information(win, "Код подтверждения", "Новый код отправлен.")

    def cancel_challenge(self):
        ch, self.challenge = self.challenge, None
        self.go("registration" if ch and ch.purpose == "register" else "login")

    def confirm_code(self, win):
        ch = self.challenge
        if ch is None:
            return self.go("login")
        result = ch.verify(win.ui.lineEdit.text().strip())
        if result == "bad":
            QMessageBox.warning(win, "Код подтверждения", f"Неверный код. Осталось попыток: {ch.attempts_left}.")
            win.ui.lineEdit.clear()
            return
        if result == "expired":
            QMessageBox.warning(win, "Код подтверждения", "Срок действия кода истёк. Нажмите «Отправить код ещё раз».")
            return
        if result == "locked":
            QMessageBox.warning(win, "Код подтверждения", "Слишком много неверных попыток. Начните сначала.")
            self.cancel_challenge()
            return
        self.challenge = None
        if ch.purpose == "login":
            self.finish_login(win, ch.payload)
            return
        if ch.purpose == "reset":
            if ch.payload is None:
                QMessageBox.warning(win, "Восстановление пароля", "Не удалось подтвердить восстановление. Попробуйте снова.")
                return self.go("login")
            self.choose_new_password(win, ch.payload)
            return
        from db import register_user
        d = ch.payload
        try:
            err = register_user(d["full_name"], d["email"], d["login"], d["password"])
        except Exception as e:
            QMessageBox.critical(win, "Регистрация", f"Ошибка базы данных:\n{e}")
            return self.go("registration")
        if err:
            QMessageBox.warning(win, "Регистрация", err)
            return self.go("registration")
        try:
            user, error = authenticate(d["login"], d["password"])
        except Exception:
            user, error = None, "ошибка подключения"
        if error or user is None:
            QMessageBox.information(win, "Регистрация", "Почта подтверждена, аккаунт создан. Теперь можно войти.")
            return self.go("login")
        QMessageBox.information(win, "Регистрация", "Почта подтверждена, аккаунт создан. Вы вошли в приложение.")
        self.finish_login(win, user)

    RESET_COOLDOWN = 30

    def start_reset(self, win):
        value, ok = QInputDialog.getText(win, "Восстановление пароля", "Введите логин или email вашего аккаунта:")
        value = value.strip()
        if not ok or not value:
            return
        wait = self.RESET_COOLDOWN - (time.monotonic() - self._last_reset)
        if wait > 0:
            QMessageBox.information(win, "Восстановление пароля", f"Повторить запрос можно через {int(wait) + 1} с.")
            return
        self._last_reset = time.monotonic()
        try:
            user = find_user_for_reset(value)
        except Exception as e:
            QMessageBox.critical(win, "Восстановление пароля", f"Ошибка базы данных:\n{e}")
            return
        self.challenge = twofa.Challenge("reset", user["email"] if user else value, user)
        if not self._deliver(win):
            self.challenge = None
            return
        self.go("twofa")

    def choose_new_password(self, win, user):
        QMessageBox.information(win, "Восстановление пароля", "Код подтверждён. Придумайте новый пароль.")
        while True:
            p1, ok = QInputDialog.getText(win, "Новый пароль", "Введите новый пароль:", QLineEdit.EchoMode.Password)
            if not ok:
                return self.go("login")
            err = validate_password_strength(p1)
            if err:
                QMessageBox.warning(win, "Новый пароль", err)
                continue
            p2, ok = QInputDialog.getText(win, "Новый пароль", "Повторите пароль:", QLineEdit.EchoMode.Password)
            if not ok:
                return self.go("login")
            if p1 != p2:
                QMessageBox.warning(win, "Новый пароль", "Пароли не совпадают.")
                continue
            try:
                err = reset_password_after_recovery(user["id"], p1)
            except Exception as e:
                QMessageBox.critical(win, "Новый пароль", f"Ошибка базы данных:\n{e}")
                return self.go("login")
            if err:
                QMessageBox.warning(win, "Новый пароль", err)
                continue
            QMessageBox.information(win, "Восстановление пароля", "Пароль изменён. Теперь можно войти с новым паролем.")
            return self.go("login")

    def force_change_password(self, win, user_id):
        QMessageBox.information(win, "Смена пароля", "Нужно задать новый пароль.")
        while True:
            p1, ok = QInputDialog.getText(win, "Новый пароль", "Введите новый пароль:", QLineEdit.EchoMode.Password)
            if not ok:
                return False
            p2, ok = QInputDialog.getText(win, "Новый пароль", "Повторите пароль:", QLineEdit.EchoMode.Password)
            if not ok:
                return False
            if p1 != p2:
                QMessageBox.warning(win, "Смена пароля", "Пароли не совпадают.")
                continue
            try:
                err = change_password(user_id, p1)
            except Exception as e:
                QMessageBox.critical(win, "Смена пароля", f"Ошибка базы данных:\n{e}")
                return False
            if err:
                QMessageBox.warning(win, "Смена пароля", err)
                continue
            return True

    def logout(self):
        log.info("Выход из приложения: user_id=%s", self.user["id"] if self.user else None)
        if self.session_id:
            try:
                repo.session_end(self.session_id)
            except Exception:
                pass
            self.session_id = None
        perm.set_role(None)
        self.user = None
        self.challenge = None
        self.pending_text = None
        self.login = ""
        self.full_name = ""
        self.go("login")


def _setup_tray(app):
    from PySide6.QtWidgets import QStyle, QSystemTrayIcon
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(app.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation), app)
        tray.show()
        toast.TRAY = tray


def main():
    app_logging.setup()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    started = time.monotonic()
    app = QApplication(sys.argv)
    i18n.load_language()
    i18n.install_message_box_translation()
    app_logging.install_excepthook(lambda exc: error_dialog.show_error(None, exc))
    _setup_tray(app)
    nav = Navigator()
    app.aboutToQuit.connect(lambda: nav._save_geometry(nav.window))
    nav.timer.start(SESSION_CHECK_MS)
    nav.go("login")
    log.info("Приложение запущено за %.2f с", time.monotonic() - started)
    code = app.exec()
    log.info("Приложение закрыто")
    sys.exit(code)


if __name__ == "__main__":
    main()
