import json
import sys
from datetime import datetime, timedelta

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

from security import (
    fake_verify,
    hash_password,
    validate_password_strength,
    verify_password,
)

def _load_db_config():
    import configparser
    import os
    import paths
    cp = configparser.ConfigParser()
    path = paths.DATA_DIR / "db_config.ini"
    if path.exists():
        cp.read(path, encoding="utf-8")
    sec = cp["mysql"] if cp.has_section("mysql") else {}

    def get(key, env, default):
        return os.environ.get(env) or sec.get(key) or default

    return {
        "user": get("user", "DB_USER", "root"), "password": get("password", "DB_PASSWORD", ""),
        "host": get("host", "DB_HOST", "127.0.0.1"), "port": int(get("port", "DB_PORT", "3306")),
        "name": get("name", "DB_NAME", "english_new"),
    }


_cfg = _load_db_config()
DB_USER, DB_PASSWORD, DB_HOST, DB_PORT, DB_NAME = (_cfg["user"], _cfg["password"], _cfg["host"], _cfg["port"], _cfg["name"])

ISOLATION_LEVEL = "REPEATABLE READ"

ROLES = {1: "user", 2: "prepod", 3: "admin"}
ROLE_USER = 1
MAX_ATTEMPTS = 5
LOCK_MINUTES = 15

try:
    DATABASE_URL = URL.create(
        "mysql+pymysql",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        query={"charset": "utf8mb4"},
    )
    engine = create_engine(DATABASE_URL, echo=False, pool_pre_ping=True, pool_recycle=1800,
                           isolation_level=ISOLATION_LEVEL, connect_args={"connect_timeout": 5})
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
except Exception as e:
    print(f"Ошибка инициализации SQLAlchemy: {e}", file=sys.stderr)
    sys.exit(1)


def check_db_connection():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        print("успешно")
    except Exception as e:
        print(f"ошибка: {e}")
        sys.exit(1)


def write_audit(session, user_id, action, obj, old=None, new=None):
    session.execute(
        text(
            "INSERT INTO audit_log (id_user, action, `object`, old_value, new_value) "
            "VALUES (:u, :a, :o, :old, :new)"
        ),
        {
            "u": user_id,
            "a": action,
            "o": obj,
            "old": json.dumps(old, ensure_ascii=False, default=str) if old is not None else None,
            "new": json.dumps(new, ensure_ascii=False, default=str) if new is not None else None,
        },
    )


def authenticate(login: str, password: str):
    now = datetime.now()
    with SessionLocal() as session:
        row = session.execute(
            text(
                "SELECT id, full_name, login, email, password_hash, id_role, status, "
                "failed_attempts, locked_until, must_change_password "
                "FROM `user` WHERE login = :login AND deleted_at IS NULL"
            ),
            {"login": login},
        ).mappings().first()

        if row is None:
            fake_verify()
            return None, "Неверный логин или пароль."

        if row["status"] == "blocked":
            return None, "Аккаунт заблокирован. Обратитесь к администратору."

        if row["locked_until"] and row["locked_until"] > now:
            return None, f"Вход временно закрыт до {row['locked_until']:%H:%M}."

        ok, needs_upgrade = verify_password(row["password_hash"], password)
        if not ok:
            attempts = row["failed_attempts"] + 1
            locked_until = now + timedelta(minutes=LOCK_MINUTES) if attempts >= MAX_ATTEMPTS else None
            session.execute(
                text("UPDATE `user` SET failed_attempts = :a, locked_until = :l WHERE id = :id"),
                {"a": attempts, "l": locked_until, "id": row["id"]},
            )
            session.commit()
            return None, "Неверный логин или пароль."

        role = ROLES.get(row["id_role"])
        if role is None:
            return None, "Для пользователя не назначена роль."


        new_hash = hash_password(password) if needs_upgrade else row["password_hash"]

        session.execute(
            text(
                "UPDATE `user` SET failed_attempts = 0, locked_until = NULL, "
                "last_login = :now, password_hash = :h WHERE id = :id"
            ),
            {"now": now, "h": new_hash, "id": row["id"]},
        )
        write_audit(session, row["id"], "login", "user")
        session.commit()

        return {
            "id": row["id"],
            "full_name": row["full_name"],
            "login": row["login"],
            "email": row["email"],
            "role": role,
            "must_change_password": bool(row["must_change_password"]),
        }, None


def verify_user_password(user_id: int, password: str) -> bool:
    with SessionLocal() as session:
        row = session.execute(text("SELECT password_hash FROM `user` WHERE id = :i"), {"i": user_id}).first()
    return bool(row) and verify_password(row[0], password)[0]


def change_password(user_id: int, new_password: str):
    err = validate_password_strength(new_password)
    if err:
        return err
    with SessionLocal.begin() as session:
        session.execute(
            text(
                "UPDATE `user` SET password_hash = :h, must_change_password = 0 WHERE id = :id"
            ),
            {"h": hash_password(new_password), "id": user_id},
        )
        write_audit(session, user_id, "change_password", "user")
    return None


def find_user_for_reset(value: str):
    with SessionLocal() as session:
        row = session.execute(
            text("SELECT id, login, email, full_name FROM `user` "
                 "WHERE (login = :v OR email = :v) AND status = 'active' AND deleted_at IS NULL LIMIT 1"),
            {"v": value},
        ).mappings().first()
    return dict(row) if row else None


def reset_password_after_recovery(user_id: int, new_password: str):
    err = validate_password_strength(new_password)
    if err:
        return err
    with SessionLocal.begin() as session:
        session.execute(
            text("UPDATE `user` SET password_hash = :h, must_change_password = 0, failed_attempts = 0, "
                 "locked_until = NULL WHERE id = :id"),
            {"h": hash_password(new_password), "id": user_id},
        )
        write_audit(session, user_id, "password_recovery", "user")
    return None


def registration_conflict(login: str, email: str):
    with SessionLocal() as session:
        busy = session.execute(
            text("SELECT login FROM `user` WHERE login = :l OR email = :e"), {"l": login, "e": email}
        ).mappings().first()
    if busy:
        return "Этот логин уже занят." if busy["login"] == login else "Этот email уже зарегистрирован."
    return None


def register_user(full_name: str, email: str, login: str, password: str):
    err = validate_password_strength(password)
    if err:
        return err
    with SessionLocal.begin() as session:
        busy = session.execute(
            text("SELECT login, email FROM `user` WHERE login = :l OR email = :e"),
            {"l": login, "e": email},
        ).mappings().first()
        if busy:
            return "Этот логин уже занят." if busy["login"] == login else "Этот email уже зарегистрирован."
        res = session.execute(
            text(
                "INSERT INTO `user` (full_name, login, password_hash, email, id_role) "
                "VALUES (:n, :l, :h, :e, :r)"
            ),
            {"n": full_name, "l": login, "h": hash_password(password), "e": email, "r": ROLE_USER},
        )
        write_audit(session, res.lastrowid, "register", "user", new={"login": login})
    return None


if __name__ == "__main__":
    check_db_connection()
