# Отчёт о производительности запросов

Дата: 07.12.2026 21:01. Тестовых записей: 100 000

Заполнение таблицы заняло 1.4 с.

## Запросы на тестовой таблице

### Статистика ученика (счётчик по id_user)

```sql
SELECT COUNT(*), SUM(is_correct) FROM perf_attempt WHERE id_user = 7
```

- **без индексов:** 51.5 мс
  - EXPLAIN: perf_attempt: type=ALL, key=None, rows≈100000, extra=Using where
- **с индексами:** 15.8 мс
  - EXPLAIN: perf_attempt: type=ref, key=idx_user_created, rows≈2000, extra=-

### Последние 50 попыток ученика

```sql
SELECT * FROM perf_attempt WHERE id_user = 7 ORDER BY created_at DESC LIMIT 50
```

- **без индексов:** 90.5 мс
  - EXPLAIN: perf_attempt: type=ALL, key=None, rows≈100000, extra=Using where; Using filesort
- **с индексами:** 2.9 мс
  - EXPLAIN: perf_attempt: type=ref, key=idx_user_created, rows≈2000, extra=Backward index scan

### Попытки за 14 дней по дням (для графика)

```sql
SELECT DATE(created_at), COUNT(*) FROM perf_attempt WHERE created_at >= NOW() - INTERVAL 14 DAY GROUP BY DATE(created_at)
```

- **без индексов:** 63.1 мс
  - EXPLAIN: perf_attempt: type=ALL, key=None, rows≈100000, extra=Using where; Using temporary
- **с индексами:** 21.4 мс
  - EXPLAIN: perf_attempt: type=range, key=idx_created, rows≈28814, extra=Using where; Using index; Using temporary

## Рабочие запросы приложения (индексы из схемы БД)

### Поиск пользователя по email (рабочая таблица user)

```sql
SELECT id FROM `user` WHERE email = 'user@example.com'
```

- 0.8 мс
  - EXPLAIN: user: type=const, key=uq_user_email, rows≈1, extra=Using index

### Проверки по статусу и дате (рабочая таблица verify)

```sql
SELECT id FROM verify WHERE status = 'done' AND `date` >= NOW() - INTERVAL 30 DAY
```

- 1.3 мс
  - EXPLAIN: verify: type=range, key=idx_verify_status_date, rows≈6, extra=Using where; Using index

### Журнал аудита за период (рабочая таблица audit_log)

```sql
SELECT id FROM audit_log WHERE created_at >= NOW() - INTERVAL 30 DAY ORDER BY created_at DESC LIMIT 100
```

- 1.2 мс
  - EXPLAIN: audit_log: type=range, key=idx_audit_created, rows≈50, extra=Using where; Backward index scan; Using index
