import hmac
import re
import secrets
import string

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)


_DUMMY_HASH = _ph.hash("dummy-password-for-timing")

MIN_LENGTH = 8


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(stored: str, entered: str) -> tuple[bool, bool]:
    if stored.startswith("$argon2"):
        try:
            _ph.verify(stored, entered)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False, False
        return True, _ph.check_needs_rehash(stored)

    if stored.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            import bcrypt
            ok = bcrypt.checkpw(
                entered.encode("utf-8"),
                stored.replace("$2y$", "$2b$", 1).encode("utf-8"),
            )
        except Exception:
            return False, False
        return ok, ok

    ok = hmac.compare_digest(stored.encode("utf-8"), entered.encode("utf-8"))
    return ok, ok


def fake_verify() -> None:
    try:
        _ph.verify(_DUMMY_HASH, "wrong-password")
    except Exception:
        pass


def is_hashed(stored: str) -> bool:
    return stored.startswith(("$argon2", "$2a$", "$2b$", "$2y$"))


def validate_password_strength(password: str) -> str | None:
    if len(password) < MIN_LENGTH:
        return f"Пароль должен содержать не менее {MIN_LENGTH} символов."
    if len(password) > 128:
        return "Пароль слишком длинный (максимум 128 символов)."
    if not re.search(r"[A-Za-zА-Яа-я]", password):
        return "В пароле должна быть хотя бы одна буква."
    if not re.search(r"\d", password):
        return "В пароле должна быть хотя бы одна цифра."
    return None


def generate_temp_password(length: int = 12) -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if validate_password_strength(pwd) is None:
            return pwd
