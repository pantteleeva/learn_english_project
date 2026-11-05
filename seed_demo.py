import json
import random
import sys
from datetime import datetime, timedelta

from sqlalchemy import text

import seed_data as D
from db import SessionLocal
from security import hash_password, is_hashed

SETTINGS = {
    "api_url": "https://api.dictionaryapi.dev/api/v2/entries/en/", "api_key": "demo-key-12345",
    "check_api_url": "https://api.languagetool.org/v2/check", "check_language": "en-US",
    "api_timeout": "10", "api_retries": "3", "cache_ttl_days": "7",
    "backup_keep": "5",
}


def when(rnd, now, days_ago):
    t = (now - timedelta(days=days_ago)).replace(hour=rnd.randint(8, 21), minute=rnd.randint(0, 59), second=rnd.randint(0, 59))
    return t - timedelta(days=1) if t > now else t


def seed_users(s, rnd, now):
    upgraded = 0
    for uid, ph in s.execute(text("SELECT id, password_hash FROM `user`")).all():
        if ph and not is_hashed(ph):
            s.execute(text("UPDATE `user` SET password_hash = :h WHERE id = :i"), {"h": hash_password(ph), "i": uid})
            upgraded += 1
    added = 0
    for name, login, email, role, pwd, status, deleted in D.USERS:
        if s.execute(text("SELECT 1 FROM `user` WHERE login = :l OR email = :e"), {"l": login, "e": email}).first():
            continue
        s.execute(text("INSERT INTO `user` (full_name, login, password_hash, email, id_role, status, registration_date, deleted_at) "
                       "VALUES (:n, :l, :h, :e, :r, :st, :rd, :del)"),
                  {"n": name, "l": login, "h": hash_password(pwd), "e": email, "r": role, "st": status,
                   "rd": now - timedelta(days=rnd.randint(60, 120)), "del": now - timedelta(days=10) if deleted else None})
        added += 1
    print(f"Пользователей: добавлено {added}, паролей переведено в Argon2: {upgraded}")


def seed_reference(s):
    words = D.build_words()
    for word, pos, tr, ipa, *_ in words:
        s.execute(text("INSERT IGNORE INTO word (spelling, part_of_speech, translation, transcription) VALUES (:a,:b,:c,:d)"),
                  {"a": word, "b": pos, "c": tr, "d": ipa})
    word_id = {sp.lower(): i for i, sp in ((r[0], r[1]) for r in s.execute(text("SELECT id, spelling FROM word")).all())}

    rule_id = {}
    for key, cat, name, desc, _ in D.RULES:
        examples = ", ".join([w[0] for w in words if w[7] == key][:4])
        r = s.execute(text("SELECT id FROM rule WHERE name = :n"), {"n": name}).first()
        rule_id[key] = r[0] if r else s.execute(
            text("INSERT INTO rule (id_category, name, description, examples) VALUES (:c,:n,:d,:e)"),
            {"c": cat, "n": name, "d": desc, "e": examples}).lastrowid
    for word, pos, tr, ipa, wrong, mask, hidden, key in words:
        s.execute(text("INSERT IGNORE INTO rule_word (id_rule, id_word, relation_type) VALUES (:r,:w,'example')"),
                  {"r": rule_id[key], "w": word_id[word.lower()]})
        if key == "ei_exc":
            s.execute(text("INSERT IGNORE INTO rule_word (id_rule, id_word, relation_type) VALUES (:r,:w,'exception')"),
                      {"r": rule_id["ie"], "w": word_id[word.lower()]})

    existing = {(t, c) for t, c in s.execute(text("SELECT type, content FROM exercise")).all()}
    new = [{"t": t, "c": c, "a": a, "r": rule_id[k], "x": x, "d": d}
           for t, c, a, k, x, d in D.build_exercises() if (t, c) not in existing]
    if new:
        s.execute(text("INSERT INTO exercise (type, content, correct_answer, id_rule, explanation, difficulty) "
                       "VALUES (:t,:c,:a,:r,:x,:d)"), new)
    print(f"Слов: {len(words)}, правил: {len(D.RULES)}, упражнений добавлено: {len(new)}")
    return word_id, rule_id


def seed_trash(s, now):
    name, cat, desc = D.TRASH_RULE
    if not s.execute(text("SELECT 1 FROM rule WHERE name = :n"), {"n": name}).first():
        s.execute(text("INSERT INTO rule (id_category, name, description, deleted_at) VALUES (:c,:n,:d,:t)"),
                  {"c": cat, "n": name, "d": desc, "t": now - timedelta(days=3)})
    for t, c, a, x in D.TRASH_EXERCISES:
        if not s.execute(text("SELECT 1 FROM exercise WHERE type = :t AND content = :c"), {"t": t, "c": c}).first():
            s.execute(text("INSERT INTO exercise (type, content, correct_answer, explanation, deleted_at) VALUES (:t,:c,:a,:x,:d)"),
                      {"t": t, "c": c, "a": a, "x": x, "d": now - timedelta(days=2)})


def seed_settings_and_cache(s, now):
    for k, v in SETTINGS.items():
        s.execute(text("INSERT IGNORE INTO app_setting (`key`, `value`) VALUES (:k, :v)"), {"k": k, "v": v})
    for i, (word, (pos, definition)) in enumerate(D.API_CACHE_SAMPLES.items()):
        body = [{"word": word, "meanings": [{"partOfSpeech": pos, "definitions": [{"definition": definition}]}]}]
        stale = word == "knife"
        s.execute(text("INSERT IGNORE INTO api_cache (type, request_key, response, fetched_at, ttl_days, status) "
                       "VALUES ('dictionary', :k, :r, :f, 7, :st)"),
                  {"k": word, "r": json.dumps(body, ensure_ascii=False),
                   "f": now - timedelta(days=20 if stale else i), "st": "stale" if stale else "actual"})


def wrong_answer(rnd, etype, content, correct):
    if etype == "choose":
        opts = [x.strip() for x in content.split("  ")[-1].split("/")]
        other = [o for o in opts if o != correct]
        return other[0] if other else correct + "x"
    if etype == "fix_error":
        return correct[:-1] if len(correct) > 3 else correct + "e"
    letters = [c for c in "aeioust" if c != correct]
    return rnd.choice(letters) if len(correct) == 1 else correct[0] + correct[0]


def seed_history(s, rnd, now, word_id, rule_id):
    if s.execute(text("SELECT COUNT(*) FROM exercise_attempt")).scalar():
        print("История: в БД уже есть попытки, пропускаю (чтобы не дублировать).")
        return
    students = s.execute(text("SELECT id FROM `user` WHERE id_role = 1 AND status = 'active' AND deleted_at IS NULL")).scalars().all()
    people = s.execute(text("SELECT id, id_role FROM `user` WHERE deleted_at IS NULL")).all()
    exercises = s.execute(text(
        "SELECT e.id, e.type, e.content, e.correct_answer, r.id_category FROM exercise e "
        "LEFT JOIN rule r ON r.id = e.id_rule WHERE e.deleted_at IS NULL AND e.is_active = 1")).all()
    by_cat = {}
    for ex in exercises:
        by_cat.setdefault(ex[4], []).append(ex)

    sessions = attempts = 0
    for uid in students:
        skill = rnd.uniform(0.45, 0.9)
        for _ in range(rnd.randint(4, 9)):
            days = rnd.randint(0, 60)
            start = when(rnd, now, days)
            cat = rnd.choice([None, 1, 2, 3, 4, 5])
            pool = by_cat.get(cat) if cat else exercises
            if not pool:
                pool, cat = exercises, None
            k = rnd.randint(5, 10)
            chosen = rnd.sample(pool, min(k, len(pool)))
            aborted = rnd.random() < 0.12
            done = rnd.randint(1, max(len(chosen) - 1, 1)) if aborted else len(chosen)
            p = max(0.3, min(0.95, skill + (60 - days) * 0.002))
            t, rows = start, []
            sid = s.execute(text("INSERT INTO exercise_session (id_user, id_category, total_count, started_at, status) "
                                 "VALUES (:u,:c,:n,:s,'in_progress')"),
                            {"u": uid, "c": cat, "n": len(chosen), "s": start}).lastrowid
            for eid, etype, content, correct, _c in chosen[:done]:
                t += timedelta(seconds=rnd.randint(15, 70))
                ok = rnd.random() < p
                rows.append({"c": t, "a": correct if ok else wrong_answer(rnd, etype, content, correct),
                             "ok": int(ok), "s": sid, "u": uid, "e": eid})
            s.execute(text("INSERT INTO exercise_attempt (created_at, user_answer, is_correct, id_session, id_user, id_exercise) "
                           "VALUES (:c,:a,:ok,:s,:u,:e)"), rows)
            s.execute(text("UPDATE exercise_session SET finished_at = :f, status = :st WHERE id = :i"),
                      {"f": t + timedelta(seconds=5), "st": "aborted" if aborted else "completed", "i": sid})
            sessions += 1
            attempts += len(rows)

    rule_of_word = {r[0]: r[1] for r in s.execute(text("SELECT id_word, id_rule FROM rule_word WHERE relation_type = 'example'")).all()}
    verifies = errors = 0
    for n, uid in enumerate(students):
        for _ in range(rnd.randint(3, 7)):
            content, pairs = rnd.choice(D.SAMPLE_TEXTS)
            when_ = when(rnd, now, rnd.randint(0, 60))
            tid = s.execute(text("INSERT INTO `text` (content, creation_date, id_user) VALUES (:c,:d,:u)"),
                            {"c": content, "d": when_, "u": uid}).lastrowid
            vid = s.execute(text("INSERT INTO verify (`date`, status, id_text, errors_count) VALUES (:d,'done',:t,:n)"),
                            {"d": when_, "t": tid, "n": len(pairs)}).lastrowid
            for wrong, right in pairs:
                wid = word_id.get(right.lower())
                s.execute(text("INSERT INTO error (id_verify, type, message, correct_format, incorrect_format, id_rule, id_word) "
                               "VALUES (:v,'spelling',:m,:r,:w,:ri,:wi)"),
                          {"v": vid, "m": f"Возможная опечатка: «{wrong}» → «{right}»", "r": right, "w": wrong,
                           "ri": rule_of_word.get(wid), "wi": wid})
                errors += 1
            verifies += 1
        if n < 2:
            tid = s.execute(text("INSERT INTO `text` (content, creation_date, id_user) VALUES (:c,:d,:u)"),
                            {"c": D.SAMPLE_TEXTS[0][0], "d": when(rnd, now, 3), "u": uid}).lastrowid
            s.execute(text("INSERT INTO verify (`date`, status, id_text, errors_count) VALUES (:d,'error',:t,0)"),
                      {"d": when(rnd, now, 3), "t": tid})

    audit = []
    for uid, role in people:
        for _ in range(rnd.randint(3, 8)):
            audit.append({"u": uid, "a": "login", "o": "user", "n": None, "c": when(rnd, now, rnd.randint(0, 60))})
        if role in (2, 3):
            for fmt in ("csv", "xlsx", "pdf"):
                if rnd.random() < 0.7:
                    audit.append({"u": uid, "a": "export", "o": rnd.choice(["rules", "exercises", "results"]),
                                  "n": json.dumps({"format": fmt, "rows": rnd.randint(10, 200)}), "c": when(rnd, now, rnd.randint(0, 25))})
            audit.append({"u": uid, "a": "import", "o": "exercise", "n": json.dumps({"added": rnd.randint(5, 40), "duplicates": 0, "errors": 0}),
                          "c": when(rnd, now, rnd.randint(5, 40))})
    s.execute(text("INSERT INTO audit_log (id_user, action, `object`, new_value, created_at) VALUES (:u,:a,:o,:n,:c)"), audit)
    print(f"История: сеансов {sessions}, попыток {attempts}, проверок {verifies}, найденных ошибок {errors}, записей аудита {len(audit)}")


def main():
    rnd = random.Random(2026)
    now = datetime.now().replace(microsecond=0)
    with SessionLocal.begin() as s:
        seed_users(s, rnd, now)
        word_id, rule_id = seed_reference(s)
        seed_trash(s, now)
        seed_settings_and_cache(s, now)
        if "--no-history" not in sys.argv:
            seed_history(s, rnd, now, word_id, rule_id)
    print("Готово.")


if __name__ == "__main__":
    main()
