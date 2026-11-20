from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout

try:
    from PySide6.QtCharts import (QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView,
                                  QHorizontalBarSeries, QPieSeries, QValueAxis)
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

PALETTE = ["#9B1C1C", "#E57373", "#F2B8B8", "#6D1212", "#C62828", "#D9A0A0"]
TEXT = QColor("#2B1114")


def _clear(frame):
    layout = frame.layout() or QVBoxLayout(frame)
    layout.setContentsMargins(6, 6, 6, 6)
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()
    return layout


def show_message(frame, text):
    label = QLabel(text)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setWordWrap(True)
    label.setStyleSheet("color: #7A4A4F; font-size: 10pt; border: none; background: transparent;")
    _clear(frame).addWidget(label)


def _chart(title, legend=True):
    chart = QChart()
    chart.setTitle(title)
    font = QFont("Inter", 10)
    font.setBold(True)
    chart.setTitleFont(font)
    chart.setTitleBrush(TEXT)
    chart.setBackgroundVisible(False)
    chart.setMargins(QMargins(0, 0, 0, 0))
    chart.legend().setVisible(legend)
    chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
    chart.legend().setLabelColor(TEXT)
    return chart


def _show(frame, chart):
    view = QChartView(chart)
    view.setRenderHint(QPainter.RenderHint.Antialiasing)
    view.setStyleSheet("background: transparent; border: none;")
    _clear(frame).addWidget(view)


def _style_axis(axis):
    axis.setLabelsColor(TEXT)
    axis.setGridLineColor(QColor("#EBD6D8"))


def _pairs(frame, title, names, data, empty, angle=0):
    if not data or not any(a or b for _, a, b in data):
        return show_message(frame, empty)
    chart = _chart(title)
    first, second = QBarSet(names[0]), QBarSet(names[1])
    first.setColor(QColor(PALETTE[0]))
    second.setColor(QColor(PALETTE[1]))
    for _, a, b in data:
        first.append(a)
        second.append(b)
    series = QBarSeries()
    series.append(first)
    series.append(second)
    chart.addSeries(series)
    axis_x = QBarCategoryAxis()
    axis_x.append([d[0] for d in data])
    axis_x.setLabelsAngle(angle)
    _style_axis(axis_x)
    axis_y = QValueAxis()
    axis_y.setRange(0, max(1, max(max(a, b) for _, a, b in data)))
    axis_y.setLabelFormat("%d")
    axis_y.applyNiceNumbers()
    _style_axis(axis_y)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(axis_x)
    series.attachAxis(axis_y)
    _show(frame, chart)


def show_checks(frame, data):
    _pairs(frame, "Проверки текстов за 14 дней", ("Проверки", "Найдено ошибок"), data, "Проверок текстов за последние дни пока не было", -90)


def show_answers_days(frame, data):
    _pairs(frame, "Ответы за 14 дней", ("Верно", "Неверно"), data, "Ответов за последние дни пока не было", -90)


def show_answers_types(frame, data):
    _pairs(frame, "Ответы по типам упражнений", ("Верно", "Неверно"), data, "Ответов пока нет")


def show_top_errors(frame, data):
    if not data:
        return show_message(frame, "Найденных ошибок пока нет")
    chart = _chart("Частые ошибки", legend=False)
    bars = QBarSet("Ошибок")
    bars.setColor(QColor(PALETTE[0]))
    ordered = list(reversed(data))
    for _, n in ordered:
        bars.append(n)
    series = QHorizontalBarSeries()
    series.append(bars)
    series.setLabelsVisible(True)
    chart.addSeries(series)
    axis_y = QBarCategoryAxis()
    axis_y.append([w[:14] for w, _ in ordered])
    _style_axis(axis_y)
    axis_x = QValueAxis()
    axis_x.setRange(0, max(1, max(n for _, n in data)))
    axis_x.setLabelFormat("%d")
    axis_x.applyNiceNumbers()
    _style_axis(axis_x)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(axis_y)
    series.attachAxis(axis_x)
    _show(frame, chart)


def show_roles(frame, data):
    if not data:
        return show_message(frame, "Пользователей пока нет")
    chart = _chart("Пользователи по ролям")
    series = QPieSeries()
    series.setHoleSize(0.4)
    for i, (name, n) in enumerate(data):
        sl = series.append(f"{name}: {n}", n)
        sl.setColor(QColor(PALETTE[i % len(PALETTE)]))
        sl.setLabelVisible(False)
    chart.addSeries(series)
    _show(frame, chart)
