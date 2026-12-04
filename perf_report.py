import sys
import time
from datetime import datetime

from sqlalchemy import text

from db import engine

QUERIES = [
    ("Статистика ученика (счётчик по id_user)", "SELECT COUNT(*), SUM(is_correct) FROM perf_attempt WHERE id_user = 7"),
    ("Последние 50 попыток ученика", "SELECT * FROM perf_attempt WHERE id_user = 7 ORDER BY created_at DESC LIMIT 50"),
    ("Попытки за 14 дней по дням (для графика)",
     "SELECT DATE(created_at), COUNT(*) FROM perf_attempt WHERE created_at >= NOW() - INTERVAL 14 DAY "
     "GROUP BY DATE(created_at)"),
]
REAL_QUERIES = [
    ("Поиск пользователя по email (рабочая таблица user)", "SELECT id FROM `user` WHERE email = 'user@example.com'"),
    ("Проверки по статусу и дате (рабочая таблица verify)",
     "SELECT id FROM verify WHERE status = 'done' AND `date` >= NOW() - INTERVAL 30 DAY"),
    ("Журнал аудита за период (рабочая таблица audit_log)",
     "SELECT id FROM audit_log WHERE created_at >= NOW() - INTERVAL 30 DAY ORDER BY created_at DESC LIMIT 100"),
]


def explain(conn, sql):
    rows = conn.execute(text("EXPLAIN " + sql)).mappings().all()
    return [f"{r['table']}: type={r['type']}, key={r['key']}, rows≈{r['rows']}, extra={r['Extra'] or '-'}" for r in rows]


def timed(conn, sql, repeats=5):
    conn.execute(text(sql)).fetchall()
    t = time.perf_counter()
    for _ in range(repeats):
        conn.execute(text(sql)).fetchall()
    return (time.perf_counter() - t) / repeats * 1000


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args else 100_000
    keep = "--keep" in sys.argv
    out = [f"# Отчёт о производительности запросов", "", f"Дата: {datetime.now():%d.%m.%Y %H:%M}. Тестовых записей: {n:,}".replace(",", " "), ""]
    with engine.connect() as c:
        c.execute(text("DROP TABLE IF EXISTS perf_attempt"))
        c.execute(text(
            "CREATE TABLE perf_attempt (id INT AUTO_INCREMENT PRIMARY KEY, id_user INT NOT NULL, id_exercise INT NOT NULL, "
            "created_at DATETIME NOT NULL, is_correct TINYINT(1) NOT NULL, user_answer VARCHAR(255) NOT NULL) ENGINE=InnoDB"))
        c.execute(text(f"SET SESSION cte_max_recursion_depth = {n + 10}"))
        t = time.perf_counter()
        c.execute(text(
            "INSERT INTO perf_attempt (id_user, id_exercise, created_at, is_correct, user_answer) "
            f"WITH RECURSIVE seq AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM seq WHERE n < {n}) "
            "SELECT 1 + n % 50, 1 + n % 600, NOW() - INTERVAL (n % 90) DAY - INTERVAL (n % 86400) SECOND, n % 3 <> 0, 'answer' FROM seq"))
        c.commit()
        out += [f"Заполнение таблицы заняло {time.perf_counter() - t:.1f} с.", ""]

        results = {}
        for stage in ("без индексов", "с индексами"):
            if stage == "с индексами":
                c.execute(text("ALTER TABLE perf_attempt ADD INDEX idx_user_created (id_user, created_at), "
                               "ADD INDEX idx_created (created_at)"))
                c.execute(text("ANALYZE TABLE perf_attempt"))
                c.commit()
            for title, sql in QUERIES:
                results.setdefault(title, {})[stage] = (timed(c, sql), explain(c, sql))
        out += ["## Запросы на тестовой таблице", ""]
        for title, sql in QUERIES:
            out += [f"### {title}", "", "```sql", sql, "```", ""]
            for stage in ("без индексов", "с индексами"):
                ms, plan = results[title][stage]
                out += [f"- **{stage}:** {ms:.1f} мс", *(f"  - EXPLAIN: {p}" for p in plan)]
            out.append("")
        out += ["## Рабочие запросы приложения (индексы из схемы БД)", ""]
        for title, sql in REAL_QUERIES:
            try:
                out += [f"### {title}", "", "```sql", sql, "```", "", f"- {timed(c, sql):.1f} мс", *(f"  - EXPLAIN: {p}" for p in explain(c, sql)), ""]
            except Exception as e:
                out += [f"### {title}", "", f"Не удалось выполнить: {e}", ""]
        if not keep:
            c.execute(text("DROP TABLE IF EXISTS perf_attempt"))
            c.commit()
    open("perf_report.md", "w", encoding="utf-8").write("\n".join(out))
    print("\n".join(out))
    print("\nОтчёт сохранён в perf_report.md")


if __name__ == "__main__":
    main()
