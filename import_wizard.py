from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout,
                               QWizard, QWizardPage)

import files_io
import i18n
import repo

PAGE_FILE, PAGE_MAP, PAGE_PREVIEW, PAGE_RESULT = range(4)
KIND_NAMES = {"rules": "Правила", "exercises": "Упражнения", "words": "Слова", "categories": "Категории правил",
              "rule_words": "Связи правил и слов", "users": "Пользователи"}
NOT_USED = "— не использовать —"
ALL_TABLES = "Все таблицы сразу (автоматически)"


def _clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear(item.layout())


class FilePage(QWizardPage):
    def __init__(self, wiz):
        super().__init__()
        self.wiz = wiz
        self.sections = []
        self.setTitle("Шаг 1. Файл")
        self.setSubTitle("Выберите файл с данными. Кодировку и разделитель CSV обычно определять не нужно.")
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setPlaceholderText("Файл .csv, .json, .xlsx или .zip")
        browse = QPushButton("Выбрать...")
        row.addWidget(self.path)
        row.addWidget(browse)
        lay.addLayout(row)
        form = QFormLayout()
        self.enc = QComboBox()
        self.enc.addItems(["Определить автоматически", "UTF-8", "Windows-1251"])
        self.delim = QComboBox()
        self.delim.addItems(["Определить автоматически", "Точка с запятой ;", "Запятая ,", "Табуляция"])
        self.section = QComboBox()
        self.kind = QComboBox()
        self.kind.addItem("Определить автоматически", None)
        for k, v in KIND_NAMES.items():
            if k != "users" or wiz.allow_users:
                self.kind.addItem(v, k)
        form.addRow("Кодировка (для CSV):", self.enc)
        form.addRow("Разделитель (для CSV):", self.delim)
        form.addRow("Таблица в файле:", self.section)
        form.addRow("Что импортируем:", self.kind)
        lay.addLayout(form)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        browse.clicked.connect(self.browse)
        self.path.editingFinished.connect(self.load)
        self.enc.currentIndexChanged.connect(self.load)
        self.delim.currentIndexChanged.connect(self.load)
        self.section.currentIndexChanged.connect(self.completeChanged)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите файл для импорта", "",
                                              "Таблицы (*.csv *.json *.xlsx *.zip);;Все файлы (*)")
        if path:
            self.path.setText(path)
            self.load()

    def load(self):
        self.sections = []
        self.section.blockSignals(True)
        self.section.clear()
        path = self.path.text().strip()
        if not path:
            self.status.setText("")
        else:
            enc = list(files_io.ENCODINGS.values())[self.enc.currentIndex()]
            delim = list(files_io.DELIMITERS.values())[self.delim.currentIndex()]
            try:
                self.sections = files_io.read_sections(path, enc, delim)
            except (ValueError, OSError) as e:
                self.status.setText(f"Не удалось прочитать файл: {e}")
            else:
                if len(self.sections) > 1:
                    self.section.addItem(ALL_TABLES, "all")
                for i, (name, _h, records) in enumerate(self.sections):
                    self.section.addItem(f"{name} ({len(records)} строк)", i)
                self.status.setText(f"Таблиц в файле: {len(self.sections)}.")
        self.section.blockSignals(False)
        self.completeChanged.emit()

    def isComplete(self):
        return bool(self.sections)

    def validatePage(self):
        st = self.wiz.state
        st["path"], st["all"], st["creds"] = self.path.text().strip(), self.section.currentData() == "all", []
        if st["all"]:
            plan, notes = repo.plan_import(self.sections, self.wiz.allow_users)
            if not plan:
                QMessageBox.warning(self, "Импорт", "Не удалось определить содержимое таблиц.\n" + repo.IMPORT_HINT)
                return False
            st["plan"], st["notes"] = plan, notes
            return True
        _name, headers, records = self.sections[self.section.currentData()]
        kind = self.kind.currentData() or repo.detect_import_kind(headers)
        if kind is None:
            QMessageBox.warning(self, "Импорт", "Не удалось определить, что в таблице. Выберите вид данных вручную.\n" + repo.IMPORT_HINT)
            return False
        if kind == "users" and not self.wiz.allow_users:
            QMessageBox.warning(self, "Импорт", "Импорт пользователей доступен только администратору.")
            return False
        st.update(kind=kind, headers=headers, records=records, mapping=repo.auto_mapping(kind, headers), notes=[])
        return True

    def nextId(self):
        return PAGE_PREVIEW if self.wiz.state.get("all") else PAGE_MAP


class MapPage(QWizardPage):
    def __init__(self, wiz):
        super().__init__()
        self.wiz = wiz
        self.combos = {}
        self.setTitle("Шаг 2. Сопоставление столбцов")
        self.setSubTitle("Для каждого поля выберите столбец файла. Обязательные поля отмечены звёздочкой.")
        self.lay = QVBoxLayout(self)

    def initializePage(self):
        _clear(self.lay)
        st = self.wiz.state
        kind, headers = st["kind"], st["headers"]
        top = QHBoxLayout()
        self.tpl = QComboBox()
        self.tpl.addItem("Сохранённые сопоставления...", None)
        for _tid, name, mapping in repo.list_templates(self.wiz.nav.user["id"], kind):
            self.tpl.addItem(name, mapping)
        top.addWidget(QLabel("Шаблон:"))
        top.addWidget(self.tpl, 1)
        self.lay.addLayout(top)
        form = QFormLayout()
        self.combos = {}
        for field, label, req in repo.IMPORT_FIELDS[kind]:
            cb = QComboBox()
            cb.addItem(NOT_USED, None)
            for h in headers:
                cb.addItem(h, h)
            current = st["mapping"].get(field)
            if current:
                cb.setCurrentIndex(max(cb.findData(current), 0))
            cb.currentIndexChanged.connect(self.completeChanged)
            form.addRow(f"{label}{' *' if req else ''}:", cb)
            self.combos[field] = cb
        self.lay.addLayout(form)
        save_row = QHBoxLayout()
        self.tpl_name = QLineEdit()
        self.tpl_name.setPlaceholderText("Название шаблона")
        save = QPushButton("Сохранить сопоставление")
        save_row.addWidget(self.tpl_name, 1)
        save_row.addWidget(save)
        self.lay.addLayout(save_row)
        self.warn = QLabel("")
        self.warn.setStyleSheet("color: #B71C1C;")
        self.lay.addWidget(self.warn)
        self.tpl.currentIndexChanged.connect(self.apply_template)
        save.clicked.connect(self.save_template)
        i18n.apply(self)

    def current_mapping(self):
        return {f: cb.currentData() for f, cb in self.combos.items()}

    def apply_template(self):
        mapping = self.tpl.currentData()
        if mapping:
            for field, cb in self.combos.items():
                cb.setCurrentIndex(max(cb.findData(mapping.get(field)) if mapping.get(field) else 0, 0))

    def save_template(self):
        name = self.tpl_name.text().strip()
        if not name:
            QMessageBox.information(self, "Шаблон", "Введите название шаблона.")
            return
        repo.save_template(self.wiz.nav.user["id"], self.wiz.state["kind"], name, self.current_mapping())
        QMessageBox.information(self, "Шаблон", "Сопоставление сохранено.")

    def isComplete(self):
        missing = repo.missing_required(self.wiz.state["kind"], self.current_mapping()) if self.combos else ["?"]
        if hasattr(self, "warn"):
            self.warn.setText("Не выбраны обязательные поля: " + ", ".join(missing) if missing else "")
        return not missing

    def validatePage(self):
        self.wiz.state["mapping"] = self.current_mapping()
        return True


class PreviewPage(QWizardPage):
    def __init__(self, wiz):
        super().__init__()
        self.wiz = wiz
        self.setTitle("Шаг 3. Предпросмотр")
        self.setCommitPage(True)
        lay = QVBoxLayout(self)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.info)
        lay.addWidget(self.table)

    def initializePage(self):
        st, t = self.wiz.state, self.table
        if st["all"]:
            self.setSubTitle("Будут импортированы все найденные таблицы в порядке зависимостей.")
            t.setColumnCount(2)
            t.setHorizontalHeaderLabels(["Данные", "Строк"])
            t.setRowCount(len(st["plan"]))
            for i, (kind, recs) in enumerate(st["plan"]):
                t.setItem(i, 0, QTableWidgetItem(repo.IMPORT_KIND_RU[kind].capitalize()))
                t.setItem(i, 1, QTableWidgetItem(str(len(recs))))
            self.info.setText("Пропущено: " + "; ".join(st["notes"]) if st["notes"] else "")
        else:
            kind, records, mapping = st["kind"], st["records"], st["mapping"]
            fields = [(f, lbl) for f, lbl, _r in repo.IMPORT_FIELDS[kind] if mapping.get(f)]
            preview = repo.preview_rows(kind, records, mapping)
            bad = sum(1 for rec in repo.apply_mapping(records, mapping)
                      if any(not rec.get(f, "").strip() for f, _l, req in repo.IMPORT_FIELDS[kind] if req))
            self.setSubTitle(f"{KIND_NAMES[kind]}: всего строк {len(records)}, без обязательных значений {bad} "
                             "(такие строки будут пропущены и попадут в отчёт). Показаны первые строки.")
            t.setColumnCount(len(fields) + 1)
            t.setHorizontalHeaderLabels([lbl for _f, lbl in fields] + ["Проверка"])
            t.setRowCount(len(preview))
            for i, (rec, note) in enumerate(preview):
                for j, (f, _l) in enumerate(fields):
                    t.setItem(i, j, QTableWidgetItem(rec.get(f, "")))
                t.setItem(i, len(fields), QTableWidgetItem(note))
            self.info.setText("")
            st["plan"] = [(kind, repo.apply_mapping(records, mapping))]
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        i18n.apply(self)


class ResultPage(QWizardPage):
    def __init__(self, wiz):
        super().__init__()
        self.wiz = wiz
        self.setTitle("Шаг 4. Результат")
        self.setFinalPage(True)
        lay = QVBoxLayout(self)
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.save_errors = QPushButton("Сохранить отчёт об ошибках...")
        self.save_errors.clicked.connect(self.save_report)
        lay.addWidget(self.text)
        lay.addWidget(self.save_errors)

    def initializePage(self):
        st = self.wiz.state
        try:
            lines, creds = repo.run_import(self.wiz.nav.user["id"], st["plan"])
        except Exception as e:
            self.text.setPlainText(f"Импорт не выполнен: {e}")
            self.save_errors.setEnabled(False)
            return
        msg = "\n".join(lines + st.get("notes", []))
        if creds:
            out = Path(st["path"]).with_name(f"временные_пароли_{datetime.now():%Y%m%d_%H%M%S}.csv")
            try:
                files_io.write_table(out, "csv", ["Логин", "Временный пароль"], creds)
                msg += f"\n\nВременные пароли новых пользователей сохранены в файле:\n{out}"
            except OSError:
                msg += "\n\nВременные пароли (запишите их):\n" + "\n".join(f"{a}: {b}" for a, b in creds)
        self.text.setPlainText(msg)
        self.save_errors.setEnabled(bool(repo.LAST_IMPORT_ERRORS))
        self.setSubTitle("Импорт завершён")
        i18n.apply(self)

    def save_report(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", "ошибки_импорта", "CSV (*.csv)")
        if path:
            files_io.write_table(path, "csv", ["Данные", "Ошибка"], repo.LAST_IMPORT_ERRORS)


class ImportWizard(QWizard):
    def __init__(self, parent, nav, path=None):
        super().__init__(parent)
        self.nav = nav
        self.allow_users = nav.user["role"] == "admin"
        self.state = {"path": "", "all": False}
        self.setWindowTitle("Мастер импорта")
        self.resize(780, 580)
        self.file_page = FilePage(self)
        self.setPage(PAGE_FILE, self.file_page)
        self.setPage(PAGE_MAP, MapPage(self))
        self.setPage(PAGE_PREVIEW, PreviewPage(self))
        self.setPage(PAGE_RESULT, ResultPage(self))
        self.setButtonText(QWizard.WizardButton.NextButton, "Далее >")
        self.setButtonText(QWizard.WizardButton.BackButton, "< Назад")
        self.setButtonText(QWizard.WizardButton.CommitButton, "Импортировать")
        self.setButtonText(QWizard.WizardButton.FinishButton, "Закрыть")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Отмена")
        if path:
            self.file_page.path.setText(path)
            self.file_page.load()
        i18n.apply(self)


def run(nav, parent, path=None):
    wiz = ImportWizard(parent, nav, path)
    wiz.exec()
    return wiz.currentId() == PAGE_RESULT
