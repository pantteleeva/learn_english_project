import json

from PySide6.QtCore import QDate, QSettings, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QProgressDialog, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget, QApplication)

import app_logging
import backup
import error_dialog
import hotkeys
import i18n
import offline
import perm
import repo
import toast
import updater
import version

log = app_logging.get("dialogs")
SETTINGS_ORG, SETTINGS_APP = "EnglishSpelling", "EnglishApp"


def local_settings():
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


def csv_options():
    s = local_settings()
    return s.value("export_encoding", "utf-8-sig"), s.value("export_delimiter", ";")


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
        except Exception as e:  # noqa: BLE001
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


def capture_filters(win):
    data = {}
    for w in win.findChildren(QWidget):
        name = w.objectName()
        if not name or name.startswith("qt_"):
            continue
        if isinstance(w, QDateEdit):
            data[name] = {"t": "date", "v": w.date().toString("yyyy-MM-dd")}
        elif isinstance(w, QComboBox):
            d = w.currentData()
            data[name] = {"t": "combo", "d": d if isinstance(d, (int, str, type(None))) else None, "x": w.currentText()}
        elif isinstance(w, QLineEdit) and w.echoMode() == QLineEdit.EchoMode.Normal:
            data[name] = {"t": "text", "v": w.text()}
    return data


def apply_filters(win, data):
    for name, d in data.items():
        w = win.findChild(QWidget, name)
        if w is None:
            continue
        if d["t"] == "date" and isinstance(w, QDateEdit):
            w.setDate(QDate.fromString(d["v"], "yyyy-MM-dd"))
        elif d["t"] == "combo" and isinstance(w, QComboBox):
            i = w.findData(d.get("d")) if d.get("d") is not None else w.findText(d.get("x", ""))
            if i >= 0:
                w.setCurrentIndex(i)
        elif d["t"] == "text" and isinstance(w, QLineEdit):
            w.setText(d["v"])
    hotkeys._click(win, hotkeys.PREFIXES["refresh"])  # обновить таблицу с применёнными фильтрами


class FiltersDialog(_Dialog):
    def __init__(self, parent, nav):
        super().__init__(parent, "Сохранённые фильтры", 460, 380)
        self.nav, self.win, self.screen = nav, nav.window, nav.current_key
        self.lay.addWidget(QLabel("Фильтры этого экрана. Сначала настройте поля фильтра на экране, затем сохраните."))
        self.lst = QListWidget()
        self.lay.addWidget(self.lst)
        self.buttons(("Сохранить текущие значения...", self.save), ("Применить", self.apply), ("Удалить", self.delete))
        self.items = []
        self.load()

    def load(self):
        self.items = repo.list_filters(self.nav.user["id"], self.screen)
        self.lst.clear()
        for _i, name, _d in self.items:
            self.lst.addItem(name)

    def save(self):
        name, ok = QInputDialog.getText(self, "Сохранить фильтр", "Название фильтра:")
        if ok and name.strip():
            repo.save_filter(self.nav.user["id"], self.screen, name.strip(), capture_filters(self.win))
            self.load()

    def _current(self):
        row = self.lst.currentRow()
        if row < 0:
            raise ValueError("Выберите фильтр в списке.")
        return self.items[row]

    def apply(self):
        apply_filters(self.win, self._current()[2])
        self.accept()

    def delete(self):
        repo.delete_filter(self.nav.user["id"], self._current()[0])
        self.load()



class SettingsDialog(_Dialog):
    def __init__(self, parent, nav):
        super().__init__(parent, "Настройки", 560, 560)
        self.nav = nav
        self.admin = nav.user is not None and nav.user["role"] == "admin"
        s = local_settings()
        form = QFormLayout()
        self.lang = QComboBox()
        for code, name in i18n.LANGUAGES.items():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(self.lang.findData(i18n.get_language()), 0))
        self.enc = QComboBox()
        for label, value in (("UTF-8 (с BOM, для Excel)", "utf-8-sig"), ("UTF-8", "utf-8"), ("Windows-1251", "cp1251")):
            self.enc.addItem(label, value)
        self.enc.setCurrentIndex(max(self.enc.findData(s.value("export_encoding", "utf-8-sig")), 0))
        self.delim = QComboBox()
        for label, value in (("Точка с запятой ;", ";"), ("Запятая ,", ","), ("Табуляция", "\t")):
            self.delim.addItem(label, value)
        self.delim.setCurrentIndex(max(self.delim.findData(s.value("export_delimiter", ";")), 0))
        form.addRow("Язык интерфейса:", self.lang)
        form.addRow("Кодировка CSV при экспорте:", self.enc)
        form.addRow("Разделитель CSV при экспорте:", self.delim)
        self.lay.addLayout(form)
        box = QGroupBox("Какие уведомления показывать")
        bl = QHBoxLayout(box)
        self.kinds = {}
        for kind, label in (("success", "Успех"), ("info", "Сведения"), ("warning", "Предупреждения"), ("error", "Ошибки")):
            cb = QCheckBox(label)
            cb.setChecked(kind in toast.ENABLED)
            self.kinds[kind] = cb
            bl.addWidget(cb)
        self.lay.addWidget(box)
        if self.admin:
            cfg = repo.get_settings()
            adm = QGroupBox("Администратор")
            af = QFormLayout(adm)
            self.encrypt = QCheckBox("Шифровать файлы резервных копий")
            self.encrypt.setChecked(backup.get_settings()["encrypt"])
            self.schedule = QComboBox()
            for label, value in (("Выкл.", "off"), ("Ежедневно", "daily"), ("Еженедельно", "weekly")):
                self.schedule.addItem(label, value)
            self.schedule.setCurrentIndex(max(self.schedule.findData(cfg.get("autoexport_schedule", "off")), 0))
            self.kind = QComboBox()
            for label, value in (("Все данные", "all"), ("Правила", "rules"), ("Упражнения", "exercises"), ("Слова", "words"),
                                 ("Категории правил", "categories"), ("Результаты", "results")):
                self.kind.addItem(label, value)
            self.kind.setCurrentIndex(max(self.kind.findData(cfg.get("autoexport_kind", "all")), 0))
            self.fmt = QComboBox()
            for f in ("xlsx", "csv", "json", "pdf"):
                self.fmt.addItem(f, f)
            self.fmt.setCurrentIndex(max(self.fmt.findData(cfg.get("autoexport_format", "xlsx")), 0))
            self.folder = QLineEdit(cfg.get("autoexport_dir", ""))
            self.folder.setPlaceholderText("Папка для автоэкспорта (по умолчанию exports рядом с программой)")
            self.update_url = QLineEdit(cfg.get("update_url", ""))
            self.update_url.setPlaceholderText("Адрес JSON-файла с версией приложения")
            af.addRow(self.encrypt)
            af.addRow("Автоэкспорт:", self.schedule)
            af.addRow("Что выгружать:", self.kind)
            af.addRow("Формат:", self.fmt)
            af.addRow("Папка:", self.folder)
            af.addRow("Адрес обновлений:", self.update_url)
            self.lay.addWidget(adm)
        self.language_changed = False
        self.buttons(("Сохранить", self.save))

    def save(self):
        s = local_settings()
        s.setValue("export_encoding", self.enc.currentData())
        s.setValue("export_delimiter", self.delim.currentData())
        types = ",".join(k for k, cb in self.kinds.items() if cb.isChecked())
        s.setValue("notify_types", types)
        toast.configure(types or "none")
        new_lang = self.lang.currentData()
        self.language_changed = new_lang != i18n.get_language()
        i18n.set_language(new_lang)
        if self.admin:
            actor = self.nav.user["id"]
            backup.set_setting(actor, "backup_encrypt", "1" if self.encrypt.isChecked() else "0")
            repo.save_settings(actor, {"autoexport_schedule": self.schedule.currentData(), "autoexport_kind": self.kind.currentData(),
                                       "autoexport_format": self.fmt.currentData(), "autoexport_dir": self.folder.text().strip(),
                                       "update_url": self.update_url.text().strip()})
        toast.notify(self.parent(), "Настройки сохранены", "success")
        self.accept()



class OfflineDialog(_Dialog):
    STATUS = {"pending": "Ждёт отправки", "done": "Отправлена", "conflict": "Конфликт", "failed": "Ошибка"}
    KIND = {"attempt": "Ответ на упражнение", "check": "Проверка текста"}

    def __init__(self, parent):
        super().__init__(parent, "Очередь синхронизации", 720, 420)
        self.summary = QLabel("")
        self.lay.addWidget(self.summary)
        self.t = self.table(["№", "Время", "Что", "Статус", "Попыток", "Комментарий"], multi=False)
        self.lay.addWidget(self.t)
        self.buttons(("Синхронизировать сейчас", self.sync), ("Очистить отправленные", self.clear))
        self.load()

    def load(self):
        c = offline.counts()
        self.summary.setText(f"Ждут отправки: {c['pending']}, отправлено: {c['done']}, конфликтов: {c['conflict']}, ошибок: {c['failed']}")
        self.fill(self.t, [(i, t.replace("T", " "), self.KIND.get(k, k), self.STATUS.get(s, s), a, e)
                           for i, t, k, s, a, e in offline.list_items()])

    def sync(self):
        if not repo.ping():
            raise ValueError("Нет связи с базой данных. Запись остаётся в очереди и будет отправлена позже.")
        sent, left = repo.sync_offline()
        toast.notify(self.parent(), f"Отправлено записей: {sent}, осталось: {left}", "success")
        self.load()

    def clear(self):
        offline.clear_done()
        self.load()



class AboutDialog(_Dialog):
    def __init__(self, parent, nav):
        super().__init__(parent, "О программе", 520, 320)
        self.nav = nav
        try:
            import migrate
            from db import engine
            db_version = max((v for v, _n, ok in migrate.status(engine) if ok), default="—")
        except Exception:  # noqa: BLE001
            db_version = "—"
        self.lay.addWidget(QLabel(f"<h3>{version.APP_NAME}</h3>Версия приложения: {version.VERSION}<br>"
                                  f"Версия схемы БД (миграция): {db_version}<br>Журнал приложения: {app_logging.LOG_FILE}"))
        self.lay.addStretch()
        self.buttons(("Проверить обновления", self.check), ("Установить из файла (откат)...", self.rollback))

    def check(self):
        url = repo.get_settings().get("update_url", "")
        try:
            info = updater.check(url)
        except ValueError as e:
            raise
        except Exception as e:
            raise ValueError(f"Не удалось проверить обновления: {e}") from None
        if info is None:
            QMessageBox.information(self, "Обновления", "У вас установлена последняя версия.")
            return
        if QMessageBox.question(self, "Обновления", f"Доступна версия {info['version']}.\n{info.get('notes', '')}\n\nСкачать и установить?") \
                != QMessageBox.StandardButton.Yes:
            return
        dlg = QProgressDialog("Скачивание обновления...", None, 0, 100, self)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.show()

        def progress(done, total):
            dlg.setValue(int(done * 100 / total))
            QApplication.processEvents()
        try:
            path = updater.download(info, progress)
        finally:
            dlg.close()
        updater.install(path)
        QApplication.quit()

    def rollback(self):
        start = str(updater.UPDATES_DIR) if updater.UPDATES_DIR.exists() else ""
        path, _ = QFileDialog.getOpenFileName(self, "Установщик предыдущей версии", start, "Установщик (*.exe)")
        if path and QMessageBox.question(self, "Откат", "Установить выбранную версию поверх текущей?") == QMessageBox.StandardButton.Yes:
            from pathlib import Path
            updater.install(Path(path))
            QApplication.quit()
