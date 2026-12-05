from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import app_logging
import error_dialog
import i18n
import perm
import repo
import toast

log = app_logging.get("dialogs")


class _Dialog(QDialog):
    def __init__(self, parent, title, width=720, height=460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(width, height)
        self.lay = QVBoxLayout(self)

    def table(self, headers, multi=True):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if multi else QAbstractItemView.SelectionMode.SingleSelection)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        t.horizontalHeader().setStretchLastSection(True)
        t.verticalHeader().setVisible(False)
        return t

    def fill(self, table, rows):
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                table.setItem(r, c, QTableWidgetItem("" if v is None else str(v)))
        table.resizeColumnsToContents()

    def buttons(self, *specs):
        row = QHBoxLayout()
        row.addStretch()
        made = []
        for text, handler in specs:
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, h=handler: self.safe(h))
            row.addWidget(b)
            made.append(b)
        close = QPushButton("Закрыть")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        self.lay.addLayout(row)
        return made

    def safe(self, fn):
        try:
            fn()
        except ValueError as e:
            QMessageBox.warning(self, "Внимание", str(e))
        except Exception as e:
            log.exception("Ошибка в окне %s", self.windowTitle())
            error_dialog.show_error(self, e)

    def selected_ids(self, table, col=0):
        return sorted({int(table.item(i.row(), col).text()) for i in table.selectionModel().selectedRows()})

    def run(self):
        i18n.apply(self)
        self.exec()


class CacheDialog(_Dialog):
    def __init__(self, parent, actor):
        super().__init__(parent, "Кеш API", 820, 460)
        self.actor = actor
        self.t = self.table(["ID", "Тип", "Ключ", "Получено", "TTL (дн.)", "Статус", "Размер (байт)"])
        self.lay.addWidget(self.t)
        self.buttons(("Пометить устаревшими", self.invalidate), ("Удалить выбранные", self.delete),
                     ("Удалить устаревшие", self.cleanup), ("Обновить", self.load))
        self.load()

    def load(self):
        self.fill(self.t, repo.cache_entries())

    def _ids(self):
        ids = self.selected_ids(self.t)
        if not ids:
            raise ValueError("Выберите записи в таблице.")
        return ids

    def invalidate(self):
        repo.cache_invalidate(self.actor, self._ids())
        self.load()

    def delete(self):
        if QMessageBox.question(self, "Подтверждение", "Удалить выбранные записи кеша?") == QMessageBox.StandardButton.Yes:
            repo.cache_delete(self.actor, self._ids())
            self.load()

    def cleanup(self):
        n = repo.cache_cleanup(self.actor)
        toast.notify(self.parent(), f"Удалено устаревших записей: {n}", "success")
        self.load()


class SessionsDialog(_Dialog):
    def __init__(self, parent, actor, own_session=None):
        super().__init__(parent, "Сеансы пользователей", 860, 440)
        self.actor, self.own = actor, own_session
        self.show_all = QCheckBox("Показать завершённые и неактивные")
        self.show_all.toggled.connect(lambda _=None: self.load())
        self.lay.addWidget(self.show_all)
        self.t = self.table(["ID", "Логин", "ФИО", "Устройство", "IP", "Начало", "Активность", "Отозвана"])
        self.lay.addWidget(self.t)
        self.buttons(("Завершить выбранные сеансы", self.revoke), ("Обновить", self.load))
        self.load()

    def load(self):
        rows = repo.list_sessions(only_active=not self.show_all.isChecked())
        self.fill(self.t, [(r[0], r[1], r[2], r[3], r[4], i18n.fmt_dt(r[5]), i18n.fmt_dt(r[6]), "да" if r[7] else "нет") for r in rows])

    def revoke(self):
        ids = [i for i in self.selected_ids(self.t) if i != self.own]
        if not ids:
            raise ValueError("Выберите сеансы других пользователей. Собственный сеанс завершается кнопкой «Выйти».")
        repo.revoke_sessions(self.actor, ids)
        toast.notify(self.parent(), f"Сеансов завершено: {len(ids)}", "success")
        self.load()


class PermissionsDialog(_Dialog):
    def __init__(self, parent, actor):
        super().__init__(parent, "Права ролей", 760, 460)
        self.actor = actor
        top = QHBoxLayout()
        top.addWidget(QLabel("Роль:"))
        self.role = QComboBox()
        for rid, name in repo.roles():
            self.role.addItem(name, rid)
        top.addWidget(self.role, 1)
        self.lay.addLayout(top)
        self.t = QTableWidget(len(perm.ENTITIES), len(perm.ACTIONS))
        self.t.setHorizontalHeaderLabels(list(perm.ACTIONS.values()))
        self.t.setVerticalHeaderLabels(list(perm.ENTITIES.values()))
        self.boxes = {}
        for r, e in enumerate(perm.ENTITIES):
            for c, a in enumerate(perm.ACTIONS):
                cb = QCheckBox()
                holder = QWidget()
                lay = QHBoxLayout(holder)
                lay.addWidget(cb)
                lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lay.setContentsMargins(0, 0, 0, 0)
                self.t.setCellWidget(r, c, holder)
                self.boxes[(e, a)] = cb
        self.t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.lay.addWidget(self.t)
        self.buttons(("Сохранить", self.save))
        self.role.currentIndexChanged.connect(lambda _=None: self.load())
        self.load()

    def load(self):
        data = repo.get_permissions(self.role.currentData())
        for (e, a), cb in self.boxes.items():
            cb.setChecked(data[e][a])

    def save(self):
        data = {e: {a: self.boxes[(e, a)].isChecked() for a in perm.ACTIONS} for e in perm.ENTITIES}
        repo.save_permissions(self.actor, self.role.currentData(), data)
        toast.notify(self.parent(), "Права роли сохранены", "success")


