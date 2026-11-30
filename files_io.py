import csv
import io
import json
import os
import zipfile
from datetime import date, datetime
from pathlib import Path

FORMATS = {"csv": ".csv", "json": ".json", "xlsx": ".xlsx", "pdf": ".pdf"}
FILTERS = {
    "csv": "CSV (*.csv)",
    "json": "JSON (*.json)",
    "xlsx": "Excel (*.xlsx)",
    "pdf": "PDF (*.pdf)",
}
MAX_IMPORT_SIZE = 20 * 1024 * 1024

_FONT_CANDIDATES = [
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        return v.isoformat()
    return v


def ensure_ext(path, fmt):
    ext = FORMATS[fmt]
    return path if path.lower().endswith(ext) else path + ext


def format_by_ext(path):
    ext = Path(path).suffix.lower()
    for fmt, e in FORMATS.items():
        if e == ext and fmt != "pdf":
            return fmt
    return None


def write_table(path, fmt, headers, rows, title="", csv_encoding="utf-8-sig", csv_delimiter=";", progress=None):
    path = ensure_ext(str(path), fmt)
    rows = [[_cell(v) for v in r] for r in rows]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    total = len(rows)
    if fmt == "csv":
        with open(path, "w", encoding=csv_encoding, newline="", errors="replace") as f:
            w = csv.writer(f, delimiter=csv_delimiter)
            w.writerow(headers)
            for n, row in enumerate(rows, 1):
                w.writerow(row)
                if progress and n % 500 == 0:
                    progress(n, total)
    elif fmt == "json":
        data = [dict(zip(headers, r)) for r in rows]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    elif fmt == "xlsx":
        _write_xlsx(path, headers, rows, title, progress)
    elif fmt == "pdf":
        _write_pdf(path, headers, rows, title)
    else:
        raise ValueError(f"Неизвестный формат: {fmt}")
    return path


def _write_xlsx(path, headers, rows, title, progress=None):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as e:
        raise ValueError("Для экспорта в Excel установите библиотеку: pip install openpyxl") from e
    wb = Workbook()
    ws = wb.active
    ws.title = (title or "Данные")[:31]
    ws.append(list(headers))
    for c in ws[1]:
        c.font = Font(bold=True)
    for n, r in enumerate(rows, 1):
        ws.append(r)
        if progress and n % 500 == 0:
            progress(n, len(rows))
    for i, h in enumerate(headers, 1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:200]])
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(max(width + 2, 10), 60)
    wb.save(path)


def _find_font():
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def _write_pdf(path, headers, rows, title):
    _write_pdf_sections(path, [(title or "Экспорт данных", headers, rows)])


def _write_pdf_sections(path, sections):
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as e:
        raise ValueError("Для экспорта в PDF установите библиотеку: pip install reportlab") from e
    font_path = _find_font()
    if font_path is None:
        raise ValueError("Не найден шрифт с кириллицей (Arial или DejaVu Sans) для PDF.")
    if "AppFont" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("AppFont", font_path))
    cell = ParagraphStyle("cell", fontName="AppFont", fontSize=8, leading=10)
    head = ParagraphStyle("head", fontName="AppFont", fontSize=8, leading=10, textColor=colors.white)
    h1 = ParagraphStyle("h1", fontName="AppFont", fontSize=14, leading=18)

    def esc(v):
        return str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    doc = SimpleDocTemplate(path, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    story = []
    for n, (title, headers, rows) in enumerate(sections):
        if n:
            story.append(PageBreak())
        data = [[Paragraph(esc(h), head) for h in headers]]
        data += [[Paragraph(esc(v), cell) for v in r] for r in rows]
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#9B1C1C")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CCCCCC")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FDECEC")]),
        ]))
        story += [Paragraph(esc(title), h1), Spacer(1, 8), table]
    doc.build(story)


def write_sections(path, fmt, sections):
    if fmt == "csv":
        path = str(path) if str(path).lower().endswith(".zip") else str(Path(path).with_suffix("")) + ".zip"
    else:
        path = ensure_ext(str(path), fmt)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        data = {k: [dict(zip(h, [_cell(v) for v in r])) for r in rows] for k, _t, h, rows in sections}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    elif fmt == "csv":
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for k, _t, h, rows in sections:
                buf = io.StringIO(newline="")
                w = csv.writer(buf, delimiter=";")
                w.writerow(h)
                w.writerows([[_cell(v) for v in r] for r in rows])
                z.writestr(f"{k}.csv", ("\ufeff" + buf.getvalue()).encode("utf-8"))
    elif fmt == "xlsx":
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font
        except ImportError as e:
            raise ValueError("Для экспорта в Excel установите библиотеку: pip install openpyxl") from e
        wb = Workbook()
        wb.remove(wb.active)
        for k, _t, h, rows in sections:
            ws = wb.create_sheet(k[:31])
            ws.append(list(h))
            for c in ws[1]:
                c.font = Font(bold=True)
            for r in rows:
                ws.append([_cell(v) for v in r])
        wb.save(path)
    elif fmt == "pdf":
        _write_pdf_sections(path, [(t, h, [[_cell(v) for v in r] for r in rows]) for _k, t, h, rows in sections])
    else:
        raise ValueError(f"Неизвестный формат: {fmt}")
    return path


def read_table(path):
    fmt = format_by_ext(path)
    if fmt is None:
        raise ValueError("Поддерживаются файлы .csv, .json и .xlsx.")
    if os.path.getsize(path) > MAX_IMPORT_SIZE:
        raise ValueError("Файл слишком большой (максимум 20 МБ).")
    if fmt == "csv":
        return _read_csv(path)
    if fmt == "json":
        return _read_json(path)
    return _read_xlsx(path)


def _read_csv(path, encoding=None, delimiter=None):
    return _parse_csv(open(path, "rb").read(), encoding, delimiter)


ENCODINGS = {"auto": None, "utf-8": "utf-8-sig", "windows-1251": "cp1251"}
DELIMITERS = {"auto": None, "semicolon": ";", "comma": ",", "tab": "\t"}


def _parse_csv(raw, encoding=None, delimiter=None):
    for enc in ((encoding,) if encoding else ("utf-8-sig", "cp1251")):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("Не удалось определить кодировку файла (ожидается UTF-8 или Windows-1251).")
    first = text.splitlines()[0] if text.strip() else ""
    delim = delimiter or (max(";,\t", key=first.count) if first else ";")
    reader = csv.DictReader(text.splitlines(), delimiter=delim)
    if not reader.fieldnames:
        raise ValueError("Файл пустой.")
    headers = [h.strip() for h in reader.fieldnames if h is not None]
    rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items() if k is not None} for r in reader]
    return headers, rows


def _read_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"Некорректный JSON: {e}") from e
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError("В JSON ожидается список объектов: [{...}, {...}].")
    headers = list(data[0].keys()) if data else []
    rows = [{str(k).strip(): ("" if v is None else str(v).strip()) for k, v in r.items()} for r in data]
    return headers, rows


def _read_xlsx(path):
    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise ValueError("Для импорта из Excel установите библиотеку: pip install openpyxl") from e
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    it = ws.iter_rows(values_only=True)
    try:
        head = next(it)
    except StopIteration:
        raise ValueError("Файл пустой.")
    headers = [("" if h is None else str(h)).strip() for h in head]
    rows = []
    for r in it:
        if all(v is None or str(v).strip() == "" for v in r):
            continue
        rows.append({headers[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(r) if i < len(headers) and headers[i]})
    wb.close()
    return [h for h in headers if h], rows


def read_sections(path, encoding=None, delimiter=None):
    ext = Path(path).suffix.lower()
    if os.path.getsize(path) > MAX_IMPORT_SIZE:
        raise ValueError("Файл слишком большой (максимум 20 МБ).")
    name = Path(path).stem
    if ext == ".zip":
        out, total = [], 0
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if i.filename.lower().endswith(".csv") and not i.is_dir()]
            if not infos:
                raise ValueError("В архиве нет csv-файлов.")
            if len(infos) > 50:
                raise ValueError("В архиве слишком много файлов.")
            for i in infos:
                total += i.file_size
                if i.file_size > MAX_IMPORT_SIZE or total > MAX_IMPORT_SIZE * 2:
                    raise ValueError("Файл в архиве слишком большой.")
                h, rows = _parse_csv(z.read(i), encoding, delimiter)
                out.append((Path(i.filename).stem, h, rows))
        return out
    if ext == ".json":
        with open(path, "r", encoding="utf-8-sig") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError as e:
                raise ValueError(f"Некорректный JSON: {e}") from e
        if isinstance(data, dict):
            out = []
            for k, v in data.items():
                if not isinstance(v, list) or not all(isinstance(r, dict) for r in v):
                    raise ValueError(f"В JSON значение «{k}» должно быть списком объектов.")
                rows = [{str(a).strip(): ("" if b is None else str(b).strip()) for a, b in r.items()} for r in v]
                out.append((k, list(v[0].keys()) if v else [], rows))
            return out
        h, rows = _read_json(path)
        return [(name, h, rows)]
    if ext == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as e:
            raise ValueError("Для импорта из Excel установите библиотеку: pip install openpyxl") from e
        wb = load_workbook(path, read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            head = next(it, None)
            if head is None:
                continue
            headers = [("" if h is None else str(h)).strip() for h in head]
            rows = []
            for r in it:
                if all(v is None or str(v).strip() == "" for v in r):
                    continue
                rows.append({headers[i]: ("" if v is None else str(v).strip())
                             for i, v in enumerate(r) if i < len(headers) and headers[i]})
            out.append((ws.title, [h for h in headers if h], rows))
        wb.close()
        return out
    if ext == ".csv":
        h, rows = _read_csv(path, encoding, delimiter)
        return [(name, h, rows)]
    h, rows = read_table(path)
    return [(name, h, rows)]
