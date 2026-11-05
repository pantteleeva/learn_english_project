ENTITIES = {
    "users": "Пользователи", "rules": "Правила", "exercises": "Упражнения", "words": "Слова",
    "categories": "Категории правил", "results": "Результаты", "audit": "Журнал аудита",
    "api": "Внешнее API и кеш", "backup": "Резервные копии",
}
ACTIONS = {"create": "Создание", "read": "Просмотр", "update": "Изменение", "delete": "Удаление",
           "import": "Импорт", "export": "Экспорт"}

_current = {"role_id": None, "cache": None}


class PermissionDenied(ValueError):
    pass


def set_role(role_id):
    _current["role_id"] = role_id
    _current["cache"] = None


def reload():
    _current["cache"] = None


def _load():
    from repo import rows
    cols = ", ".join(f"can_{a}" for a in ACTIONS)
    data = {}
    for rid, entity, *flags in rows(f"SELECT id_role, entity, {cols} FROM role_permission"):
        data[(rid, entity)] = dict(zip(ACTIONS, map(bool, flags)))
    return data


def can(entity, action, role_id=None):
    rid = role_id if role_id is not None else _current["role_id"]
    if rid is None:
        return True
    if _current["cache"] is None:
        try:
            _current["cache"] = _load()
        except Exception:
            return rid == 3 or (entity == "results" and action in ("read", "export"))
    return _current["cache"].get((rid, entity), {}).get(action, False)


def require(entity, action):
    if not can(entity, action):
        raise PermissionDenied(f"Недостаточно прав: {ACTIONS[action].lower()} раздела «{ENTITIES[entity]}» вам недоступно.")
