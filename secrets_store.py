from pathlib import Path

import paths

KEY_FILE = paths.DATA_DIR / "secret.key"
PREFIX = "enc:v1:"


SERVICE = "EnglishSpellingApp"
KEY_NAME = "fernet-key"


def _load_key(create):
    from cryptography.fernet import Fernet
    try:
        import keyring
    except ImportError:
        keyring = None
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes().strip()
    if keyring is not None:
        try:
            stored = keyring.get_password(SERVICE, KEY_NAME)
            if stored:
                return stored.encode("ascii")
            if create:
                key = Fernet.generate_key()
                keyring.set_password(SERVICE, KEY_NAME, key.decode("ascii"))
                return key
        except Exception:
            pass
    if not create:
        raise FileNotFoundError("ключ шифрования не найден")
    key = Fernet.generate_key()
    KEY_FILE.write_bytes(key)
    try:
        KEY_FILE.chmod(0o600)
    except OSError:
        pass
    return key


def _fernet(create):
    from cryptography.fernet import Fernet
    return Fernet(_load_key(create))


def is_encrypted(value):
    return bool(value) and value.startswith(PREFIX)


def encrypt(plain):
    if not plain or is_encrypted(plain):
        return plain
    try:
        return PREFIX + _fernet(True).encrypt(plain.encode("utf-8")).decode("ascii")
    except ImportError:
        return plain


def decrypt(value):
    if not is_encrypted(value):
        return value
    try:
        return _fernet(False).decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except Exception:
        return ""


MAGIC = b"EBK1"


def encrypt_bytes(data):
    try:
        return MAGIC + _fernet(True).encrypt(data)
    except ImportError:
        return data


def decrypt_bytes(data):
    if not data.startswith(MAGIC):
        return data
    return _fernet(False).decrypt(data[len(MAGIC):])
