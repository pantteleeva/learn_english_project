import difflib
import re
from pathlib import Path
from datetime import datetime, timedelta

from sqlalchemy import text

import app_logging
import i18n
import json
import offline
import paths
import perm
import secrets_store
from db import SessionLocal, write_audit
from security import generate_temp_password, hash_password

TYPE_RU = {"insert_letter": "Вставить букву", "choose": "Выбрать вариант", "fix_error": "Исправить ошибку"}
POS_RU = {"noun": "сущ.", "verb": "гл.", "adjective": "прил.", "adverb": "нареч.", "pronoun": "мест.",
          "preposition": "предлог", "conjunction": "союз", "interjection": "межд.", "other": "—"}
STATUS_RU = {"new": "Новая", "in_progress": "В работе", "done": "Готово", "error": "Ошибка"}
USER_STATUS_RU = {"active": "Активен", "blocked": "Заблокирован"}
SOFT_TABLES = {"user", "rule", "exercise", "verify"}


def _like(s: str) -> str:
    s = s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{s}%"


ENTITY_OF_TABLE = {"user": "users", "rule": "rules", "exercise": "exercises", "verify": None}  # verify: свои проверки
EXPORT_ENTITY = {"rules": "rules", "exercises": "exercises", "results": "results", "users": "users", "audit": "audit",
                 "categories": "categories", "words": "words", "rule_words": "rules", "applog": "audit"}
IMPORT_ENTITY = {"rules": "rules", "exercises": "exercises", "words": "words", "categories": "categories",
                 "rule_words": "rules", "users": "users"}


def _require_table(table, action):
    entity = ENTITY_OF_TABLE[table]
    if entity is not None:
        perm.require(entity, action)


def rows(sql, **p):
    with SessionLocal() as s:
        return [tuple(r) for r in s.execute(text(sql), p).all()]


def one(sql, **p):
    with SessionLocal() as s:
        r = s.execute(text(sql), p).first()
        return tuple(r) if r else None


def fmt_dt(v):
    return i18n.fmt_dt(v) if isinstance(v, datetime) else ("" if v is None else str(v))


def short(s, n=80):
    s = (s or "").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"



def roles():
    return rows("SELECT id, name FROM role ORDER BY id")


def categories():
    return rows("SELECT id, name FROM rule_category ORDER BY id")


def rules_short():
    return rows("SELECT id, name FROM rule WHERE deleted_at IS NULL ORDER BY name")


def students():
    return rows("SELECT id, full_name FROM `user` WHERE id_role = 1 AND deleted_at IS NULL ORDER BY full_name")


def all_users():
    return rows("SELECT id, login FROM `user` WHERE deleted_at IS NULL ORDER BY login")


def soft_delete(table, obj_id, actor):
    _require_table(table, "delete")
    assert table in SOFT_TABLES
    with SessionLocal.begin() as s:
        s.execute(text(f"UPDATE `{table}` SET deleted_at = NOW() WHERE id = :i AND deleted_at IS NULL"), {"i": obj_id})
        write_audit(s, actor, "delete", table, old={"id": obj_id})


def restore(table, obj_id, actor):
    _require_table(table, "delete")
    assert table in SOFT_TABLES
    with SessionLocal.begin() as s:
        s.execute(text(f"UPDATE `{table}` SET deleted_at = NULL WHERE id = :i"), {"i": obj_id})
        write_audit(s, actor, "restore", table, new={"id": obj_id})


def purge(table, obj_id, actor):
    _require_table(table, "delete")
    assert table in SOFT_TABLES
    with SessionLocal.begin() as s:
        s.execute(text(f"DELETE FROM `{table}` WHERE id = :i AND deleted_at IS NOT NULL"), {"i": obj_id})
        write_audit(s, actor, "purge", table, old={"id": obj_id})


def purge_all(table, actor, only_ids=None):
    assert table in SOFT_TABLES
    ids = only_ids if only_ids is not None else [r[0] for r in rows(f"SELECT id FROM `{table}` WHERE deleted_at IS NOT NULL")]
    for i in ids:
        purge(table, i, actor)
    return len(ids)


def trash_count(table):
    assert table in SOFT_TABLES
    return one(f"SELECT COUNT(*) FROM `{table}` WHERE deleted_at IS NOT NULL")[0]


def list_deleted(entity, search="", status=None):
    like = _like(search) if search else None
    if entity == "rule":
        sql = ("SELECT r.id, r.name, c.name, r.deleted_at FROM rule r JOIN rule_category c ON c.id = r.id_category "
               "WHERE r.deleted_at IS NOT NULL")
        p = {}
        if like:
            sql += " AND (r.name LIKE :l OR r.description LIKE :l)"; p["l"] = like
        data = rows(sql + " ORDER BY r.deleted_at DESC", **p)
        return ["Название", "Категория", "Удалено"], [(i, (a, b, fmt_dt(d))) for i, a, b, d in data]
    if entity == "exercise":
        sql = "SELECT id, content, type, deleted_at FROM exercise WHERE deleted_at IS NOT NULL"
        p = {}
        if like:
            sql += " AND (content LIKE :l OR correct_answer LIKE :l)"; p["l"] = like
        data = rows(sql + " ORDER BY deleted_at DESC", **p)
        return ["Задание", "Тип", "Удалено"], [(i, (short(a), TYPE_RU.get(b, b), fmt_dt(d))) for i, a, b, d in data]
    sql = ("SELECT u.id, u.full_name, u.login, r.name, u.deleted_at FROM `user` u JOIN role r ON r.id = u.id_role "
           "WHERE u.deleted_at IS NOT NULL")
    p = {}
    if like:
        sql += " AND (u.login LIKE :l OR u.full_name LIKE :l OR u.email LIKE :l)"; p["l"] = like
    if status:
        sql += " AND u.status = :st"; p["st"] = status
    data = rows(sql + " ORDER BY u.deleted_at DESC", **p)
    return ["ФИО", "Логин", "Роль", "Удалено"], [(i, (a, b, c, fmt_dt(d))) for i, a, b, c, d in data]


def list_users(search=""):
    sql = ("SELECT u.id, u.full_name, u.login, u.email, r.name, u.status, u.last_login "
           "FROM `user` u JOIN role r ON r.id = u.id_role WHERE u.deleted_at IS NULL")
    p = {}
    if search:
        sql += " AND (u.login LIKE :l OR u.full_name LIKE :l OR u.email LIKE :l)"; p["l"] = _like(search)
    data = rows(sql + " ORDER BY u.id", **p)
    return [(i, (n, lg, em, rl, USER_STATUS_RU.get(st, st), fmt_dt(ll))) for i, n, lg, em, rl, st, ll in data]


def get_user(uid):
    return one("SELECT login, email, id_role, status, full_name FROM `user` WHERE id = :i", i=uid)


def create_user(actor, full_name, login, email, role_id):
    perm.require("users", "create")
    temp = generate_temp_password()
    with SessionLocal.begin() as s:
        if s.execute(text("SELECT 1 FROM `user` WHERE login = :l"), {"l": login}).first():
            raise ValueError("Пользователь с таким логином уже есть.")
        if s.execute(text("SELECT 1 FROM `user` WHERE email = :e"), {"e": email}).first():
            raise ValueError("Пользователь с таким email уже есть.")
        res = s.execute(
            text("INSERT INTO `user` (full_name, login, password_hash, email, id_role, must_change_password) "
                 "VALUES (:n, :l, :h, :e, :r, 1)"),
            {"n": full_name, "l": login, "h": hash_password(temp), "e": email, "r": role_id},
        )
        write_audit(s, actor, "create", "user", new={"id": res.lastrowid, "login": login, "role": role_id})
    return temp


def update_user(actor, uid, full_name, login, email, role_id, status):
    perm.require("users", "update")
    with SessionLocal.begin() as s:
        old = s.execute(text("SELECT full_name, login, email, id_role, status FROM `user` WHERE id = :i"), {"i": uid}).mappings().first()
        if s.execute(text("SELECT 1 FROM `user` WHERE (login = :l OR email = :e) AND id <> :i"),
                     {"l": login, "e": email, "i": uid}).first():
            raise ValueError("Логин или email уже используется другим пользователем.")
        s.execute(text("UPDATE `user` SET full_name = :n, login = :l, email = :e, id_role = :r, status = :st WHERE id = :i"),
                  {"n": full_name, "l": login, "e": email, "r": role_id, "st": status, "i": uid})
        write_audit(s, actor, "update", "user", old=dict(old),
                    new={"full_name": full_name, "login": login, "email": email, "id_role": role_id, "status": status})


def reset_password(actor, uid):
    perm.require("users", "update")
    temp = generate_temp_password()
    with SessionLocal.begin() as s:
        s.execute(text("UPDATE `user` SET password_hash = :h, must_change_password = 1, failed_attempts = 0, "
                       "locked_until = NULL WHERE id = :i"), {"h": hash_password(temp), "i": uid})
        write_audit(s, actor, "reset_password", "user", new={"id": uid})
    return temp


def list_rules(search=""):
    sql = ("SELECT r.id, r.name, c.name, r.description, r.examples FROM rule r "
           "JOIN rule_category c ON c.id = r.id_category WHERE r.deleted_at IS NULL")
    p = {}
    if search:
        sql += " AND (r.name LIKE :l OR r.description LIKE :l OR r.examples LIKE :l)"; p["l"] = _like(search)
    return [(i, (n, c, short(d, 90), short(e, 60))) for i, n, c, d, e in rows(sql + " ORDER BY r.id", **p)]


def get_rule(rid):
    return one("SELECT name, id_category, description, examples FROM rule WHERE id = :i", i=rid)


def save_rule(actor, rid, name, cat, desc, examples):
    perm.require("rules", "create" if rid is None else "update")
    with SessionLocal.begin() as s:
        if rid is None:
            res = s.execute(text("INSERT INTO rule (id_category, name, description, examples) VALUES (:c, :n, :d, :e)"),
                            {"c": cat, "n": name, "d": desc, "e": examples or None})
            write_audit(s, actor, "create", "rule", new={"id": res.lastrowid, "name": name})
            return res.lastrowid
        s.execute(text("UPDATE rule SET id_category = :c, name = :n, description = :d, examples = :e WHERE id = :i"),
                  {"c": cat, "n": name, "d": desc, "e": examples or None, "i": rid})
        write_audit(s, actor, "update", "rule", new={"id": rid, "name": name})
        return rid


def list_categories_table():
    return [(i, (n, c)) for i, n, c in rows(
        "SELECT c.id, c.name, COUNT(r.id) FROM rule_category c LEFT JOIN rule r "
        "ON r.id_category = c.id AND r.deleted_at IS NULL GROUP BY c.id, c.name ORDER BY c.id")]


def list_words_table(search=""):
    sql = "SELECT id, spelling, part_of_speech, translation, transcription FROM word"
    p = {}
    if search:
        sql += " WHERE spelling LIKE :l OR translation LIKE :l"; p["l"] = _like(search)
    return [(i, (a, b, c, d or "")) for i, a, b, c, d in rows(sql + " ORDER BY spelling", **p)]


def list_exercises(search=""):
    sql = ("SELECT e.id, e.type, e.content, e.correct_answer, r.name, e.difficulty FROM exercise e "
           "LEFT JOIN rule r ON r.id = e.id_rule WHERE e.deleted_at IS NULL")
    p = {}
    if search:
        sql += " AND (e.content LIKE :l OR e.correct_answer LIKE :l)"; p["l"] = _like(search)
    return [(i, (TYPE_RU.get(t, t), short(c, 60), a, r or "—", d)) for i, t, c, a, r, d in rows(sql + " ORDER BY e.id", **p)]


def get_exercise(eid):
    return one("SELECT type, content, id_rule, difficulty, explanation, correct_answer FROM exercise WHERE id = :i", i=eid)


def save_exercise(actor, eid, etype, content, rule_id, difficulty, explanation, answer):
    perm.require("exercises", "create" if eid is None else "update")
    p = {"t": etype, "c": content, "r": rule_id, "d": difficulty, "x": explanation or None, "a": answer}
    with SessionLocal.begin() as s:
        if eid is None:
            res = s.execute(text("INSERT INTO exercise (type, content, id_rule, difficulty, explanation, correct_answer) "
                                 "VALUES (:t, :c, :r, :d, :x, :a)"), p)
            write_audit(s, actor, "create", "exercise", new={"id": res.lastrowid})
            return res.lastrowid
        p["i"] = eid
        s.execute(text("UPDATE exercise SET type = :t, content = :c, id_rule = :r, difficulty = :d, "
                       "explanation = :x, correct_answer = :a WHERE id = :i"), p)
        write_audit(s, actor, "update", "exercise", new={"id": eid})
        return eid




WORD_CACHE = paths.DATA_DIR / "offline_words.json"


def _word_maps():
    try:
        maps = _word_maps_db()
    except Exception as e:
        if not offline.is_connection_error(e) or not WORD_CACHE.exists():
            raise
        d = json.loads(WORD_CACHE.read_text(encoding="utf-8"))
        return ({k: tuple(v) for k, v in d["dictionary"].items()}, {int(k): v for k, v in d["info"].items()},
                {int(k): tuple(v) for k, v in d["rules"].items()})
    try:
        WORD_CACHE.write_text(json.dumps({"dictionary": maps[0], "info": maps[1], "rules": maps[2]}, ensure_ascii=False),
                              encoding="utf-8")
    except OSError:
        pass
    return maps


def _word_maps_db():
    dictionary, word_info = {}, {}
    for wid, sp, tr, pos, ts in rows("SELECT id, spelling, translation, part_of_speech, transcription FROM word"):
        dictionary[sp.lower()] = (wid, sp)
        word_info[wid] = f"{sp}: {tr} ({POS_RU.get(pos, pos)})" + (f" {ts}" if ts else "")
    rule_by_word = {}
    for wid, rid, rname, rdesc in rows(
            "SELECT rw.id_word, r.id, r.name, r.description FROM rule_word rw JOIN rule r ON r.id = rw.id_rule "
            "WHERE r.deleted_at IS NULL"):
        rule_by_word.setdefault(wid, (rid, rname, rdesc))
    return dictionary, word_info, rule_by_word


def _enrich(item, wid, word_info, rule_by_word):
    rule = rule_by_word.get(wid) if wid else None
    item.update({"id_word": wid, "info": word_info.get(wid), "rule_id": rule[0] if rule else None,
                 "rule": f"{rule[1]}: {rule[2]}" if rule else None})
    return item


def _local_matches(content):
    words = {}
    for w in re.findall(r"[A-Za-z']+", content):
        words.setdefault(w.lower(), w)
    dictionary, word_info, rule_by_word = _word_maps()
    found = []
    for low, original in words.items():
        if low in dictionary or len(low) < 3:
            continue
        close = difflib.get_close_matches(low, dictionary.keys(), n=1, cutoff=0.8)
        if close:
            wid, correct = dictionary[close[0]]
            found.append(_enrich({"wrong": original, "right": correct, "type": "spelling", "offset": None, "length": None,
                                  "message": f"Возможная опечатка: «{original}» → «{correct}»"},
                                 wid, word_info, rule_by_word))
    return found


def _lt_matches(content, matches):
    dictionary, word_info, rule_by_word = _word_maps()
    found = []
    for m in matches:
        rule = m.get("rule") or {}
        cat = (rule.get("category") or {}).get("id", "")
        if cat in _LT_SKIP:
            continue
        off, ln = int(m.get("offset", 0)), int(m.get("length", 0))
        wrong = content[off:off + ln]
        reps = [x.get("value", "") for x in (m.get("replacements") or [])[:3]]
        issue = rule.get("issueType", "")
        if cat == "PUNCTUATION":
            typ = "punctuation"
        elif cat == "TYPOS" or issue == "misspelling":
            typ = "spelling"
        elif cat in ("GRAMMAR", "CONFUSED_WORDS") or issue == "grammar":
            typ = "grammar"
        else:
            typ = "other"
        wid = (dictionary.get(wrong.lower()) or dictionary.get((reps[0] if reps else "").lower()) or (None,))[0]
        found.append(_enrich({"wrong": wrong, "right": " / ".join(reps), "type": typ, "offset": off, "length": ln,
                              "message": m.get("message") or m.get("shortMessage") or "Возможная ошибка"},
                             wid, word_info, rule_by_word))
    return found


def _save_check(uid, content, found, cache_id=None):
    created = datetime.now().replace(microsecond=0)
    try:
        _write_check(uid, content, found, cache_id, created)
    except Exception as e: 
        if not offline.is_connection_error(e):
            raise
        offline.enqueue("check", {"uid": uid, "content": content, "found": found, "created": created.isoformat(sep=" ")})


def _write_check(uid, content, found, cache_id, created):
    with SessionLocal.begin() as s:
        tid = s.execute(text("INSERT INTO `text` (content, creation_date, id_user) VALUES (:c, :d, :u)"),
                        {"c": content, "d": created, "u": uid}).lastrowid
        vid = s.execute(text("INSERT INTO verify (`date`, id_text) VALUES (:d, :t)"), {"d": created, "t": tid}).lastrowid
        s.execute(text("UPDATE verify SET status = 'in_progress' WHERE id = :v"), {"v": vid})
        for f in found:
            s.execute(text("INSERT INTO error (id_verify, type, message, correct_format, incorrect_format, id_rule, id_word, id_api_cache) "
                           "VALUES (:v, :t, :m, :r, :w, :ri, :wi, :ci)"),
                      {"v": vid, "t": f["type"], "m": f["message"], "r": f["right"][:255], "w": f["wrong"][:255],
                       "ri": f["rule_id"], "wi": f["id_word"], "ci": cache_id})
        s.execute(text("UPDATE verify SET status = 'done', errors_count = :n WHERE id = :v"), {"n": len(found), "v": vid})
        write_audit(s, uid, "check", "verify", new={"id": vid, "errors": len(found)})


def check_text(uid, content):
    found = _local_matches(content)
    _save_check(uid, content, found)
    return found


def list_history(uid, search="", status=None, d_from=None, d_to=None, min_errors=None, trim=True):
    sql = ("SELECT v.id, v.date, v.status, v.errors_count, t.content FROM verify v "
           "JOIN `text` t ON t.id = v.id_text WHERE t.id_user = :u AND v.deleted_at IS NULL")
    p = {"u": uid}
    if search:
        sql += " AND t.content LIKE :l"; p["l"] = _like(search)
    if status:
        sql += " AND v.status = :st"; p["st"] = status
    if d_from:
        sql += " AND v.date >= :df"; p["df"] = datetime.combine(d_from, datetime.min.time())
    if d_to:
        sql += " AND v.date < :dt"; p["dt"] = datetime.combine(d_to, datetime.min.time()) + timedelta(days=1)
    if min_errors is not None:
        sql += " AND v.errors_count >= :me"; p["me"] = min_errors
    return [(i, (fmt_dt(d), STATUS_RU.get(st, st), n, short(c) if trim else c))
            for i, d, st, n, c in rows(sql + " ORDER BY v.date DESC", **p)]


def get_verify_text(uid, vid):
    r = one("SELECT t.content FROM verify v JOIN `text` t ON t.id = v.id_text WHERE v.id = :v AND t.id_user = :u", v=vid, u=uid)
    return r[0] if r else None


def delete_verify(uid, vid):
    with SessionLocal.begin() as s:
        s.execute(text("UPDATE verify v JOIN `text` t ON t.id = v.id_text SET v.deleted_at = NOW() "
                       "WHERE v.id = :v AND t.id_user = :u AND v.deleted_at IS NULL"), {"v": vid, "u": uid})
        write_audit(s, uid, "delete", "verify", old={"id": vid})


def progress(uid):
    att, ok = one("SELECT COUNT(*), COALESCE(SUM(is_correct), 0) FROM exercise_attempt WHERE id_user = :u", u=uid)
    errs, checks = one("SELECT COALESCE(SUM(v.errors_count), 0), COUNT(*) FROM verify v JOIN `text` t ON t.id = v.id_text "
                       "WHERE t.id_user = :u AND v.deleted_at IS NULL", u=uid)
    return int(att), int(ok), int(errs), int(checks)


def recent_attempts(uid, limit=100, trim=True):
    data = rows("SELECT a.id, a.created_at, e.type, e.content, a.user_answer, a.is_correct FROM exercise_attempt a "
                "JOIN exercise e ON e.id = a.id_exercise WHERE a.id_user = :u ORDER BY a.created_at DESC, a.id DESC LIMIT :n",
                u=uid, n=limit)
    return [(i, (fmt_dt(d), TYPE_RU.get(t, t), short(c, 50) if trim else c, a, "Верно" if ok else "Неверно"))
            for i, d, t, c, a, ok in data]


def start_session(uid, category_id, count):
    sql = ("SELECT e.id, e.type, e.content FROM exercise e LEFT JOIN rule r ON r.id = e.id_rule "
           "WHERE e.deleted_at IS NULL AND e.is_active = 1")
    p = {"n": count}
    if category_id:
        sql += " AND r.id_category = :c"; p["c"] = category_id
    items = rows(sql + " ORDER BY RAND() LIMIT :n", **p)
    if not items:
        return None, []
    for eid, correct, expl in rows("SELECT id, correct_answer, explanation FROM exercise WHERE id IN (" +
                                   ",".join(str(int(i[0])) for i in items) + ")"):
        _ANSWER_CACHE[eid] = (correct, expl)  # понадобится, если связь с БД пропадёт посреди сеанса
    with SessionLocal.begin() as s:
        sid = s.execute(text("INSERT INTO exercise_session (id_user, id_category, total_count, status) "
                             "VALUES (:u, :c, :t, 'in_progress')"), {"u": uid, "c": category_id, "t": len(items)}).lastrowid
    return sid, items


_ANSWER_CACHE = {}


def submit_attempt(uid, sid, exercise_id, answer):
    try:
        correct, expl = one("SELECT correct_answer, explanation FROM exercise WHERE id = :i", i=exercise_id)
    except Exception as e:  
        if not offline.is_connection_error(e) or exercise_id not in _ANSWER_CACHE:
            raise
        correct, expl = _ANSWER_CACHE[exercise_id]
    ok = answer.strip().lower() == correct.strip().lower()
    created = datetime.now().replace(microsecond=0)
    try:
        with SessionLocal.begin() as s:
            s.execute(text("INSERT INTO exercise_attempt (created_at, user_answer, is_correct, id_session, id_user, id_exercise) "
                           "VALUES (:c, :a, :ok, :s, :u, :e)"),
                      {"c": created, "a": answer, "ok": int(ok), "s": sid, "u": uid, "e": exercise_id})
    except Exception as e: 
        if not offline.is_connection_error(e):
            raise
        offline.enqueue("attempt", {"created": created.isoformat(sep=" "), "answer": answer, "ok": int(ok),
                                    "sid": sid, "uid": uid, "eid": exercise_id})
    return ok, correct, expl


def finish_session(sid, status):
    with SessionLocal.begin() as s:
        s.execute(text("UPDATE exercise_session SET status = :st, finished_at = NOW() WHERE id = :i"), {"st": status, "i": sid})



def list_results(student=None, etype=None, correct=None, days=None, trim=True):
    sql = ("SELECT a.id, a.created_at, u.full_name, e.type, e.content, a.user_answer, a.is_correct FROM exercise_attempt a "
           "JOIN `user` u ON u.id = a.id_user JOIN exercise e ON e.id = a.id_exercise WHERE 1 = 1")
    p = {}
    if student:
        sql += " AND a.id_user = :s"; p["s"] = student
    if etype:
        sql += " AND e.type = :t"; p["t"] = etype
    if correct is not None:
        sql += " AND a.is_correct = :c"; p["c"] = correct
    if days:
        sql += " AND a.created_at >= :d"; p["d"] = datetime.now() - timedelta(days=days)
    data = rows(sql + " ORDER BY a.created_at DESC, a.id DESC LIMIT 1000", **p)
    return [(i, (fmt_dt(d), n, TYPE_RU.get(t, t), short(c, 50) if trim else c, a, "Верно" if ok else "Неверно"))
            for i, d, n, t, c, a, ok in data]



def dashboard():
    users = one("SELECT COUNT(*) FROM `user` WHERE deleted_at IS NULL")[0]
    checks = one("SELECT COUNT(*) FROM verify WHERE date >= :d", d=datetime.now() - timedelta(days=1))[0]
    exports = one("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'export%' AND created_at >= :d",
                  d=datetime.now() - timedelta(days=30))[0]
    return users, checks, exports


def audit_rows(user_id=None, action=None, days=None, limit=500):
    sql = ("SELECT a.id, a.created_at, u.login, a.action, a.`object` FROM audit_log a "
           "JOIN `user` u ON u.id = a.id_user WHERE 1 = 1")
    p = {"n": limit}
    if user_id:
        sql += " AND a.id_user = :u"; p["u"] = user_id
    if action:
        sql += " AND a.action = :a"; p["a"] = action
    if days:
        sql += " AND a.created_at >= :d"; p["d"] = datetime.now() - timedelta(days=days)
    return [(i, (fmt_dt(d), lg, ac, ob)) for i, d, lg, ac, ob in rows(sql + " ORDER BY a.id DESC LIMIT :n", **p)]


def session_rows(user_id=None, days=None, limit=500):
    sql = ("SELECT s.id, s.started_at, u.login, s.device, s.ip, s.last_seen, s.revoked FROM user_session s "
           "JOIN `user` u ON u.id = s.id_user WHERE 1 = 1")
    p = {"n": limit}
    if user_id:
        sql += " AND s.id_user = :u"; p["u"] = user_id
    if days:
        sql += " AND s.started_at >= :d"; p["d"] = datetime.now() - timedelta(days=days)
    return [(i, (fmt_dt(a), lg, dv or "", ip or "", fmt_dt(ls), "Да" if rv else "Нет"))
            for i, a, lg, dv, ip, ls, rv in rows(sql + " ORDER BY s.id DESC LIMIT :n", **p)]


def audit_actions():
    return [r[0] for r in rows("SELECT DISTINCT action FROM audit_log ORDER BY action")]


SECRET_SETTINGS = {"api_key"} 


def get_settings():
    cfg = {k: v for k, v in rows("SELECT `key`, `value` FROM app_setting")}
    return {k: (secrets_store.decrypt(v) if k in SECRET_SETTINGS and v else v) for k, v in cfg.items()}


def cache_info():
    n, size = one("SELECT COUNT(*), COALESCE(SUM(LENGTH(response)), 0) FROM api_cache")
    return int(n), int(size)


def clear_cache(actor):
    perm.require("api", "delete")
    with SessionLocal.begin() as s:
        n = s.execute(text("DELETE FROM api_cache")).rowcount
        write_audit(s, actor, "clear_cache", "api_cache", old={"rows": n})
    return n



def save_settings(actor, values):
    """Сохраняет настройки в app_setting. В аудит ключ API не попадает."""
    perm.require("api", "update")
    with SessionLocal.begin() as s:
        for k, v in values.items():
            stored = secrets_store.encrypt(str(v)) if k in SECRET_SETTINGS else str(v)
            s.execute(text("INSERT INTO app_setting (`key`, `value`) VALUES (:k, :v) "
                           "ON DUPLICATE KEY UPDATE `value` = :v"), {"k": k, "v": stored})
        write_audit(s, actor, "update_settings", "app_setting",
                    new={k: ("***" if k == "api_key" else v) for k, v in values.items()})


EXPORT_TITLES = {
    "rules": "Правила", "exercises": "Упражнения", "results": "Результаты", "users": "Пользователи",
    "audit": "Журнал аудита", "history": "История проверок", "attempts": "Последние попытки",
    "categories": "Категории правил", "words": "Слова", "rule_words": "Связи правил и слов",
    "applog": "Журнал приложения",
}
EXPORT_ALL_KEYS = ["categories", "rules", "words", "rule_words", "exercises", "results"]
EXPORT_ALL_ADMIN_KEYS = ["users", "audit"]


def export_dataset(kind, uid=None):
    """Возвращает (заголовки, строки) с полными текстами. history/attempts - только данные пользователя uid."""
    perm.require(EXPORT_ENTITY.get(kind, "results"), "export") if kind not in ("history", "attempts") else None
    if kind == "rules":
        return (["name", "category", "description", "examples"],
                rows("SELECT r.name, c.name, r.description, COALESCE(r.examples, '') FROM rule r "
                     "JOIN rule_category c ON c.id = r.id_category WHERE r.deleted_at IS NULL ORDER BY r.id"))
    if kind == "exercises":
        return (["type", "content", "correct_answer", "rule", "difficulty", "explanation"],
                rows("SELECT e.type, e.content, e.correct_answer, COALESCE(r.name, ''), e.difficulty, COALESCE(e.explanation, '') "
                     "FROM exercise e LEFT JOIN rule r ON r.id = e.id_rule WHERE e.deleted_at IS NULL ORDER BY e.id"))
    if kind == "applog":
        return ["Время", "Уровень", "Источник", "Сообщение"], app_logging.read_log(limit=5000)
    if kind == "categories":
        return ["name"], rows("SELECT name FROM rule_category ORDER BY id")
    if kind == "words":
        return (["spelling", "part_of_speech", "translation", "transcription"],
                rows("SELECT spelling, part_of_speech, translation, COALESCE(transcription, '') FROM word ORDER BY spelling"))
    if kind == "rule_words":
        return (["rule", "word", "relation"],
                rows("SELECT r.name, w.spelling, rw.relation_type FROM rule_word rw JOIN rule r ON r.id = rw.id_rule "
                     "JOIN word w ON w.id = rw.id_word WHERE r.deleted_at IS NULL ORDER BY r.id, w.spelling"))
    if kind == "results":
        return ["Дата", "Ученик", "Тип", "Задание", "Ответ", "Результат"], [v for _, v in list_results(trim=False)]
    if kind == "users": 
        return ["ФИО", "Логин", "Email", "Роль", "Статус", "Последний вход"], [v for _, v in list_users()]
    if kind == "audit":
        return ["Время", "Пользователь", "Действие", "Объект"], [v for _, v in audit_rows(limit=5000)]
    if kind == "history":
        return ["Дата", "Статус", "Ошибок", "Текст"], [v for _, v in list_history(uid, trim=False)]
    if kind == "attempts":
        return ["Дата", "Тип", "Задание", "Ваш ответ", "Результат"], [v for _, v in recent_attempts(uid, 5000, trim=False)]
    raise ValueError("Неизвестный набор данных.")



def log_export(actor, kind, fmt, count):
    app_logging.get("export").info("Экспорт: %s, формат %s, строк %s", kind, fmt, count)
    with SessionLocal.begin() as s:
        write_audit(s, actor, "export", kind, new={"format": fmt, "rows": count})

