from sqlalchemy.exc import IntegrityError

from PySide6.QtWidgets import QMessageBox

import error_dialog
import app_logging

log = app_logging.get("screens")
from security import validate_password_strength


def slot(win, fn):
    def inner(*_):
        try:
            fn()
        except ValueError as e:
            QMessageBox.warning(win, "Внимание", str(e))
        except IntegrityError as e:
            log.warning("Нарушение целостности данных: %s", e)
            QMessageBox.warning(win, "Внимание", "Действие невозможно: на эту запись ссылаются другие данные "
                                "(например, журнал аудита). Вместо удаления лучше заблокируйте пользователя.")
        except Exception as e: 
            log.exception("Ошибка в обработчике действия")
            error_dialog.show_error(win, e)
    return inner


def run(win, fn):
    slot(win, fn)()



def try_register(nav, win):
    from db import registration_conflict
    ui = win.ui
    full_name, email = ui.lineEdit.text().strip(), ui.lineEdit_2.text().strip()
    login, pw, pw2 = ui.lineEdit_3.text().strip(), ui.lineEdit_4.text(), ui.lineEdit_5.text()
    if not all((full_name, email, login, pw, pw2)):
        raise ValueError("Заполните все поля.")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise ValueError("Введите корректный email.")
    if len(login) < 3:
        raise ValueError("Логин должен содержать не менее 3 символов.")
    if pw != pw2:
        raise ValueError("Пароли не совпадают.")
    err = validate_password_strength(pw) or registration_conflict(login, email)
    if err:
        raise ValueError(err)

    from db import register_user
    err = register_user(full_name, email, login, pw)
    if err:
        raise ValueError(err)
    QMessageBox.information(win, "Регистрация", "Аккаунт создан. Теперь можно войти.")
    nav.go("login")





SETUP = {
}


def setup(nav, win, key):
    fn = SETUP.get(key)
    if fn is None or nav.user is None:
        return
    win.screen_key = key
    run(win, lambda: fn(nav, win))
