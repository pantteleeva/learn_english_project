import difflib
import re
from datetime import datetime, timedelta

from sqlalchemy import text

import app_logging
import i18n
import json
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


ENTITY_OF_TABLE = {"user": "users", "rule": "rules", "exercise": "exercises", "verify": None}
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


CHECK_URL_DEFAULT = "https://api.languagetool.org/v2/check"
CHECK_MAX_BYTES = 20000
_LT_SKIP = {"STYLE", "REDUNDANCY", "TYPOGRAPHY", "PLAIN_ENGLISH", "SEMANTICS", "WIKIPEDIA", "COLLOQUIALISMS"}
ERROR_TYPE_RU = {"spelling": "орфография", "grammar": "грамматика", "punctuation": "пунктуация", "other": "другое"}


def _word_maps():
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


def check_text_api(uid, content):
    import hashlib
    import json
    from datetime import datetime, timedelta
    import api_client

    cfg = get_settings()
    url = cfg.get("check_api_url") or CHECK_URL_DEFAULT
    lang = cfg.get("check_language") or "en-US"
    timeout = int(cfg.get("api_timeout") or 10)
    retries = int(cfg.get("api_retries") or 2)
    ttl = int(cfg.get("cache_ttl_days") or 7)
    if "api.languagetool.org" in url and len(content.encode("utf-8")) > CHECK_MAX_BYTES:
        raise ValueError("Текст слишком длинный для публичного API (максимум около 20 000 символов). Разбейте его на части.")

    key = hashlib.sha256(f"{lang}\n{content}".encode("utf-8")).hexdigest()
    cached = rows("SELECT id, response, fetched_at, ttl_days, status FROM api_cache WHERE type = 'check' AND request_key = :k", k=key)
    cached = cached[0] if cached else None
    fresh = bool(cached and cached[4] == "actual" and cached[2] + timedelta(days=cached[3]) > datetime.now())

    if fresh:
        matches, source, note, fetched, cache_id = json.loads(cached[1])["matches"], "cache", "", cached[2], cached[0]
    else:
        try:
            data = api_client.languagetool_check(url, content, lang, timeout, retries)
            matches = data.get("matches", [])
            payload = json.dumps({"language": lang, "matches": matches}, ensure_ascii=False)
            with SessionLocal.begin() as s:
                s.execute(text("INSERT INTO api_cache (type, request_key, response, ttl_days, status) "
                               "VALUES ('check', :k, :r, :t, 'actual') "
                               "ON DUPLICATE KEY UPDATE response = :r, fetched_at = NOW(), ttl_days = :t, status = 'actual'"),
                          {"k": key, "r": payload, "t": ttl})
            cache_id = one("SELECT id FROM api_cache WHERE type = 'check' AND request_key = :k", k=key)[0]
            source, note, fetched = "api", "", datetime.now()
        except api_client.ApiError as e:
            if cached:
                matches, source, note, fetched, cache_id = json.loads(cached[1])["matches"], "cache_stale", str(e), cached[2], cached[0]
            else:
                found = _local_matches(content)
                _save_check(uid, content, found)
                return {"found": found, "source": "local", "note": str(e), "fetched_at": None}

    found = _lt_matches(content, matches)
    _save_check(uid, content, found, cache_id)
    return {"found": found, "source": source, "note": note, "fetched_at": fetched}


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
    with SessionLocal.begin() as s:
        sid = s.execute(text("INSERT INTO exercise_session (id_user, id_category, total_count, status) "
                             "VALUES (:u, :c, :t, 'in_progress')"), {"u": uid, "c": category_id, "t": len(items)}).lastrowid
    return sid, items


def submit_attempt(uid, sid, exercise_id, answer):
    correct, expl = one("SELECT correct_answer, explanation FROM exercise WHERE id = :i", i=exercise_id)
    ok = answer.strip().lower() == correct.strip().lower()
    created = datetime.now().replace(microsecond=0)
    with SessionLocal.begin() as s:
        s.execute(text("INSERT INTO exercise_attempt (created_at, user_answer, is_correct, id_session, id_user, id_exercise) "
                       "VALUES (:c, :a, :ok, :s, :u, :e)"),
                  {"c": created, "a": answer, "ok": int(ok), "s": sid, "u": uid, "e": exercise_id})
    return ok, correct, expl


def finish_session(sid, status):
    with SessionLocal.begin() as s:
        s.execute(text("UPDATE exercise_session SET status = :st, finished_at = NOW() WHERE id = :i"), {"st": status, "i": sid})


def _answer_filter(student=None, etype=None, correct=None, days=None):
    sql, p = "", {}
    if student:
        sql += " AND a.id_user = :s"; p["s"] = student
    if etype:
        sql += " AND e.type = :t"; p["t"] = etype
    if correct is not None:
        sql += " AND a.is_correct = :c"; p["c"] = correct
    if days:
        sql += " AND a.created_at >= :d"; p["d"] = datetime.now() - timedelta(days=days)
    return sql, p


def chart_answers_days(student=None, etype=None, correct=None, days=14):
    start = (datetime.now() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    where, p = _answer_filter(student, etype, correct)
    data = {d: (int(ok), int(bad)) for d, ok, bad in rows(
        "SELECT DATE(a.created_at), SUM(a.is_correct = 1), SUM(a.is_correct = 0) FROM exercise_attempt a "
        "JOIN exercise e ON e.id = a.id_exercise WHERE a.created_at >= :st" + where + " GROUP BY DATE(a.created_at)", st=start, **p)}
    out = []
    for i in range(days):
        day = (start + timedelta(days=i)).date()
        ok, bad = data.get(day, (0, 0))
        out.append((day.strftime("%d.%m"), ok, bad))
    return out


def chart_answers_types(student=None, etype=None, correct=None, days=None):
    where, p = _answer_filter(student, etype, correct, days)
    return [(TYPE_RU.get(t, t), int(ok), int(bad)) for t, ok, bad in rows(
        "SELECT e.type, SUM(a.is_correct = 1), SUM(a.is_correct = 0) FROM exercise_attempt a "
        "JOIN exercise e ON e.id = a.id_exercise WHERE 1 = 1" + where + " GROUP BY e.type", **p)]


def list_results(student=None, etype=None, correct=None, days=None, trim=True):
    where, p = _answer_filter(student, etype, correct, days)
    sql = ("SELECT a.id, a.created_at, u.full_name, e.type, e.content, a.user_answer, a.is_correct FROM exercise_attempt a "
           "JOIN `user` u ON u.id = a.id_user JOIN exercise e ON e.id = a.id_exercise WHERE 1 = 1" + where)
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


def export_all(include_admin):
    out = []
    for k in EXPORT_ALL_KEYS + (EXPORT_ALL_ADMIN_KEYS if include_admin else []):
        if not perm.can(EXPORT_ENTITY[k], "export"):
            continue
        headers, data = export_dataset(k)
        out.append((k, EXPORT_TITLES[k], headers, data))
    return out


def log_export(actor, kind, fmt, count):
    app_logging.get("export").info("Экспорт: %s, формат %s, строк %s", kind, fmt, count)
    with SessionLocal.begin() as s:
        write_audit(s, actor, "export", kind, new={"format": fmt, "rows": count})


_ALIASES = {
    "name": ("name", "название"), "category": ("category", "категория"),
    "description": ("description", "описание"), "examples": ("examples", "примеры"),
    "type": ("type", "тип"), "content": ("content", "задание"),
    "correct_answer": ("correct_answer", "ответ", "правильный ответ"), "rule": ("rule", "правило"),
    "difficulty": ("difficulty", "сложность"), "explanation": ("explanation", "пояснение"),
    "spelling": ("spelling", "слово"), "part_of_speech": ("part_of_speech", "часть речи"),
    "translation": ("translation", "перевод"), "transcription": ("transcription", "транскрипция"),
    "word": ("word",), "relation": ("relation", "связь"),
    "full_name": ("full_name", "фио"), "login": ("login", "логин"),
    "email": ("email", "e-mail", "почта"), "role": ("role", "роль"),
}


def _norm(rec):
    low = {k.strip().lower(): v for k, v in rec.items()}
    return {field: next((low[a] for a in names if a in low), "") for field, names in _ALIASES.items()}


def detect_import_kind(headers):
    h = {x.strip().lower() for x in headers}
    has = lambda f: any(a in h for a in _ALIASES[f])
    if has("content") and has("correct_answer"):
        return "exercises"
    if has("name") and has("description"):
        return "rules"
    if has("spelling") and has("translation"):
        return "words"
    if has("rule") and has("word"):
        return "rule_words"
    if has("login") and has("email"):
        return "users"
    if has("name"):
        return "categories"
    return None


IMPORT_ORDER = ["categories", "rules", "words", "rule_words", "exercises", "users"]
IMPORT_KIND_RU = {"categories": "категорий правил", "rules": "правил", "words": "слов",
                  "rule_words": "связей правил и слов", "exercises": "упражнений", "users": "пользователей"}
IMPORT_HINT = ("Ожидаются таблицы: категории (name), правила (name, category, description), слова (spelling, translation), "
               "связи (rule, word), упражнения (type, content, correct_answer), пользователи (full_name, login, email, role).")


IMPORT_FIELDS = {
    "rules": [("name", "Название", True), ("category", "Категория", True), ("description", "Описание", True), ("examples", "Примеры", False)],
    "exercises": [("type", "Тип", True), ("content", "Задание", True), ("correct_answer", "Правильный ответ", True),
                  ("rule", "Правило", False), ("difficulty", "Сложность", False), ("explanation", "Пояснение", False)],
    "words": [("spelling", "Слово", True), ("translation", "Перевод", True), ("part_of_speech", "Часть речи", False),
              ("transcription", "Транскрипция", False)],
    "categories": [("name", "Название", True)],
    "rule_words": [("rule", "Правило", True), ("word", "Слово", True), ("relation", "Связь (example/exception)", False)],
    "users": [("full_name", "ФИО", True), ("login", "Логин", True), ("email", "Email", True), ("role", "Роль", False)],
}
LAST_IMPORT_ERRORS = []


def auto_mapping(kind, headers):
    low = {h.strip().lower(): h for h in headers}
    return {field: next((low[a] for a in _ALIASES.get(field, (field,)) if a in low), None)
            for field, _label, _req in IMPORT_FIELDS[kind]}


def apply_mapping(records, mapping):
    return [{field: rec.get(col, "") for field, col in mapping.items() if col} for rec in records]


def missing_required(kind, mapping):
    return [label for field, label, req in IMPORT_FIELDS[kind] if req and not mapping.get(field)]


def preview_rows(kind, records, mapping, limit=15):
    out = []
    for rec in apply_mapping(records[:limit], mapping):
        empty = [lbl for f, lbl, req in IMPORT_FIELDS[kind] if req and not rec.get(f, "").strip()]
        out.append((rec, "Не заполнено: " + ", ".join(empty) if empty else "Готово"))
    return out


def plan_import(sections, allow_users):
    plan, notes = [], []
    for name, headers, records in sections:
        kind = detect_import_kind(headers)
        if kind is None:
            notes.append(f"«{name}»: не удалось определить содержимое, пропущено")
        elif kind == "users" and not allow_users:
            notes.append(f"«{name}»: импорт пользователей доступен только администратору, пропущено")
        elif not records:
            notes.append(f"«{name}»: нет данных")
        else:
            plan.append((kind, records))
    plan.sort(key=lambda p: IMPORT_ORDER.index(p[0]))
    return plan, notes


def run_import(actor, plan):
    lines, creds = [], []
    LAST_IMPORT_ERRORS.clear()
    for kind, records in plan:
        if kind == "users":
            added, dups, errors, creds = import_users(actor, records)
        else:
            added, dups, errors = import_records(actor, records, kind)
        LAST_IMPORT_ERRORS.extend((IMPORT_KIND_RU[kind], e) for e in errors)
        line = f"{IMPORT_KIND_RU[kind].capitalize()}: добавлено {added}, дубликатов {dups}, ошибок {len(errors)}"
        if errors:
            line += "\n    " + "\n    ".join(errors[:5]) + ("\n    …" if len(errors) > 5 else "")
        lines.append(line)
        app_logging.get("import").info("Импорт %s: добавлено %s, дубликатов %s, ошибок %s", kind, added, dups, len(errors))
    return lines, creds


def _import_simple(actor, records, kind):
    errors, added, dups = [], 0, 0
    pos_by = {k: k for k in POS_RU}
    pos_by.update({v.lower(): k for k, v in POS_RU.items()})
    with SessionLocal.begin() as s:
        s.connection(execution_options={"isolation_level": "SERIALIZABLE"})
        if kind == "categories":
            seen = {r[0].lower() for r in s.execute(text("SELECT name FROM rule_category")).all()}
        elif kind == "words":
            seen = {r[0].lower() for r in s.execute(text("SELECT spelling FROM word")).all()}
        else:
            rules = {n.lower(): i for i, n in rules_short()}
            words = {sp.lower(): i for i, sp in s.execute(text("SELECT id, spelling FROM word")).all()}
            seen = {(a, b) for a, b in s.execute(text("SELECT id_rule, id_word FROM rule_word")).all()}
        for n, raw in enumerate(records, start=2):
            rec = _norm(raw)
            if kind == "categories":
                name = rec["name"]
                if not name or len(name) > 100:
                    errors.append(f"строка {n}: название пустое или длиннее 100 символов"); continue
                if name.lower() in seen:
                    dups += 1; continue
                s.execute(text("INSERT INTO rule_category (name) VALUES (:n)"), {"n": name})
                seen.add(name.lower())
            elif kind == "words":
                sp, tr = rec["spelling"], rec["translation"]
                if not sp or not tr or len(sp) > 255 or len(tr) > 255:
                    errors.append(f"строка {n}: слово и перевод обязательны (до 255 символов)"); continue
                pos = pos_by.get(rec["part_of_speech"].lower()) if rec["part_of_speech"] else "other"
                if pos is None:
                    errors.append(f"строка {n}: неизвестная часть речи «{rec['part_of_speech']}»"); continue
                if sp.lower() in seen:
                    dups += 1; continue
                s.execute(text("INSERT INTO word (spelling, part_of_speech, translation, transcription) VALUES (:a,:b,:c,:d)"),
                          {"a": sp, "b": pos, "c": tr, "d": rec["transcription"] or None})
                seen.add(sp.lower())
            else:
                rid, wid = rules.get(rec["rule"].lower()), words.get(rec["word"].lower())
                rel = (rec["relation"] or "example").lower()
                if rid is None or wid is None:
                    errors.append(f"строка {n}: не найдено правило «{rec['rule']}» или слово «{rec['word']}»"); continue
                if rel not in ("example", "exception"):
                    errors.append(f"строка {n}: связь должна быть example или exception"); continue
                if (rid, wid) in seen:
                    dups += 1; continue
                s.execute(text("INSERT INTO rule_word (id_rule, id_word, relation_type) VALUES (:r,:w,:t)"),
                          {"r": rid, "w": wid, "t": rel})
                seen.add((rid, wid))
            added += 1
        write_audit(s, actor, "import", kind, new={"added": added, "duplicates": dups, "errors": len(errors)})
    return added, dups, errors


def import_users(actor, records):
    perm.require("users", "import")
    errors, added, dups, creds = [], 0, 0, []
    role_ids = {n.lower(): i for i, n in roles()}
    role_ids.update({"user": 1, "prepod": 2, "admin": 3})
    default_role = role_ids.get("ученик", 1)
    taken = rows("SELECT LOWER(login), LOWER(email) FROM `user`")
    logins, emails = {t[0] for t in taken}, {t[1] for t in taken}
    for n, raw in enumerate(records, start=2):
        rec = _norm(raw)
        name, login, email = rec["full_name"], rec["login"], rec["email"]
        if not name or len(login) < 3 or "@" not in email or "." not in email.split("@")[-1]:
            errors.append(f"строка {n}: нужны ФИО, логин (от 3 символов) и корректный email"); continue
        role = role_ids.get(rec["role"].lower()) if rec["role"] else default_role
        if role is None:
            errors.append(f"строка {n}: неизвестная роль «{rec['role']}»"); continue
        if login.lower() in logins or email.lower() in emails:
            dups += 1; continue
        try:
            temp = create_user(actor, name, login, email, role)
        except Exception as e:
            errors.append(f"строка {n}: {e}"); continue
        logins.add(login.lower()); emails.add(email.lower())
        creds.append((login, temp))
        added += 1
    return added, dups, errors, creds


def import_records(actor, records, kind):
    perm.require(IMPORT_ENTITY[kind], "import")
    if kind in ("categories", "words", "rule_words"):
        return _import_simple(actor, records, kind)
    errors, added, dups = [], 0, 0
    cats = {n.lower(): i for i, n in categories()}
    rules = {n.lower(): i for i, n in rules_short()}
    type_by_name = {v.lower(): k for k, v in TYPE_RU.items()}
    type_by_name.update({k: k for k in TYPE_RU})
    with SessionLocal.begin() as s:
        s.connection(execution_options={"isolation_level": "SERIALIZABLE"})
        if kind == "rules":
            seen = {r[0].lower() for r in s.execute(text("SELECT name FROM rule")).all()}
        else:
            seen = {(r[0], r[1].lower()) for r in s.execute(text("SELECT type, content FROM exercise")).all()}
        for n, raw in enumerate(records, start=2):
            rec = _norm(raw)
            if kind == "rules":
                if not rec["name"] or not rec["description"]:
                    errors.append(f"строка {n}: не заполнены название или описание"); continue
                cid = cats.get(rec["category"].lower())
                if cid is None:
                    errors.append(f"строка {n}: категория «{rec['category']}» не найдена"); continue
                if rec["name"].lower() in seen:
                    dups += 1; continue
                s.execute(text("INSERT INTO rule (id_category, name, description, examples) VALUES (:c, :n, :d, :e)"),
                          {"c": cid, "n": rec["name"], "d": rec["description"], "e": rec["examples"] or None})
                seen.add(rec["name"].lower())
            else:
                etype = type_by_name.get(rec["type"].lower())
                if etype is None:
                    errors.append(f"строка {n}: неизвестный тип «{rec['type']}»"); continue
                if not rec["content"] or not rec["correct_answer"]:
                    errors.append(f"строка {n}: не заполнены задание или правильный ответ"); continue
                diff = rec["difficulty"] or "1"
                if not diff.isdigit() or not 1 <= int(diff) <= 3:
                    errors.append(f"строка {n}: сложность должна быть 1, 2 или 3"); continue
                rid = None
                if rec["rule"]:
                    rid = rules.get(rec["rule"].lower())
                    if rid is None:
                        errors.append(f"строка {n}: правило «{rec['rule']}» не найдено"); continue
                key = (etype, rec["content"].lower())
                if key in seen:
                    dups += 1; continue
                s.execute(text("INSERT INTO exercise (type, content, correct_answer, id_rule, explanation, difficulty) "
                               "VALUES (:t, :c, :a, :r, :x, :d)"),
                          {"t": etype, "c": rec["content"], "a": rec["correct_answer"], "r": rid,
                           "x": rec["explanation"] or None, "d": int(diff)})
                seen.add(key)
            added += 1
        write_audit(s, actor, "import", kind[:-1], new={"added": added, "duplicates": dups, "errors": len(errors)})
    return added, dups, errors


def chart_checks_per_day(days=14):
    start = (datetime.now() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    data = {d: (c, e) for d, c, e in rows(
        "SELECT DATE(`date`), COUNT(*), COALESCE(SUM(errors_count), 0) FROM verify "
        "WHERE deleted_at IS NULL AND `date` >= :s GROUP BY DATE(`date`)", s=start)}
    out = []
    for i in range(days):
        day = (start + timedelta(days=i)).date()
        c, e = data.get(day, (0, 0))
        out.append((day.strftime("%d.%m"), int(c), int(e)))
    return out


def chart_top_errors(limit=6):
    return [(w, int(n)) for w, n in rows(
        "SELECT correct_format, COUNT(*) AS n FROM error WHERE correct_format <> '' "
        "GROUP BY correct_format ORDER BY n DESC, correct_format LIMIT " + str(int(limit)))]


def chart_users_by_role():
    return [(n, int(c)) for n, c in rows(
        "SELECT r.name, COUNT(*) FROM `user` u JOIN role r ON r.id = u.id_role "
        "WHERE u.deleted_at IS NULL GROUP BY r.id, r.name ORDER BY r.id")]


def session_start(uid, device, ip):
    with SessionLocal.begin() as s:
        return s.execute(text("INSERT INTO user_session (id_user, device, ip) VALUES (:u, :d, :i)"),
                         {"u": uid, "d": device[:255], "i": ip[:45]}).lastrowid


def session_touch(sid):
    with SessionLocal.begin() as s:
        s.execute(text("UPDATE user_session SET last_seen = NOW() WHERE id = :i AND revoked = 0"), {"i": sid})
        return bool(s.execute(text("SELECT revoked FROM user_session WHERE id = :i"), {"i": sid}).scalar())


def session_end(sid):
    with SessionLocal.begin() as s:
        s.execute(text("UPDATE user_session SET revoked = 1 WHERE id = :i"), {"i": sid})


def list_sessions(only_active=True):
    sql = ("SELECT s.id, u.login, u.full_name, s.device, s.ip, s.started_at, s.last_seen, s.revoked FROM user_session s "
           "JOIN `user` u ON u.id = s.id_user")
    if only_active:
        sql += " WHERE s.revoked = 0 AND s.last_seen >= NOW() - INTERVAL 10 MINUTE"
    return rows(sql + " ORDER BY s.last_seen DESC LIMIT 300")


def revoke_sessions(actor, ids):
    perm.require("users", "update")
    with SessionLocal.begin() as s:
        for i in ids:
            s.execute(text("UPDATE user_session SET revoked = 1 WHERE id = :i"), {"i": i})
        write_audit(s, actor, "revoke_sessions", "user_session", new={"ids": list(ids)})
    return len(ids)


def cache_entries():
    return rows("SELECT id, type, request_key, fetched_at, ttl_days, status, LENGTH(response) FROM api_cache "
                "ORDER BY fetched_at DESC LIMIT 500")


def cache_invalidate(actor, ids):
    perm.require("api", "update")
    with SessionLocal.begin() as s:
        for i in ids:
            s.execute(text("UPDATE api_cache SET status = 'stale' WHERE id = :i"), {"i": i})
        write_audit(s, actor, "cache_invalidate", "api_cache", new={"ids": list(ids)})
    return len(ids)


def cache_delete(actor, ids):
    perm.require("api", "delete")
    with SessionLocal.begin() as s:
        for i in ids:
            s.execute(text("DELETE FROM api_cache WHERE id = :i"), {"i": i})
        write_audit(s, actor, "cache_delete", "api_cache", new={"ids": list(ids)})
    return len(ids)


def cache_cleanup(actor):
    with SessionLocal.begin() as s:
        n = s.execute(text("DELETE FROM api_cache WHERE status = 'stale' OR fetched_at < DATE_SUB(NOW(), INTERVAL ttl_days * 2 DAY)")).rowcount
        if n:
            write_audit(s, actor, "cache_cleanup", "api_cache", new={"deleted": n})
    return n


def get_permissions(role_id):
    cols = ", ".join(f"can_{a}" for a in perm.ACTIONS)
    data = {e: {a: False for a in perm.ACTIONS} for e in perm.ENTITIES}
    for entity, *flags in rows(f"SELECT entity, {cols} FROM role_permission WHERE id_role = :r", r=role_id):
        if entity in data:
            data[entity] = dict(zip(perm.ACTIONS, map(bool, flags)))
    return data


def save_permissions(actor, role_id, data):
    perm.require("users", "update")
    if role_id == 3 and not all(data["users"].values()):
        raise ValueError("Администратору нельзя отключать права на раздел «Пользователи»: он потеряет доступ к управлению.")
    cols = ", ".join(f"can_{a}" for a in perm.ACTIONS)
    marks = ", ".join(f":{a}" for a in perm.ACTIONS)
    upd = ", ".join(f"can_{a} = :{a}" for a in perm.ACTIONS)
    with SessionLocal.begin() as s:
        for entity, flags in data.items():
            s.execute(text(f"INSERT INTO role_permission (id_role, entity, {cols}) VALUES (:r, :e, {marks}) "
                           f"ON DUPLICATE KEY UPDATE {upd}"),
                      {"r": role_id, "e": entity, **{a: int(bool(v)) for a, v in flags.items()}})
        write_audit(s, actor, "update_permissions", "role_permission", new={"role": role_id})
    perm.reload()








def list_templates(uid, kind):
    return [(i, n, json.loads(m) if isinstance(m, str) else m) for i, n, m in rows(
        "SELECT id, name, mapping FROM import_template WHERE id_user = :u AND kind = :k ORDER BY name", u=uid, k=kind)]


def save_template(uid, kind, name, mapping):
    with SessionLocal.begin() as s:
        s.execute(text("INSERT INTO import_template (id_user, kind, name, mapping) VALUES (:u, :k, :n, :m) "
                       "ON DUPLICATE KEY UPDATE mapping = :m"),
                  {"u": uid, "k": kind, "n": name[:100], "m": json.dumps(mapping, ensure_ascii=False)})


def set_active(actor, table, ids, flag):
    assert table in ("rule", "exercise")
    perm.require("rules" if table == "rule" else "exercises", "update")
    with SessionLocal.begin() as s:
        for i in ids:
            s.execute(text(f"UPDATE `{table}` SET is_active = :f WHERE id = :i"), {"f": int(flag), "i": i})
        write_audit(s, actor, "publish" if flag else "unpublish", table, new={"ids": list(ids)})
    return len(ids)


def get_category(cid):
    r = rows("SELECT name FROM rule_category WHERE id = :i", i=cid)
    return r[0][0] if r else None


def save_category(actor, cid, name):
    perm.require("categories", "create" if cid is None else "update")
    name = name.strip()
    if not name or len(name) > 100:
        raise ValueError("Название категории: от 1 до 100 символов.")
    if rows("SELECT 1 FROM rule_category WHERE name = :n AND id <> :i", n=name, i=cid or 0):
        raise ValueError("Категория с таким названием уже есть.")
    with SessionLocal.begin() as s:
        if cid is None:
            cid = s.execute(text("INSERT INTO rule_category (name) VALUES (:n)"), {"n": name}).lastrowid
        else:
            s.execute(text("UPDATE rule_category SET name = :n WHERE id = :i"), {"n": name, "i": cid})
        write_audit(s, actor, "save", "rule_category", new={"id": cid, "name": name})
    return cid


def delete_category(actor, cid):
    perm.require("categories", "delete")
    if rows("SELECT 1 FROM rule WHERE id_category = :i AND deleted_at IS NULL LIMIT 1", i=cid):
        raise ValueError("В этой категории есть правила: сначала перенесите или удалите их.")
    with SessionLocal.begin() as s:
        s.execute(text("DELETE FROM rule WHERE id_category = :i AND deleted_at IS NOT NULL"), {"i": cid})
        s.execute(text("DELETE FROM rule_category WHERE id = :i"), {"i": cid})
        write_audit(s, actor, "delete", "rule_category", old={"id": cid})


def get_word(wid):
    r = rows("SELECT spelling, part_of_speech, translation, COALESCE(transcription, '') FROM word WHERE id = :i", i=wid)
    return r[0] if r else None


def save_word(actor, wid, spelling, pos, translation, transcription):
    perm.require("words", "create" if wid is None else "update")
    spelling, translation = spelling.strip(), translation.strip()
    if not spelling or not translation or len(spelling) > 255 or len(translation) > 255:
        raise ValueError("Слово и перевод обязательны (до 255 символов).")
    if pos not in POS_RU:
        raise ValueError("Неизвестная часть речи.")
    if rows("SELECT 1 FROM word WHERE spelling = :s AND id <> :i", s=spelling, i=wid or 0):
        raise ValueError("Такое слово уже есть в словаре.")
    with SessionLocal.begin() as s:
        p = {"s": spelling, "p": pos, "t": translation, "x": transcription.strip() or None}
        if wid is None:
            wid = s.execute(text("INSERT INTO word (spelling, part_of_speech, translation, transcription) VALUES (:s,:p,:t,:x)"), p).lastrowid
        else:
            s.execute(text("UPDATE word SET spelling = :s, part_of_speech = :p, translation = :t, transcription = :x WHERE id = :i"), {**p, "i": wid})
        write_audit(s, actor, "save", "word", new={"id": wid, "spelling": spelling})
    return wid


def delete_word(actor, wid):
    perm.require("words", "delete")
    with SessionLocal.begin() as s:
        s.execute(text("DELETE FROM word WHERE id = :i"), {"i": wid})
        write_audit(s, actor, "delete", "word", old={"id": wid})
