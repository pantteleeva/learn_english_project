# Работа с Git

Требование 5.5 для оценок 4-5: больше 10 осмысленных коммитов, ветки `main` и `develop`, теги версий.
Выкладывайте изменения по мере того, как реально разбираетесь с каждой частью.

## Предлагаемые коммиты
1. Схема БД и подключение: `english_updated.sql`, `db.py`, `security.py`, `db_config.example.ini`, `create_db_user.sql`
2. Демонстрационные данные: `seed_data.py`, `seed_demo.py`, `samples/`
3. Окна интерфейса: `resources_rc.py`, все `ui_*.py`
4. Слой данных и права: `repo.py`, `perm.py`, `paths.py`
5. Внешние API и файлы: `api_client.py`, `tts_api.py`, `files_io.py`, `mailer.py`, `twofa.py`, `mail_config.example.ini`
6. Резервные копии и шифрование: `backup.py`, `secrets_store.py`
7. Экраны и навигация: `screens.py`, `main.py`, `hotkeys.py`, `table_tools.py`, `validation.py`
8. Диалоги, мастер импорта, графики, уведомления: `dialogs.py`, `import_wizard.py`, `charts.py`, `toast.py`, `error_dialog.py`, `i18n.py`
9. Журналирование и отчёты: `app_logging.py`, `perf_report.py`
10. Сборка и установщик: `app.spec`, `installer.iss`, `build.bat`
11. Документация: `README.md`, `requirements.txt`, `docs/`

## Ветки и теги
```
git init
git checkout -b main
# ... коммиты 1-11 ...
git checkout -b develop
git tag -a v1.0.0 -m "Первая версия"
git remote add origin <адрес репозитория>
git push -u origin main develop --tags
```
Не добавляйте в Git: `db_config.ini`, `mail_config.ini`, `secret.key`, `logs/`, `backups/` (всё это уже в `.gitignore`).
