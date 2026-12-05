import re

import i18n

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
ERROR_STYLE = "QLineEdit#{name} {{ border: 2px solid #D32F2F; }}"


def mark(widget, message):
    original = widget.property("_orig_style")
    if original is None:
        original = widget.styleSheet()
        widget.setProperty("_orig_style", original)
    if message:
        widget.setStyleSheet(original + "\n" + ERROR_STYLE.format(name=widget.objectName()))
        widget.setToolTip(i18n.translate(message))
    else:
        widget.setStyleSheet(original)
        widget.setToolTip("")


def required(min_len=1, what="Поле"):
    return lambda t: None if len(t.strip()) >= min_len else (
        f"Не менее {min_len} симв." if min_len > 1 else "Поле обязательно для заполнения.")


def email(t):
    return None if EMAIL_RE.match(t.strip()) else "Введите адрес вида name@mail.ru"


def password_strength(t):
    from security import validate_password_strength
    return validate_password_strength(t)


def digits(n):
    return lambda t: None if (not t or (t.isdigit() and len(t) <= n)) else f"Только цифры, не больше {n}."


def url(t):
    return None if t.strip().lower().startswith(("http://", "https://")) else "Адрес должен начинаться с http:// или https://"


def int_range(lo, hi):
    return lambda t: None if (t.strip().isdigit() and lo <= int(t) <= hi) else f"Целое число от {lo} до {hi}."


def attach(widget, rule):
    widget.textChanged.connect(lambda text, w=widget, r=rule: mark(w, r(text)))


SCREEN_RULES = {
    "registration": {"lineEdit": required(2), "lineEdit_2": email, "lineEdit_3": required(3), "lineEdit_4": password_strength},
    "login": {"lineEdit_3": required(1)},
    "twofa": {"lineEdit": digits(6)},
    "admin_edit_user": {"lineEdit_fio": required(2), "lineEdit": required(3), "lineEdit_2": email},
    "admin_api": {"lineEdit_2": url, "lineEdit_check": url, "lineEdit_4": int_range(1, 120), "lineEdit_5": int_range(0, 10)},
}


def install(win, key):
    ui = win.ui
    for name, rule in SCREEN_RULES.get(key, {}).items():
        widget = getattr(ui, name, None)
        if widget is not None:
            attach(widget, rule)
    if key == "registration" and hasattr(ui, "lineEdit_5"):
        def same(_text=None):
            mark(ui.lineEdit_5, None if ui.lineEdit_5.text() == ui.lineEdit_4.text() else "Пароли не совпадают.")
        ui.lineEdit_5.textChanged.connect(same)
        ui.lineEdit_4.textChanged.connect(same)
