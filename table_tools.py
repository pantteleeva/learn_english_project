from datetime import datetime

from PySide6.QtCore import QEvent, QObject, QSortFilterProxyModel, Qt
from PySide6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QMenu, QTableView

import app_logging
import i18n

log = app_logging.get("tables")


_DATE_FORMATS = ("%d.%m.%Y %H:%M", "%m/%d/%Y %I:%M %p", "%Y-%m-%d %H:%M", "%d.%m.%Y", "%m/%d/%Y")


def _parse_dt(text):
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue
    return None


def _key(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (0, float(value), "")
    text = str(value or "")
    stamp = _parse_dt(text) if text[:1].isdigit() else None
    if stamp is not None:
        return (0, stamp, "")
    return (1, 0.0, text.lower())


class MultiSortProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.keys = []

    def lessThan(self, left, right):
        if not self.keys:
            return super().lessThan(left, right)
        model = self.sourceModel()
        for col, asc in self.keys:
            a = _key(model.index(left.row(), col).data(Qt.ItemDataRole.DisplayRole))
            b = _key(model.index(right.row(), col).data(Qt.ItemDataRole.DisplayRole))
            if a != b:
                return (a < b) if asc else (a > b)
        return False

    def resort(self):
        self.invalidate()
        self.sort(-1)
        self.sort(0, Qt.SortOrder.AscendingOrder)


def _update_header_labels(view):
    proxy = view.model()
    src = proxy.sourceModel()
    for col, base in enumerate(view._base_headers):
        mark = ""
        for n, (c, asc) in enumerate(proxy.keys, 1):
            if c == col:
                mark = (" ▲" if asc else " ▼") + (str(n) if len(proxy.keys) > 1 else "")
        src.setHeaderData(col, Qt.Orientation.Horizontal, base + mark)


def _on_header_click(view, section):
    proxy = view.model()
    if not isinstance(proxy, MultiSortProxy):
        return
    ctrl = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier)
    keys = proxy.keys
    pos = next((i for i, (c, _a) in enumerate(keys) if c == section), None)
    if pos is not None:
        keys[pos] = (section, not keys[pos][1])  # повторный клик меняет направление
        if not ctrl:
            keys[:] = [keys[pos]]
    elif ctrl:
        keys.append((section, True))  # Ctrl + клик добавляет столбец в сортировку
    else:
        keys[:] = [(section, True)]
    proxy.resort()
    _update_header_labels(view)


def _reset_sort(view):
    proxy = view.model()
    proxy.keys.clear()
    proxy.resort()
    _update_header_labels(view)



class _Frozen(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        header = view.horizontalHeader()
        header.moveSection(header.visualIndex(0), 0)
        self.fv = QTableView(view)
        self.fv.setModel(view.model())
        self.fv.setSelectionModel(view.selectionModel())
        self.fv.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fv.verticalHeader().hide()
        self.fv.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.fv.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fv.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fv.setStyleSheet("QTableView { border: none; border-right: 2px solid #9B1C1C; }")
        for c in range(1, view.model().columnCount()):
            self.fv.setColumnHidden(c, True)
        self.fv.setColumnWidth(0, view.columnWidth(0))
        view.viewport().stackUnder(self.fv)
        header.sectionResized.connect(self.on_column_resized)
        view.verticalHeader().sectionResized.connect(self.on_row_resized)
        self.fv.verticalScrollBar().valueChanged.connect(view.verticalScrollBar().setValue)
        view.verticalScrollBar().valueChanged.connect(self.fv.verticalScrollBar().setValue)
        view.installEventFilter(self)
        self.update_geometry()
        self.fv.show()

    def on_column_resized(self, logical, _old, new):
        if logical == 0:
            self.fv.setColumnWidth(0, new)
            self.update_geometry()

    def on_row_resized(self, row, _old, new):
        self.fv.setRowHeight(row, new)

    def update_geometry(self):
        v = self.view
        self.fv.setGeometry(v.frameWidth(), v.frameWidth(), v.columnWidth(0),
                            v.viewport().height() + v.horizontalHeader().height())

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.update_geometry()
        return False

    def close(self):
        self.fv.deleteLater()
        self.deleteLater()


def _apply_freeze(view):
    old = getattr(view, "_frozen", None)
    if old is not None:
        try:
            old.close()
        except RuntimeError:
            pass
        view._frozen = None
    if getattr(view, "_freeze_wanted", False) and view.model() is not None and view.model().columnCount() > 1:
        try:
            view._frozen = _Frozen(view)
        except Exception:  # noqa: BLE001  (закрепление - удобство, а не необходимость)
            log.exception("Не удалось закрепить столбец")
            view._freeze_wanted = False


def _toggle_freeze(view):
    view._freeze_wanted = not getattr(view, "_freeze_wanted", False)
    _apply_freeze(view)



def snapshot(view):
    proxy = view.model()
    if proxy is None:
        return [], [], []
    cols = proxy.columnCount()
    headers = list(getattr(view, "_base_headers", [str(proxy.headerData(c, Qt.Orientation.Horizontal)) for c in range(cols)]))
    rows = [[proxy.index(r, c).data(Qt.ItemDataRole.DisplayRole) for c in range(cols)] for r in range(proxy.rowCount())]
    selected = sorted({i.row() for i in view.selectionModel().selectedRows()}) if view.selectionModel() else []
    return headers, rows, [rows[r] for r in selected]


def _copy_selected(view):
    _h, _rows, sel = snapshot(view)
    QApplication.clipboard().setText("\n".join("\t".join("" if v is None else str(v) for v in row) for row in sel))


def _body_menu(view, pos):
    menu = QMenu(view)
    menu.addAction(i18n.translate("Копировать выделенные строки")).triggered.connect(lambda: _copy_selected(view))
    if getattr(view, "_open_export", None):
        menu.addAction(i18n.translate("Экспорт выделенных строк...")).triggered.connect(view._open_export)
    extras = getattr(view, "_extra_actions", [])
    if extras:
        menu.addSeparator()
        for text, callback in extras:
            menu.addAction(i18n.translate(text)).triggered.connect(callback)
    menu.exec(view.viewport().mapToGlobal(pos))


def _header_menu(view, pos):
    menu = QMenu(view)
    frozen = getattr(view, "_freeze_wanted", False)
    menu.addAction(i18n.translate("Открепить первый столбец" if frozen else "Закрепить первый столбец")).triggered.connect(lambda: _toggle_freeze(view))
    menu.addAction(i18n.translate("Сбросить сортировку")).triggered.connect(lambda: _reset_sort(view))
    menu.addAction(i18n.translate("Сбросить порядок столбцов")).triggered.connect(lambda: _reset_order(view))
    menu.exec(view.horizontalHeader().mapToGlobal(pos))


def _reset_order(view):
    header = view.horizontalHeader()
    for logical in range(view.model().columnCount()):
        header.moveSection(header.visualIndex(logical), logical)


def make_proxy(parent):
    return MultiSortProxy(parent)


def enhance(view, headers):
    view._base_headers = list(headers)
    header = view.horizontalHeader()
    view.setSortingEnabled(False) 
    header.setSectionsMovable(True)
    header.setSectionsClickable(True)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    header.setStretchLastSection(True)
    view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    if not getattr(view, "_tools_installed", False):
        header.sectionClicked.connect(lambda i, v=view: _on_header_click(v, i))
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(lambda p, v=view: _header_menu(v, p))
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.customContextMenuRequested.connect(lambda p, v=view: _body_menu(v, p))
        view._tools_installed = True
    _apply_freeze(view)
