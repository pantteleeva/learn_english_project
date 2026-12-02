import json
import re
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import text

import app_logging
import paths
import perm
import secrets_store
from db import SessionLocal, engine, verify_user_password, write_audit

log = app_logging.get("backup")
FORMAT_VERSION = 1
SKIP_TABLES = {"backup_job"}
NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")
DEFAULT_DIR = paths.DATA_DIR / "backups"
KIND_RU = {"full": "Полная", "diff": "Дифференциальная",
           "pre_restore": "Перед восстановлением"}


def _json_default(o):
    if isinstance(o, datetime):
        return o.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(o, date):
        return o.isoformat()
    if isinstance(o, (bytes, bytearray)):
        return o.decode("utf-8", "replace")
    return str(o)


def _normalize(row):
    return json.loads(json.dumps(list(row), default=_json_default))


def get_settings():
    with SessionLocal() as s:
        d = {k: v for k, v in s.execute(text("SELECT `key`, `value` FROM app_setting WHERE `key` LIKE 'backup\\_%'")).all()}
    return {
        "dir": d.get("backup_dir") or str(DEFAULT_DIR),
        "keep": int(d.get("backup_keep") or 5),
        "encrypt": (d.get("backup_encrypt") or "1") == "1",
    }


def set_setting(actor, key, value):
    perm.require("backup", "update")
    assert key in ("backup_dir", "backup_keep", "backup_encrypt")
    with SessionLocal.begin() as s:
        s.execute(text("INSERT INTO app_setting (`key`, `value`) VALUES (:k, :v) "
                       "ON DUPLICATE KEY UPDATE `value` = :v"), {"k": key, "v": str(value)})
        write_audit(s, actor, "update_settings", "backup", new={key: str(value)})


def _dump():
    data = {"version": FORMAT_VERSION, "type": "full", "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "tables": {}, "triggers": []}
    with engine.connect() as c:
        tables = [r[0] for r in c.execute(text("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")).all()]
        for t in tables:
            if t in SKIP_TABLES:
                continue
            if not NAME_RE.match(t):
                raise ValueError(f"Недопустимое имя таблицы: {t}")
            create = c.execute(text(f"SHOW CREATE TABLE `{t}`")).fetchone()[1]
            res = c.execute(text(f"SELECT * FROM `{t}`"))
            cols = list(res.keys())
            pk = [r[4] for r in sorted(c.execute(text(f"SHOW KEYS FROM `{t}` WHERE Key_name = 'PRIMARY'")).all(), key=lambda r: r[3])]
            data["tables"][t] = {"create": create, "columns": cols, "pk": pk, "rows": [_normalize(r) for r in res.fetchall()]}
        for (name, *_rest) in c.execute(text("SHOW TRIGGERS")).all():
            if NAME_RE.match(name):
                stmt = c.execute(text(f"SHOW CREATE TRIGGER `{name}`")).fetchone()[2]
                data["triggers"].append(re.sub(r"DEFINER=`[^`]*`@`[^`]*`\s*", "", stmt, count=1))
    return data


def _pk_map(table):
    idx = [table["columns"].index(c) for c in table["pk"]] if table.get("pk") else list(range(len(table["columns"])))
    return {json.dumps([row[i] for i in idx], default=_json_default): row for row in table["rows"]}, idx


def _make_diff(current, base, base_job):
    diff = {"version": FORMAT_VERSION, "type": "diff", "created": current["created"],
            "base": {"id": base_job[0], "file": Path(base_job[1]).name, "created": base.get("created")},
            "tables": {}, "triggers": current["triggers"]}
    for name, tbl in current["tables"].items():
        cur_map, _idx = _pk_map(tbl)
        base_tbl = base["tables"].get(name)
        base_map = _pk_map(base_tbl)[0] if base_tbl else {}
        upsert = [row for k, row in cur_map.items() if base_map.get(k) != row]
        deleted = [json.loads(k) for k in base_map if k not in cur_map]
        schema_changed = not base_tbl or base_tbl["create"] != tbl["create"]
        if upsert or deleted or schema_changed:
            diff["tables"][name] = {"create": tbl["create"], "columns": tbl["columns"], "pk": tbl["pk"],
                                    "upsert": upsert, "delete": deleted, "all_rows": schema_changed}
    diff["dropped_tables"] = [t for t in base["tables"] if t not in current["tables"]]
    return diff


def _apply_diff(base, diff):
    merged = {"version": FORMAT_VERSION, "type": "full", "created": diff["created"], "tables": {}, "triggers": diff["triggers"]}
    for name in base["tables"]:
        if name not in diff.get("dropped_tables", []):
            merged["tables"][name] = base["tables"][name]
    for name, d in diff["tables"].items():
        old = merged["tables"].get(name)
        tbl = {"create": d["create"], "columns": d["columns"], "pk": d["pk"], "rows": []}
        if d.get("all_rows") or old is None or old["columns"] != d["columns"]:
            tbl["rows"] = d["upsert"]
        else:
            m, idx = _pk_map(old)
            for k in d["delete"]:
                m.pop(json.dumps(k, default=_json_default), None)
            for row in d["upsert"]:
                m[json.dumps([row[i] for i in idx], default=_json_default)] = row
            tbl["rows"] = list(m.values())
        merged["tables"][name] = tbl
    return merged


def _write(path, data, encrypt):
    raw = json.dumps(data, ensure_ascii=False, default=_json_default).encode("utf-8")
    if encrypt:
        raw = secrets_store.encrypt_bytes(raw)
    Path(path).write_bytes(raw)


def _read(path):
    return json.loads(secrets_store.decrypt_bytes(Path(path).read_bytes()).decode("utf-8"))


def _verify_file(path, expected):
    data = _read(path)
    key = "upsert" if data.get("type") == "diff" else "rows"
    tables = data.get("tables", {})
    return set(tables) == set(expected) and all(len(tables[t][key]) == n for t, n in expected.items())


def _last_base():
    with SessionLocal() as s:
        return s.execute(text("SELECT id, path, created_at FROM backup_job WHERE kind = 'full' AND status = 'ok' "
                              "ORDER BY created_at DESC, id DESC LIMIT 1")).first()


def create_backup(actor, kind="full", folder=None):
    perm.require("backup", "create")
    cfg = get_settings()
    folder = Path(folder or cfg["dir"])
    folder.mkdir(parents=True, exist_ok=True)
    suffix = ".ebk" if cfg["encrypt"] else ".json"
    path = folder / f"english_{kind}_{datetime.now():%Y%m%d_%H%M%S}{suffix}"
    status, verified, size, base_id = "ok", 0, 0, None
    try:
        current = _dump()
        data, expected = current, {t: len(v["rows"]) for t, v in current["tables"].items()}
        if kind == "diff":
            base_job = _last_base()
            if base_job is None or not Path(base_job[1]).is_file():
                raise ValueError("Для дифференциальной копии сначала нужна полная копия.")
            base_id = base_job[0]
            data = _make_diff(current, _read(base_job[1]), base_job)
            expected = {t: len(v["upsert"]) for t, v in data["tables"].items()}
        _write(path, data, cfg["encrypt"])
        size = path.stat().st_size
        verified = int(_verify_file(path, expected))
    except Exception:
        status = "error"
        raise
    finally:
        with SessionLocal.begin() as s:
            res = s.execute(text("INSERT INTO backup_job (kind, base_id, path, size_bytes, status, verified, id_user) "
                                 "VALUES (:k, :b, :p, :sz, :st, :v, :u)"),
                            {"k": kind, "b": base_id, "p": str(path), "sz": size, "st": status, "v": verified, "u": actor})
            job_id = res.lastrowid
            write_audit(s, actor, "backup", "database", new={"id": job_id, "kind": kind, "status": status})
    _rotate(cfg["keep"])
    log.info("Резервная копия (%s): %s КБ, проверка %s", kind, size // 1024, "пройдена" if verified else "НЕ пройдена")
    return job_id, str(path), size, bool(verified)


def _rotate(keep):
    with SessionLocal.begin() as s:
        old = s.execute(text("SELECT id, path FROM backup_job WHERE kind = 'full' AND status = 'ok' "
                             "ORDER BY created_at DESC, id DESC LIMIT 1000 OFFSET :k"), {"k": keep}).all()
        for job_id, p in old:
            for dep_id, dep_path in s.execute(text("SELECT id, path FROM backup_job WHERE base_id = :b"), {"b": job_id}).all():
                Path(dep_path).unlink(missing_ok=True)
                s.execute(text("DELETE FROM backup_job WHERE id = :i"), {"i": dep_id})
            Path(p).unlink(missing_ok=True)
            s.execute(text("DELETE FROM backup_job WHERE id = :i"), {"i": job_id})


def list_backups():
    with SessionLocal() as s:
        rows = s.execute(text("SELECT id, created_at, kind, size_bytes, status, verified, path FROM backup_job "
                              "ORDER BY created_at DESC, id DESC LIMIT 200")).all()
    return [(i, (dt.strftime("%Y-%m-%d %H:%M"), KIND_RU.get(kind, kind), f"{size / 1024:.1f} КБ",
                 "Готово" if st == "ok" else "Ошибка", "Пройдена" if ver else "Не пройдена", p))
            for i, dt, kind, size, st, ver, p in rows]


def backup_path(job_id):
    with SessionLocal() as s:
        r = s.execute(text("SELECT path FROM backup_job WHERE id = :i"), {"i": job_id}).first()
    return r[0] if r else None


def _load_full(path):
    data = _read(path)
    if data.get("type") != "diff":
        return data
    base_path = backup_path(data["base"]["id"])
    if not base_path or not Path(base_path).is_file():
        candidate = Path(path).with_name(data["base"]["file"])
        base_path = str(candidate) if candidate.is_file() else None
    if not base_path:
        raise ValueError("Не найдена базовая полная копия, на которую опирается эта дифференциальная.")
    return _apply_diff(_read(base_path), data)


def restore_backup(actor, path, password):
    perm.require("backup", "update")
    if not verify_user_password(actor, password):
        raise ValueError("Неверный пароль администратора.")
    p = Path(path)
    if not p.is_file():
        raise ValueError("Файл копии не найден (возможно, он был перемещён или удалён).")
    try:
        data = _load_full(p)
    except ValueError:
        raise
    except Exception:
        raise ValueError("Не удалось прочитать файл копии: он повреждён или зашифрован другим ключом.") from None
    if data.get("version") != FORMAT_VERSION or not isinstance(data.get("tables"), dict):
        raise ValueError("Это не файл резервной копии этого приложения.")
    for t, info in data["tables"].items():
        if not NAME_RE.match(t) or not info["create"].startswith(f"CREATE TABLE `{t}`"):
            raise ValueError(f"Файл копии повреждён (таблица «{t}»).")
        if not all(NAME_RE.match(c) for c in info["columns"]):
            raise ValueError(f"Файл копии повреждён (столбцы таблицы «{t}»).")
    for stmt in data["triggers"]:
        if not stmt.startswith("CREATE"):
            raise ValueError("Файл копии повреждён (триггеры).")

    create_backup(actor, "pre_restore")

    with engine.connect() as c:
        c.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        try:
            existing = [r[0] for r in c.execute(text("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")).all()]
            for t in existing:
                if t not in SKIP_TABLES and NAME_RE.match(t):
                    c.execute(text(f"DROP TABLE IF EXISTS `{t}`"))
            for t, info in data["tables"].items():
                c.execute(text(info["create"]))
                cols = info["columns"]
                if not info["rows"]:
                    continue
                stmt = text(f"INSERT INTO `{t}` ({', '.join('`' + x + '`' for x in cols)}) "
                            f"VALUES ({', '.join(f':p{i}' for i in range(len(cols)))})")
                rows = info["rows"]
                for i in range(0, len(rows), 500):
                    c.execute(stmt, [{f"p{j}": v for j, v in enumerate(r)} for r in rows[i:i + 500]])
            for trg in data["triggers"]:
                c.execute(text(trg))
            c.commit()
        finally:
            c.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    log.warning("База данных восстановлена из копии %s", p.name)
    try:
        with SessionLocal.begin() as s:
            write_audit(s, actor, "restore", "database", new={"file": p.name})
    except Exception:
        pass
