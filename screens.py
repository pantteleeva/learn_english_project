from sqlalchemy.exc import IntegrityError
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, QEvent, QEventLoop, QLocale, QObject, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QStandardItem, QStandardItemModel, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QProgressDialog,
    QTextEdit,
)

import api_client
import i18n
import import_wizard
import perm
import table_tools
import charts
import error_dialog
import toast
import app_logging
import backup
import tts_api
import files_io
import repo

log = app_logging.get("screens")
from repo import ERROR_TYPE_RU
from security import validate_password_strength


_TTS_WORKERS = []


class _TtsWorker(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, content, voice, path):
        super().__init__()
        self._args = (content, voice, path)

    def run(self):
        content, voice, path = self._args
        try:
            tts_api.synthesize(content, voice, path)
            self.done.emit(path)
        except tts_api.TtsError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(str(e))


def slot(win, fn):
    def inner(*_):
        try:
            fn()
        except ValueError as e:
            toast.JOURNAL.appendleft((datetime.now(), "warning", str(e)))
            QMessageBox.warning(win, "Внимание", str(e))
        except IntegrityError as e:
            log.warning("Нарушение целостности данных: %s", e)
            QMessageBox.warning(win, "Внимание", "Действие невозможно: на эту запись ссылаются другие данные "
                                "(например, журнал аудита). Вместо удаления лучше заблокируйте пользователя.")
        except Exception as e:
            log.exception("Ошибка в обработчике действия")
            toast.JOURNAL.appendleft((datetime.now(), "error", f"{type(e).__name__}: {e}"))
            error_dialog.show_error(win, e)
    return inner


def run(win, fn):
    slot(win, fn)()


def fill_table(view, headers, data):
    headers = [i18n.translate(h) for h in headers]
    model = QStandardItemModel(0, len(headers), view)
    model.setHorizontalHeaderLabels(headers)
    for obj_id, values in data:
        items = []
        for c, val in enumerate(values):
            it = QStandardItem()
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                it.setData(val, Qt.ItemDataRole.DisplayRole)
            else:
                it.setText(i18n.translate("" if val is None else str(val)))
            it.setEditable(False)
            if c == 0:
                it.setData(obj_id, Qt.ItemDataRole.UserRole)
            items.append(it)
        model.appendRow(items)
    proxy = table_tools.make_proxy(view)
    proxy.setSourceModel(model)
    view.setModel(proxy)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.verticalHeader().setVisible(False)
    view.resizeColumnsToContents()
    table_tools.enhance(view, headers)


def selected_ids_all(view):
    proxy = view.model()
    if proxy is None or view.selectionModel() is None:
        return []
    return [proxy.index(i.row(), 0).data(Qt.ItemDataRole.UserRole) for i in view.selectionModel().selectedRows()]


def selected_id(view):
    sm = view.selectionModel()
    if sm is None:
        return None
    idx = sm.selectedRows()
    return idx[0].data(Qt.ItemDataRole.UserRole) if idx else None


def fill_combo(combo, items, selected=None):
    combo.blockSignals(True)
    combo.clear()
    for label, value in items:
        combo.addItem(label, value)
    if selected is not None:
        i = combo.findData(selected)
        if i >= 0:
            combo.setCurrentIndex(i)
    combo.blockSignals(False)


def confirm(win, text):
    return QMessageBox.question(win, "Подтверждение", text) == QMessageBox.StandardButton.Yes


def info(win, text):
    if len(text) <= 140 and "\n" not in text:
        toast.notify(win, text, "success")
    else:
        toast.JOURNAL.appendleft((datetime.now(), "info", text.split("\n")[0]))
        QMessageBox.information(win, "Готово", text)


def need_selected(view):
    sid = selected_id(view)
    if sid is None:
        raise ValueError("Сначала выберите строку в таблице.")
    return sid


def try_register(nav, win):
    from db import registration_conflict
    ui = win.ui
    full_name, email = ui.lineEdit.text().strip(), ui.lineEdit_2.text().strip()
    login, pw, pw2 = ui.lineEdit_3.text().strip(), ui.lineEdit_4.text(), ui.lineEdit_5.text()
    if not all((full_name, email, login, pw, pw2)):
        raise ValueError("Заполните все поля.")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise ValueError("Введите корректный email.")
    if len(login) < 3:
        raise ValueError("Логин должен содержать не менее 3 символов.")
    if pw != pw2:
        raise ValueError("Пароли не совпадают.")
    err = validate_password_strength(pw) or registration_conflict(login, email)
    if err:
        raise ValueError(err)
    nav.begin_challenge("register", email, {"full_name": full_name, "email": email, "login": login, "password": pw})


def setup_user_main(nav, win):
    ui = win.ui
    ui.textEdit_2.setReadOnly(True)
    if nav.pending_text is not None:
        ui.textEdit.setPlainText(nav.pending_text)
        nav.pending_text = None

    def clear_marks():
        ui.textEdit.setExtraSelections([])

    def mark(found):
        total = len(ui.textEdit.toPlainText())
        fmt = QTextCharFormat()
        fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
        fmt.setUnderlineColor(QColor("#9B1C1C"))
        fmt.setBackground(QColor("#FDECEC"))
        sels = []
        for f in found:
            off, ln = f.get("offset"), f.get("length")
            if off is None or not ln or off + ln > total:
                continue
            cur = QTextCursor(ui.textEdit.document())
            cur.setPosition(off)
            cur.setPosition(off + ln, QTextCursor.MoveMode.KeepAnchor)
            sel = QTextEdit.ExtraSelection()
            sel.cursor, sel.format = cur, fmt
            sels.append(sel)
        ui.textEdit.setExtraSelections(sels)

    def source_line(res):
        at = res["fetched_at"].strftime("%d.%m.%Y %H:%M") if res["fetched_at"] else ""
        return {
            "api": f"Источник: LanguageTool API, {at}",
            "cache": f"Источник: кеш (ответ API от {at})",
            "cache_stale": f"Источник: устаревший кеш от {at}. API недоступно: {res['note']}",
            "local": f"API недоступно: {res['note']}\nВыполнена локальная проверка по словарю приложения.",
        }[res["source"]]

    def check():
        content = ui.textEdit.toPlainText()
        if not content.strip():
            raise ValueError("Введите или загрузите текст для проверки.")
        clear_marks()
        ui.textEdit_rule.clear()
        ui.textEdit_2.setPlainText("Проверка…")
        ui.pushButton_7.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            res = repo.check_text_api(nav.user["id"], content)
        except Exception:
            ui.textEdit_2.clear()
            raise
        finally:
            QApplication.restoreOverrideCursor()
            ui.pushButton_7.setEnabled(True)
        found = res["found"]
        ui.textEdit_2.setToolTip(source_line(res))
        if not found:
            ui.textEdit_2.setPlainText("Ошибок не найдено.")
            ui.textEdit_rule.clear()
            return
        lines = []
        for i, f in enumerate(found, 1):
            line = f"{i}. {f['wrong']} → {f['right'] or '—'}  ({ERROR_TYPE_RU[f['type']]})\n    {f['message']}"
            if f.get("info"):
                line += f"\n    Слово из словаря: {f['info']}"
            lines.append(line)
        ui.textEdit_2.setPlainText(f"Найдено ошибок: {len(found)}\n\n" + "\n\n".join(lines))
        rules = {f["rule"] for f in found if f["rule"]}
        ui.textEdit_rule.setPlainText("\n\n".join(sorted(rules)) if rules
                                      else "Для найденных слов правило в базе не указано.")
        mark(found)

    speech = {"engine": None, "player": None, "worker": None, "cancel": False, "alive": True}

    def listen_text():
        sel = ui.textEdit.textCursor().selectedText().replace("\u2029", "\n").strip()
        return sel or ui.textEdit.toPlainText().strip()

    def set_listen_button(active):
        if speech["alive"]:
            ui.pushButton_listen.setText("Остановить" if active else "Прослушать")

    def is_busy():
        w, p, e = speech["worker"], speech["player"], speech["engine"]
        if w is not None and w.isRunning():
            return True
        if p is not None:
            from PySide6.QtMultimedia import QMediaPlayer
            if p.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
                return True
        if e is not None:
            from PySide6.QtTextToSpeech import QTextToSpeech
            return e.state() == QTextToSpeech.State.Speaking
        return False

    def stop_speech():
        speech["cancel"] = True
        if speech["player"] is not None:
            speech["player"].stop()
        if speech["engine"] is not None:
            speech["engine"].stop()
        set_listen_button(False)

    def on_system_state(state):
        from PySide6.QtTextToSpeech import QTextToSpeech
        set_listen_button(state == QTextToSpeech.State.Speaking)

    def system_engine():
        if speech["engine"] is not None:
            return speech["engine"]
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
        except ImportError:
            raise ValueError("Нет модуля Qt Text-To-Speech (pip install PySide6-Addons).") from None
        eng = QTextToSpeech(win)
        if eng.state() == QTextToSpeech.State.Error:
            raise ValueError("В системе не найден движок синтеза речи.")
        english = [v for v in eng.availableVoices() if v.locale().language() == QLocale.Language.English]
        if not english:
            raise ValueError("В системе нет английского голоса (Windows: Параметры → Время и язык → Речь → Добавить голоса).")
        eng.setVoice(english[0])
        eng.setRate(-0.15)
        eng.stateChanged.connect(on_system_state)
        speech["engine"] = eng
        return eng

    def speak_with_system(content, reason):
        try:
            system_engine().say(content)
            ui.pushButton_listen.setToolTip(f"Онлайн-озвучка недоступна ({reason}). Используется голос системы.")
        except ValueError as e:
            set_listen_button(False)
            QMessageBox.warning(win, "Озвучка", f"Онлайн-озвучка: {reason}\nГолос системы: {e}")

    def play_file(path, content):
        from PySide6.QtCore import QUrl
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        except ImportError:
            speak_with_system(content, "нет модуля QtMultimedia")
            return
        if speech["player"] is None:
            player = QMediaPlayer(win)
            player.setAudioOutput(QAudioOutput(win))
            player.playbackStateChanged.connect(
                lambda st: set_listen_button(st != QMediaPlayer.PlaybackState.StoppedState))
            speech["player"] = player
        player = speech["player"]
        try:
            player.errorOccurred.disconnect()
        except (RuntimeError, TypeError):
            pass
        player.errorOccurred.connect(lambda *_: (Path(path).unlink(missing_ok=True),
                                                 speak_with_system(content, "не удалось воспроизвести звук")))
        player.setSource(QUrl.fromLocalFile(str(path)))
        player.play()
        ui.pushButton_listen.setToolTip("")

    def on_synth_done(path, content):
        if not speech["alive"] or speech["cancel"]:
            return
        play_file(path, content)

    def on_synth_failed(reason, content):
        if not speech["alive"] or speech["cancel"]:
            return
        speak_with_system(content, reason)

    def listen():
        if is_busy():
            stop_speech()
            return
        content = listen_text()
        if not content:
            raise ValueError("Введите текст, который нужно прослушать.")
        if len(content) > tts_api.MAX_CHARS:
            raise ValueError(f"Слишком длинный текст для озвучки (максимум {tts_api.MAX_CHARS} символов). "
                             "Выделите часть текста и нажмите «Прослушать» снова.")
        speech["cancel"] = False
        voice = repo.get_settings().get("tts_voice") or tts_api.DEFAULT_VOICE
        path = tts_api.cache_path(content, voice)
        if path.exists():
            set_listen_button(True)
            play_file(path, content)
            return
        set_listen_button(True)
        worker = _TtsWorker(content, voice, str(path))
        worker.done.connect(lambda p, c=content: on_synth_done(p, c), Qt.ConnectionType.QueuedConnection)
        worker.failed.connect(lambda r, c=content: on_synth_failed(r, c), Qt.ConnectionType.QueuedConnection)
        speech["worker"] = worker
        _TTS_WORKERS.append(worker)
        worker.finished.connect(lambda w=worker: _TTS_WORKERS.remove(w) if w in _TTS_WORKERS else None)
        worker.start()

    class _StopOnClose(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Close:
                speech["alive"] = False
                stop_speech_quiet()
            return False

    def stop_speech_quiet():
        speech["cancel"] = True
        for key in ("player", "engine"):
            if speech[key] is not None:
                speech[key].stop()

    win._stop_on_close = _StopOnClose(win)
    win.installEventFilter(win._stop_on_close)
    ui.pushButton_listen.clicked.connect(slot(win, listen))

    ui.textEdit.textChanged.connect(clear_marks)
    ui.pushButton_7.clicked.connect(slot(win, check))


HISTORY_STATUSES = [("Все", None)] + [(v, k) for k, v in repo.STATUS_RU.items()]


def setup_user_history(nav, win):
    ui, uid = win.ui, nav.user["id"]
    fill_combo(ui.comboBox, HISTORY_STATUSES)
    today = QDate.currentDate()
    ui.dateEdit.setDate(today.addMonths(-1))
    ui.dateEdit_2.setDate(today)
    state = {"filters": False}

    def load():
        kw = {"search": ui.lineEdit.text().strip()}
        if state["filters"]:
            me = ui.lineEdit_2.text().strip()
            if me and not me.isdigit():
                raise ValueError("В поле «Ошибок» введите целое число.")
            kw.update(status=ui.comboBox.currentData(), d_from=ui.dateEdit.date().toPython(),
                      d_to=ui.dateEdit_2.date().toPython(), min_errors=int(me) if me else None)
        fill_table(ui.tableView, ["Дата", "Статус", "Ошибок", "Текст"], repo.list_history(uid, **kw))

    def apply_filters():
        state["filters"] = True
        load()

    def reset():
        state["filters"] = False
        ui.lineEdit.clear()
        ui.lineEdit_2.clear()
        ui.comboBox.setCurrentIndex(0)
        ui.dateEdit.setDate(today.addMonths(-1))
        ui.dateEdit_2.setDate(today)
        load()

    def open_text():
        content = repo.get_verify_text(uid, need_selected(ui.tableView))
        if content is None:
            raise ValueError("Текст не найден.")
        nav.pending_text = content
        nav.go("user_main")

    def delete():
        vid = need_selected(ui.tableView)
        if confirm(win, "Удалить выбранную проверку из истории?"):
            repo.delete_verify(uid, vid)
            load()

    ui.pushButton_7.clicked.connect(slot(win, load))
    ui.pushButton_11.clicked.connect(slot(win, apply_filters))
    ui.pushButton_12.clicked.connect(slot(win, reset))
    ui.pushButton_9.clicked.connect(slot(win, open_text))
    ui.pushButton_10.clicked.connect(slot(win, delete))
    ui.lineEdit.returnPressed.connect(slot(win, load))
    run(win, load)


def draw_answer_charts(ui, student=None, etype=None, correct=None, period=None):
    if not charts.AVAILABLE:
        for frame in (ui.frame_6, ui.frame_7):
            charts.show_message(frame, "Для графиков установите модуль: pip install PySide6-Addons")
        return
    charts.show_answers_days(ui.frame_6, repo.chart_answers_days(student, etype, correct))
    charts.show_answers_types(ui.frame_7, repo.chart_answers_types(student, etype, correct, period))


def setup_user_progress(nav, win):
    ui, uid = win.ui, nav.user["id"]

    def load():
        att, ok, errs, checks = repo.progress(uid)
        ui.label_7.setText(str(att))
        ui.label_8.setText(str(errs))
        ui.label_9.setText(f"{round(ok * 100 / att)}%" if att else "—")
        ui.label_10.setText(str(checks))
        fill_table(ui.tableView, ["Дата", "Тип", "Задание", "Ваш ответ", "Результат"], repo.recent_attempts(uid))
        draw_answer_charts(ui, student=uid)

    run(win, load)


PROMPTS = {"insert_letter": "Вставьте пропущенную букву:", "choose": "Выберите правильный вариант:",
           "fix_error": "Исправьте ошибку:"}


def setup_user_exercise(nav, win):
    ui, uid = win.ui, nav.user["id"]
    fill_combo(ui.comboBox, [(str(n), n) for n in (5, 10, 15, 20)], selected=10)
    fill_combo(ui.comboBox_2, [("Все категории", None)] + [(n, i) for i, n in repo.categories()])
    st = {"sid": None, "items": [], "idx": 0, "ok": 0}

    def idle(msg="Выберите параметры и нажмите «Начать»"):
        st.update(sid=None, items=[], idx=0, ok=0)
        ui.label_4.setText("0")
        ui.label_7.setText("0")
        ui.label_8.setText(msg)
        ui.lineEdit.clear()
        ui.lineEdit.setEnabled(False)
        ui.pushButton_8.setEnabled(False)
        ui.pushButton_9.setEnabled(True)

    def show_current():
        ex_id, etype, content = st["items"][st["idx"]]
        ui.label_4.setText(str(st["idx"] + 1))
        ui.label_7.setText(str(len(st["items"])))
        ui.label_8.setText(f"{PROMPTS.get(etype, '')}\n{content}")
        ui.lineEdit.clear()
        ui.lineEdit.setFocus()

    def start():
        sid, items = repo.start_session(uid, ui.comboBox_2.currentData(), ui.comboBox.currentData())
        if not items:
            raise ValueError("В этой категории пока нет заданий.")
        st.update(sid=sid, items=items, idx=0, ok=0)
        ui.lineEdit.setEnabled(True)
        ui.pushButton_8.setEnabled(True)
        ui.pushButton_9.setEnabled(False)
        show_current()

    def finish():
        if st["sid"] is None:
            return
        total, ok = len(st["items"]), st["ok"]
        done = st["idx"] >= total
        repo.finish_session(st["sid"], "completed" if done else "aborted")
        idle(f"Готово. Верных ответов: {ok} из {total}." if done else "Сеанс завершён досрочно.")

    def check():
        answer = ui.lineEdit.text().strip()
        if not answer:
            raise ValueError("Введите ответ.")
        ok, correct, expl = repo.submit_attempt(uid, st["sid"], st["items"][st["idx"]][0], answer)
        st["ok"] += int(ok)
        msg = "Верно!" if ok else f"Неверно. Правильный ответ: {correct}"
        if expl:
            msg += f"\n\n{expl}"
        QMessageBox.information(win, "Результат", msg)
        st["idx"] += 1
        if st["idx"] >= len(st["items"]):
            finish()
        else:
            show_current()

    ui.pushButton_9.clicked.connect(slot(win, start))
    ui.pushButton_8.clicked.connect(slot(win, check))
    ui.lineEdit.returnPressed.connect(slot(win, check))
    ui.pushButton_7.clicked.connect(slot(win, finish))
    idle()


def setup_results(nav, win):
    ui = win.ui
    fill_combo(ui.comboBox, [("Все ученики", None)] + [(n, i) for i, n in repo.students()])
    fill_combo(ui.comboBox_2, [("Все типы", None)] + [(v, k) for k, v in repo.TYPE_RU.items()])
    fill_combo(ui.comboBox_3, [("Все", None), ("Верно", 1), ("Неверно", 0)])
    fill_combo(ui.comboBox_4, [("За всё время", None), ("Сегодня", 1), ("7 дней", 7), ("30 дней", 30)])

    def load():
        fill_table(ui.tableView, ["Дата", "Ученик", "Тип", "Задание", "Ответ", "Результат"],
                   repo.list_results(ui.comboBox.currentData(), ui.comboBox_2.currentData(),
                                     ui.comboBox_3.currentData(), ui.comboBox_4.currentData()))
        draw_answer_charts(ui, ui.comboBox.currentData(), ui.comboBox_2.currentData(), ui.comboBox_3.currentData(), ui.comboBox_4.currentData())

    def reset():
        for c in (ui.comboBox, ui.comboBox_2, ui.comboBox_3, ui.comboBox_4):
            c.setCurrentIndex(0)
        load()

    ui.pushButton_7.clicked.connect(slot(win, load))
    ui.pushButton_8.clicked.connect(slot(win, reset))
    run(win, load)


def _set_trash_count(ui, table):
    ui.button_trash.setText(f"Корзина({repo.trash_count(table)})")


def setup_rules(nav, win):
    ui, actor = win.ui, nav.user["id"]
    fill_combo(ui.comboBox, [(n, i) for i, n in repo.categories()])
    st = {"id": None}
    is_admin = hasattr(ui, "comboBox_2")
    if is_admin:
        fill_combo(ui.comboBox_2, [("Правила", "rules"), ("Категории правил", "cats"), ("Слова", "words")])
    crud = [ui.pushButton_9, ui.pushButton_10, ui.pushButton_11, ui.pushButton_7, ui.pushButton_8]

    def clear_form():
        st["id"] = None
        ui.lineEdit.clear()
        ui.textEdit.clear()
        ui.lineEdit_2.clear()

    def load():
        kind = ui.comboBox_2.currentData() if is_admin else "rules"
        search = ui.lineEdit_3.text().strip()
        for b in crud[:3]:
            b.setEnabled(True)
        for b in crud[3:]:
            b.setEnabled(kind == "rules")
        if kind == "cats":
            fill_table(ui.tableView, ["Категория", "Правил"], repo.list_categories_table())
        elif kind == "words":
            fill_table(ui.tableView, ["Слово", "Часть речи", "Перевод", "Транскрипция"], repo.list_words_table(search))
        else:
            fill_table(ui.tableView, ["Название", "Категория", "Описание", "Примеры"], repo.list_rules(search))
            ui.tableView.selectionModel().selectionChanged.connect(lambda *_: on_select())
        _set_trash_count(ui, "rule")

    def on_select():
        rid = selected_id(ui.tableView)
        if rid is None:
            return
        r = repo.get_rule(rid)
        if r:
            st["id"] = rid
            ui.lineEdit.setText(r[0])
            ui.comboBox.setCurrentIndex(max(ui.comboBox.findData(r[1]), 0))
            ui.textEdit.setPlainText(r[2])
            ui.lineEdit_2.setText(r[3] or "")

    def current_kind():
        return ui.comboBox_2.currentData() if is_admin else "rules"

    def ask_word(initial=("", "noun", "", "")):
        spelling, ok = QInputDialog.getText(win, "Слово", "Слово (английское):", text=initial[0])
        if not ok:
            return None
        names = list(repo.POS_RU.values())
        pos_name, ok = QInputDialog.getItem(win, "Слово", "Часть речи:", names, max(names.index(repo.POS_RU.get(initial[1], names[0])), 0), False)
        if not ok:
            return None
        translation, ok = QInputDialog.getText(win, "Слово", "Перевод:", text=initial[2])
        if not ok:
            return None
        transcription, ok = QInputDialog.getText(win, "Слово", "Транскрипция (необязательно):", text=initial[3])
        if not ok:
            return None
        pos = next(k for k, v in repo.POS_RU.items() if v == pos_name)
        return spelling, pos, translation, transcription

    def add():
        kind = current_kind()
        if kind == "cats":
            name, ok = QInputDialog.getText(win, "Категория правил", "Название категории:")
            if ok:
                repo.save_category(actor, None, name)
                load()
                info(win, "Категория добавлена.")
            return
        if kind == "words":
            data = ask_word()
            if data:
                repo.save_word(actor, None, *data)
                load()
                info(win, "Слово добавлено.")
            return
        ui.tableView.clearSelection()
        clear_form()
        ui.lineEdit.setFocus()

    def edit():
        kind = current_kind()
        if kind == "cats":
            cid = need_selected(ui.tableView)
            name, ok = QInputDialog.getText(win, "Категория правил", "Название категории:", text=repo.get_category(cid) or "")
            if ok:
                repo.save_category(actor, cid, name)
                load()
                info(win, "Категория изменена.")
            return
        if kind == "words":
            wid = need_selected(ui.tableView)
            data = ask_word(repo.get_word(wid))
            if data:
                repo.save_word(actor, wid, *data)
                load()
                info(win, "Слово изменено.")
            return
        need_selected(ui.tableView)
        ui.lineEdit.setFocus()

    def save():
        name, desc = ui.lineEdit.text().strip(), ui.textEdit.toPlainText().strip()
        if not name or not desc:
            raise ValueError("Заполните название и описание правила.")
        repo.save_rule(actor, st["id"], name, ui.comboBox.currentData(), desc, ui.lineEdit_2.text().strip())
        clear_form()
        load()
        info(win, "Правило сохранено.")

    def delete():
        kind = current_kind()
        if kind in ("cats", "words"):
            item_id = need_selected(ui.tableView)
            if confirm(win, "Удалить категорию безвозвратно?" if kind == "cats" else "Удалить слово безвозвратно?"):
                (repo.delete_category if kind == "cats" else repo.delete_word)(actor, item_id)
                load()
            return
        rid = need_selected(ui.tableView)
        if confirm(win, "Переместить правило в корзину?"):
            repo.soft_delete("rule", rid, actor)
            clear_form()
            load()

    def cancel():
        clear_form()
        ui.tableView.clearSelection()

    ui.pushButton_9.clicked.connect(slot(win, add))
    ui.pushButton_10.clicked.connect(slot(win, edit))
    ui.pushButton_11.clicked.connect(slot(win, delete))
    ui.pushButton_7.clicked.connect(slot(win, save))
    ui.pushButton_8.clicked.connect(slot(win, cancel))
    ui.pushButton_13.clicked.connect(slot(win, load))
    ui.lineEdit_3.returnPressed.connect(slot(win, load))
    if is_admin:
        ui.comboBox_2.currentIndexChanged.connect(slot(win, load))
    def publish(flag):
        if hasattr(ui, "comboBox_2") and ui.comboBox_2.currentData() not in (None, "rules"):
            raise ValueError("Публикация доступна только для правил.")
        ids = selected_ids_all(ui.tableView)
        if not ids:
            raise ValueError("Выберите строки в таблице.")
        n = repo.set_active(nav.user["id"], "rule", ids, flag)
        info(win, f"{'Опубликовано' if flag else 'Снято с публикации'}: {n}")

    ui.tableView._extra_actions = [("Опубликовать", slot(win, lambda: publish(1))),
                                   ("Снять с публикации", slot(win, lambda: publish(0)))]
    run(win, load)


def setup_exercises(nav, win):
    ui, actor = win.ui, nav.user["id"]
    fill_combo(ui.comboBox, [(v, k) for k, v in repo.TYPE_RU.items()])
    fill_combo(ui.comboBox_2, [("— без правила —", None)] + [(n, i) for i, n in repo.rules_short()])
    fill_combo(ui.comboBox_4, [("1 — лёгкий", 1), ("2 — средний", 2), ("3 — сложный", 3)])
    st = {"id": None}

    def clear_form():
        st["id"] = None
        for w in (ui.lineEdit_2, ui.lineEdit_4, ui.lineEdit_5):
            w.clear()

    def load():
        fill_table(ui.tableView, ["Тип", "Задание", "Ответ", "Правило", "Сложность"],
                   repo.list_exercises(ui.lineEdit_3.text().strip()))
        ui.tableView.selectionModel().selectionChanged.connect(lambda *_: on_select())
        _set_trash_count(ui, "exercise")

    def on_select():
        eid = selected_id(ui.tableView)
        if eid is None:
            return
        e = repo.get_exercise(eid)
        if e:
            st["id"] = eid
            ui.comboBox.setCurrentIndex(max(ui.comboBox.findData(e[0]), 0))
            ui.lineEdit_2.setText(e[1])
            ui.comboBox_2.setCurrentIndex(max(ui.comboBox_2.findData(e[2]), 0))
            ui.comboBox_4.setCurrentIndex(max(ui.comboBox_4.findData(e[3]), 0))
            ui.lineEdit_5.setText(e[4] or "")
            ui.lineEdit_4.setText(e[5])

    def add():
        ui.tableView.clearSelection()
        clear_form()
        ui.lineEdit_2.setFocus()

    def save():
        content, answer = ui.lineEdit_2.text().strip(), ui.lineEdit_4.text().strip()
        if not content or not answer:
            raise ValueError("Заполните задание и правильный ответ.")
        repo.save_exercise(actor, st["id"], ui.comboBox.currentData(), content, ui.comboBox_2.currentData(),
                           ui.comboBox_4.currentData(), ui.lineEdit_5.text().strip(), answer)
        clear_form()
        load()
        info(win, "Упражнение сохранено.")

    def delete():
        eid = need_selected(ui.tableView)
        if confirm(win, "Переместить упражнение в корзину?"):
            repo.soft_delete("exercise", eid, actor)
            clear_form()
            load()

    ui.pushButton_9.clicked.connect(slot(win, add))
    ui.pushButton_10.clicked.connect(slot(win, lambda: (need_selected(ui.tableView), ui.lineEdit_2.setFocus())))
    ui.pushButton_11.clicked.connect(slot(win, delete))
    ui.pushButton_7.clicked.connect(slot(win, save))
    ui.pushButton_8.clicked.connect(slot(win, lambda: (clear_form(), ui.tableView.clearSelection())))
    ui.pushButton_13.clicked.connect(slot(win, load))
    ui.lineEdit_3.returnPressed.connect(slot(win, load))
    def publish(flag):
        ids = selected_ids_all(ui.tableView)
        if not ids:
            raise ValueError("Выберите строки в таблице.")
        n = repo.set_active(nav.user["id"], "exercise", ids, flag)
        info(win, f"{'Опубликовано' if flag else 'Снято с публикации'}: {n}")

    ui.tableView._extra_actions = [("Опубликовать", slot(win, lambda: publish(1))),
                                   ("Снять с публикации", slot(win, lambda: publish(0)))]
    run(win, load)


def setup_trash(nav, win):
    ui, actor = win.ui, nav.user["id"]
    users_mode = "users" in win.screen_key
    if users_mode:
        fill_combo(ui.comboBox, [("Все", None), ("Активные", "active"), ("Заблокированные", "blocked")])
    else:
        fill_combo(ui.comboBox, [("Правила", "rule"), ("Упражнения", "exercise")])

    def entity():
        return "user" if users_mode else ui.comboBox.currentData()

    def load():
        search = ui.lineEdit_3.text().strip()
        headers, data = repo.list_deleted(entity(), search, ui.comboBox.currentData() if users_mode else None)
        fill_table(ui.tableView, headers, data)

    def restore():
        repo.restore(entity(), need_selected(ui.tableView), actor)
        load()

    def purge_one():
        oid = need_selected(ui.tableView)
        if confirm(win, "Удалить навсегда? Это действие нельзя отменить."):
            repo.purge(entity(), oid, actor)
            load()

    def purge_all():
        ids = [i for i, _ in repo.list_deleted(entity(), "", None)[1]]
        if not ids:
            raise ValueError("Корзина пуста.")
        if confirm(win, f"Удалить навсегда все записи в корзине ({len(ids)})?"):
            repo.purge_all(entity(), actor, ids)
            load()

    ui.pushButton_9.clicked.connect(slot(win, restore))
    ui.pushButton_10.clicked.connect(slot(win, purge_one))
    ui.pushButton_11.clicked.connect(slot(win, purge_all))
    ui.pushButton_13.clicked.connect(slot(win, load))
    ui.lineEdit_3.returnPressed.connect(slot(win, load))
    ui.comboBox.currentIndexChanged.connect(slot(win, load))
    run(win, load)


def setup_admin_main(nav, win):
    ui = win.ui

    def refresh_charts():
        if not charts.AVAILABLE:
            for frame in (ui.frame_6, ui.frame_7, ui.frame_8):
                charts.show_message(frame, "Для графиков установите модуль: pip install PySide6-Addons")
            return
        charts.show_checks(ui.frame_6, repo.chart_checks_per_day(14))
        charts.show_top_errors(ui.frame_7, repo.chart_top_errors(6))
        charts.show_roles(ui.frame_8, repo.chart_users_by_role())

    def load():
        users, checks, exports = repo.dashboard()
        ui.label_7.setText(str(users))
        ui.label_8.setText(str(checks))
        ui.label_10.setText(str(exports))
        fill_table(ui.tableView, ["Время", "Пользователь", "Действие", "Объект"], repo.audit_rows(limit=50))
        refresh_charts()

    def tick():
        if not win.isVisible():
            timer.stop()
            return
        try:
            load()
        except Exception:
            pass

    timer = QTimer(win)
    timer.setInterval(30000)
    timer.timeout.connect(tick)
    ui.pushButton_7.clicked.connect(slot(win, load))
    run(win, load)
    timer.start()


def setup_admin_users(nav, win):
    ui, actor = win.ui, nav.user["id"]
    fill_combo(ui.comboBox, [(n, i) for i, n in repo.roles()])
    fill_combo(ui.comboBox_2, [(v, k) for k, v in repo.USER_STATUS_RU.items()])
    st = {"id": None}

    def clear_form():
        st["id"] = None
        ui.lineEdit_fio.clear()
        ui.lineEdit.clear()
        ui.lineEdit_2.clear()
        ui.lineEdit_temp.clear()
        ui.comboBox.setCurrentIndex(0)
        ui.comboBox_2.setCurrentIndex(0)

    def load():
        fill_table(ui.tableView, ["ФИО", "Логин", "Email", "Роль", "Статус", "Последний вход"],
                   repo.list_users(ui.lineEdit_3.text().strip()))
        ui.tableView.selectionModel().selectionChanged.connect(lambda *_: on_select())
        _set_trash_count(ui, "user")

    def on_select():
        uid = selected_id(ui.tableView)
        u = repo.get_user(uid) if uid is not None else None
        if u:
            st["id"] = uid
            ui.lineEdit_fio.setText(u[4])
            ui.lineEdit.setText(u[0])
            ui.lineEdit_2.setText(u[1])
            ui.comboBox.setCurrentIndex(max(ui.comboBox.findData(u[2]), 0))
            ui.comboBox_2.setCurrentIndex(max(ui.comboBox_2.findData(u[3]), 0))
            ui.lineEdit_temp.clear()

    def show_temp(temp):
        ui.lineEdit_temp.setText(temp)
        ui.lineEdit_temp.setFocus()
        ui.lineEdit_temp.selectAll()

    def copy_temp():
        if not ui.lineEdit_temp.text():
            raise ValueError("Временного пароля пока нет: создайте пользователя или сбросьте пароль.")
        QApplication.clipboard().setText(ui.lineEdit_temp.text())

    def read_form():
        full_name = ui.lineEdit_fio.text().strip()
        login, email = ui.lineEdit.text().strip(), ui.lineEdit_2.text().strip()
        if not full_name:
            raise ValueError("Укажите ФИО.")
        if len(login) < 3:
            raise ValueError("Логин должен содержать не менее 3 символов.")
        if "@" not in email or "." not in email.split("@")[-1]:
            raise ValueError("Введите корректный email.")
        return full_name, login, email

    def start_new():
        ui.tableView.clearSelection()
        clear_form()
        ui.lineEdit_fio.setFocus()

    def create_new():
        full_name, login, email = read_form()
        temp = repo.create_user(actor, full_name, login, email, ui.comboBox.currentData())
        clear_form()
        load()
        show_temp(temp)
        info(win, "Пользователь создан. Временный пароль показан в карточке справа: передайте его пользователю, "
                  "при первом входе он обязан задать свой пароль.")

    def add():
        if st["id"] is None and ui.lineEdit_fio.text().strip() and ui.lineEdit.text().strip():
            create_new()
        else:
            start_new()

    def edit():
        need_selected(ui.tableView)
        ui.lineEdit_fio.setFocus()

    def save():
        uid = st["id"]
        if uid is None:
            create_new()
            return
        full_name, login, email = read_form()
        if uid == actor and ui.comboBox_2.currentData() == "blocked":
            raise ValueError("Нельзя заблокировать самого себя.")
        repo.update_user(actor, uid, full_name, login, email, ui.comboBox.currentData(), ui.comboBox_2.currentData())
        load()
        info(win, "Изменения сохранены.")

    def delete():
        uid = need_selected(ui.tableView)
        if uid == actor:
            raise ValueError("Нельзя удалить самого себя.")
        if confirm(win, "Переместить пользователя в корзину?"):
            repo.soft_delete("user", uid, actor)
            clear_form()
            load()

    def reset_pw():
        uid = need_selected(ui.tableView)
        if confirm(win, "Сбросить пароль пользователя? Будет создан временный пароль."):
            temp = repo.reset_password(actor, uid)
            show_temp(temp)

    ui.pushButton_9.clicked.connect(slot(win, add))
    ui.pushButton_10.clicked.connect(slot(win, edit))
    ui.pushButton_11.clicked.connect(slot(win, delete))
    ui.pushButton_7.clicked.connect(slot(win, save))
    ui.pushButton_8.clicked.connect(slot(win, lambda: (clear_form(), ui.tableView.clearSelection())))
    ui.pushButton_16.clicked.connect(slot(win, reset_pw))
    ui.pushButton_copy_temp.clicked.connect(slot(win, copy_temp))
    ui.pushButton_13.clicked.connect(slot(win, load))
    ui.lineEdit_3.returnPressed.connect(slot(win, load))
    run(win, load)


def setup_admin_logs(nav, win):
    ui = win.ui
    fill_combo(ui.comboBox, [("Все", None)] + [(n, i) for i, n in repo.all_users()])
    fill_combo(ui.comboBox_2, [("Аудит действий", "audit"), ("Сессии входа", "sessions"),
                               ("Журнал приложения (файл)", "file")])
    audit_filter = [("Все действия", None)] + [(a, a) for a in repo.audit_actions()]
    level_filter = [("Все уровни", None)] + [(lv, lv) for lv in app_logging.LEVELS[1:]]
    fill_combo(ui.comboBox_3, audit_filter)
    fill_combo(ui.comboBox_4, [("За всё время", None), ("Сегодня", 1), ("7 дней", 7), ("30 дней", 30)])

    def on_mode():
        fill_combo(ui.comboBox_3, level_filter if ui.comboBox_2.currentData() == "file" else audit_filter)
        load()

    def load():
        uid, days = ui.comboBox.currentData(), ui.comboBox_4.currentData()
        if ui.comboBox_2.currentData() == "file":
            data = app_logging.read_log(limit=1000, level=ui.comboBox_3.currentData(), days=days)
            fill_table(ui.tableView, ["Время", "Уровень", "Источник", "Сообщение"], list(enumerate(data)))
        elif ui.comboBox_2.currentData() == "sessions":
            fill_table(ui.tableView, ["Начало", "Пользователь", "Устройство", "IP", "Активность", "Отозвана"],
                       repo.session_rows(uid, days))
        else:
            fill_table(ui.tableView, ["Время", "Пользователь", "Действие", "Объект"],
                       repo.audit_rows(uid, ui.comboBox_3.currentData(), days))

    def reset():
        for c in (ui.comboBox, ui.comboBox_2, ui.comboBox_3, ui.comboBox_4):
            c.setCurrentIndex(0)
        load()

    ui.pushButton_7.clicked.connect(slot(win, load))
    ui.pushButton_8.clicked.connect(slot(win, reset))
    ui.comboBox_2.currentIndexChanged.connect(slot(win, on_mode))
    run(win, load)


def setup_admin_api(nav, win):
    ui, actor = win.ui, nav.user["id"]
    ui.lineEdit_3.setEchoMode(QLineEdit.EchoMode.Password)
    fill_combo(ui.comboBox_2, [("1 день", "1"), ("7 дней", "7"), ("30 дней", "30")])
    s = repo.get_settings()
    ui.lineEdit_2.setText(s.get("api_url", ""))
    ui.lineEdit_3.setText(s.get("api_key", ""))
    ui.lineEdit_4.setText(s.get("api_timeout", ""))
    ui.lineEdit_5.setText(s.get("api_retries", ""))
    ui.lineEdit_check.setText(s.get("check_api_url") or repo.CHECK_URL_DEFAULT)
    ui.comboBox_2.setCurrentIndex(max(ui.comboBox_2.findData(s.get("cache_ttl_days", "7")), 0))
    ui.label_5.hide()
    ui.comboBox_3.hide()

    def show_cache():
        n, size = repo.cache_info()
        ui.label_8.setText(f"{n} {i18n.translate('записей')}, {i18n.fmt_num(size / 1024)} {i18n.translate('КБ')}")

    def form_values():
        url, timeout, retries = ui.lineEdit_2.text().strip(), ui.lineEdit_4.text().strip(), ui.lineEdit_5.text().strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError("Адрес API должен начинаться с http:// или https://")
        if not timeout.isdigit() or not 1 <= int(timeout) <= 120:
            raise ValueError("Таймаут: целое число секунд от 1 до 120.")
        if not retries.isdigit() or not 0 <= int(retries) <= 10:
            raise ValueError("Повторов: целое число от 0 до 10.")
        check_url = ui.lineEdit_check.text().strip() or repo.CHECK_URL_DEFAULT
        if not check_url.lower().startswith(("http://", "https://")):
            raise ValueError("Адрес API проверки текста должен начинаться с http:// или https://")
        return {"check_api_url": check_url, "check_language": s.get("check_language") or "en-US",
                "api_url": url, "api_key": ui.lineEdit_3.text().strip(), "api_timeout": timeout, "api_retries": retries,
                "cache_ttl_days": ui.comboBox_2.currentData()}

    def save():
        repo.save_settings(actor, form_values())
        info(win, "Настройки сохранены.")

    def check():
        v = form_values()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ok, msg = api_client.check_connection(v["api_url"], v["api_key"], int(v["api_timeout"]))
        finally:
            QApplication.restoreOverrideCursor()
        (info if ok else lambda w, t: QMessageBox.warning(w, "Проверка подключения", t))(win, msg)

    def refresh():
        v = form_values()
        repo.save_settings(actor, v)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ok, fail = api_client.refresh_cache(actor, v)
        finally:
            QApplication.restoreOverrideCursor()
        show_cache()
        info(win, f"Кеш обновлён: {ok} слов" + (f", не удалось получить: {fail}." if fail else "."))

    def clear():
        if confirm(win, "Очистить весь кеш API?"):
            repo.clear_cache(actor)
            show_cache()

    ui.pushButton_save.clicked.connect(slot(win, save))
    ui.pushButton_14.clicked.connect(slot(win, check))
    ui.pushButton_13.clicked.connect(slot(win, refresh))
    ui.pushButton_12.clicked.connect(slot(win, clear))
    run(win, show_cache)


def setup_admin_copies(nav, win):
    ui, actor = win.ui, nav.user["id"]
    cfg = backup.get_settings()
    ui.label_2.hide()
    ui.comboBox.hide()
    fill_combo(ui.comboBox_2, [(str(n), n) for n in (3, 5, 10, 20)], selected=cfg["keep"])
    ui.lineEdit.setText(cfg["dir"])

    def load():
        fill_table(ui.tableView, ["Дата", "Тип", "Размер", "Статус", "Проверка восстановления", "Файл"], backup.list_backups())

    def save_keep():
        backup.set_setting(actor, "backup_keep", ui.comboBox_2.currentData())

    def save_dir():
        folder = ui.lineEdit.text().strip()
        if not folder:
            raise ValueError("Укажите папку для копий.")
        backup.set_setting(actor, "backup_dir", folder)

    def browse():
        folder = QFileDialog.getExistingDirectory(win, "Папка для копий", ui.lineEdit.text())
        if folder:
            ui.lineEdit.setText(folder)
            save_dir()

    def create():
        save_dir()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            _, path, size, verified = backup.create_backup(actor, "full")
        finally:
            QApplication.restoreOverrideCursor()
        load()
        info(win, f"Копия создана ({size / 1024:.1f} КБ).\nПроверка: {'пройдена' if verified else 'НЕ пройдена'}.\n{path}")

    def create_diff():
        save_dir()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            _, path, size, verified = backup.create_backup(actor, "diff")
        finally:
            QApplication.restoreOverrideCursor()
        load()
        info(win, f"Разностная копия создана ({size / 1024:.1f} КБ).\nПроверка: {'пройдена' if verified else 'НЕ пройдена'}.\n{path}")

    def restore():
        job_id = need_selected(ui.tableView)
        path = backup.backup_path(job_id)
        if not confirm(win, "Все текущие данные будут заменены данными из выбранной копии.\n"
                            "Перед этим автоматически создастся копия текущего состояния.\nПродолжить?"):
            return
        pwd, ok = QInputDialog.getText(win, "Подтверждение", "Введите пароль администратора:", QLineEdit.EchoMode.Password)
        if not ok:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            backup.restore_backup(actor, path, pwd)
        finally:
            QApplication.restoreOverrideCursor()
        info(win, "Данные восстановлены. Войдите в приложение заново.")
        nav.logout()

    ui.comboBox_2.currentIndexChanged.connect(slot(win, save_keep))
    ui.lineEdit.editingFinished.connect(slot(win, save_dir))
    ui.pushButton_12.clicked.connect(slot(win, browse))
    ui.pushButton_7.clicked.connect(slot(win, create))
    ui.pushButton_diff.clicked.connect(slot(win, create_diff))
    ui.pushButton_11.clicked.connect(slot(win, restore))
    run(win, load)


_CHECKED = "QPushButton:checked { background-color: #9B1C1C; color: #FFFFFF; }"


def _format_buttons(win, buttons):
    group = QButtonGroup(win)
    group.setExclusive(True)
    for btn in buttons:
        btn.setCheckable(True)
        btn.setStyleSheet(btn.styleSheet() + "\n" + _CHECKED)
        group.addButton(btn)
    next(iter(buttons)).setChecked(True)
    return lambda: next(f for b, f in buttons.items() if b.isChecked())


def _save_filter(kind, fmt):
    return "ZIP (*.zip)" if kind == "all" and fmt == "csv" else files_io.FILTERS[fmt]


class _ExportWorker(QThread):
    progress = Signal(int, int)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self):
        try:
            self.done.emit(str(self._fn(lambda n, t: self.progress.emit(n, t))))
        except Exception as e:
            self.failed.emit(str(e))


_EXPORT_WORKERS = []


def _run_export(win, work, big):
    if not big:
        return work(None)
    result = {}
    loop = QEventLoop()
    dlg = QProgressDialog(i18n.translate("Экспорт данных") + "...", None, 0, 100, win)
    dlg.setWindowModality(Qt.WindowModality.WindowModal)
    dlg.setCancelButton(None)
    worker = _ExportWorker(work)
    _EXPORT_WORKERS.append(worker)
    worker.progress.connect(lambda n, t: dlg.setValue(int(n * 100 / t)) if t else None, Qt.ConnectionType.QueuedConnection)
    worker.done.connect(lambda p: (result.update(path=p), loop.quit()), Qt.ConnectionType.QueuedConnection)
    worker.failed.connect(lambda m: (result.update(error=m), loop.quit()), Qt.ConnectionType.QueuedConnection)
    dlg.show()
    worker.start()
    loop.exec()
    worker.wait()
    dlg.close()
    _EXPORT_WORKERS.remove(worker)
    if "error" in result:
        raise ValueError(result["error"])
    return result["path"]


def _do_export(nav, win, kind, fmt, path, uid=None):
    snap = nav.table_snapshot
    if kind in ("view", "selection"):
        if not any(perm.can(e, "export") for e in perm.ENTITIES):
            raise perm.PermissionDenied("Недостаточно прав: экспорт вам недоступен.")
        if not snap:
            raise ValueError("Нет таблицы для экспорта: откройте экспорт с экрана, где есть таблица.")
        headers = snap["headers"]
        data = snap["rows"] if kind == "view" else snap["selected"]
        if not data:
            raise ValueError("Нет данных для экспорта." if kind == "view" else "Выделите строки в таблице.")
        count, title = len(data), i18n.translate("Текущая таблица на экране" if kind == "view" else "Выделенные строки")
    elif kind == "all":
        sections = repo.export_all(nav.user["role"] == "admin")
        count = sum(len(sec[3]) for sec in sections)
        title = "Все данные"
    else:
        headers, data = repo.export_dataset(kind, uid)
        if not data:
            raise ValueError("Нет данных для экспорта.")
        count, title = len(data), repo.EXPORT_TITLES.get(kind, "export")
    if not path:
        path, _ = QFileDialog.getSaveFileName(win, "Сохранить как", title, _save_filter(kind, fmt))
        if not path:
            return False
    enc, delim = "utf-8-sig", ";"

    def work(progress):
        if kind == "all":
            return files_io.write_sections(path, fmt, sections)
        return files_io.write_table(path, fmt, headers, data, title, csv_encoding=enc, csv_delimiter=delim, progress=progress)

    out = _run_export(win, work, count >= 2000)
    repo.log_export(nav.user["id"], kind, fmt, count)
    extra = "\nCSV сохранён архивом: по одному файлу на таблицу." if (kind == "all" and fmt == "csv") else ""
    what = f"Таблиц: {len(sections)}, строк: {count}." if kind == "all" else f"Экспортировано строк: {count}."
    info(win, f"{what}\n{out}{extra}")
    return True


def _import_file(nav, win, path=None):
    if not any(perm.can(e, "import") for e in perm.ENTITIES):
        raise perm.PermissionDenied("Недостаточно прав: импорт вам недоступен.")
    return import_wizard.run(nav, win, path or None)


_IMPORT_FILTER = "Таблицы (*.csv *.json *.xlsx *.zip);;Все файлы (*)"


def _with_view_kinds(nav, items):
    snap = nav.table_snapshot
    if snap and snap.get("rows"):
        return [("Текущая таблица на экране", "view"), ("Выделенные строки", "selection")] + items
    return items


def setup_export_dialog(nav, win):
    ui = win.ui
    origin = nav.dialog_origin
    admin = hasattr(ui, "comboBox_2")
    if admin:
        fill_combo(ui.comboBox_2, _with_view_kinds(nav, [("Пользователи", "users"), ("Результаты", "results"), ("Журнал аудита", "audit"),
                                   ("Правила", "rules"), ("Категории правил", "categories"), ("Слова", "words"),
                                   ("Связи правил и слов", "rule_words"), ("Упражнения", "exercises"),
                                   ("Журнал приложения", "applog"), ("Все данные", "all")]),
                   selected={"admin_edit_user": "users", "admin_results": "results", "admin_logs": "audit",
                             "admin_rule": "rules"}.get(origin))
    user_kind = "attempts" if origin == "user_progress" else "history"
    get_fmt = _format_buttons(win, {ui.pushButton_9: "csv", ui.pushButton_10: "pdf",
                                    ui.pushButton_11: "json", ui.pushButton_12: "xlsx"})

    def current_kind():
        return ui.comboBox_2.currentData() if admin else user_kind

    def browse():
        path, _ = QFileDialog.getSaveFileName(win, "Сохранить как", "", _save_filter(current_kind(), get_fmt()))
        if path:
            ui.lineEdit_2.setText(path)

    def export():
        if _do_export(nav, win, current_kind(), get_fmt(), ui.lineEdit_2.text().strip(), uid=nav.user["id"]):
            win.close()

    def choose_import():
        path, _ = QFileDialog.getOpenFileName(win, "Выберите файл для импорта", "", _IMPORT_FILTER)
        if path:
            ui.lineEdit_imp.setText(path)

    ui.pushButton_19.clicked.connect(slot(win, browse))
    ui.pushButton_13.clicked.connect(slot(win, export))
    if hasattr(ui, "pushButton_imp"):
        ui.pushButton_imp_choose.clicked.connect(slot(win, choose_import))
        ui.pushButton_imp.clicked.connect(slot(win, lambda: _import_file(nav, win, ui.lineEdit_imp.text().strip())))


def setup_prepod_import(nav, win):
    ui = win.ui
    fill_combo(ui.comboBox, [("CSV", "csv"), ("JSON", "json"), ("Excel", "xlsx")])
    fill_combo(ui.comboBox_2, _with_view_kinds(nav, [("Правила", "rules"), ("Категории правил", "categories"), ("Слова", "words"),
                               ("Связи правил и слов", "rule_words"), ("Упражнения", "exercises"),
                               ("Результаты", "results"), ("Все данные", "all")]))
    get_fmt = _format_buttons(win, {ui.pushButton_9: "csv", ui.pushButton_10: "pdf",
                                    ui.pushButton_11: "json", ui.pushButton_12: "xlsx"})

    def choose_file():
        path, _ = QFileDialog.getOpenFileName(win, "Выберите файл для импорта", "", _IMPORT_FILTER)
        if path:
            ui.lineEdit.setText(path)
            fmt = files_io.format_by_ext(path)
            if fmt:
                ui.comboBox.setCurrentIndex(max(ui.comboBox.findData(fmt), 0))

    def do_import():
        _import_file(nav, win, ui.lineEdit.text().strip())

    def export():
        _do_export(nav, win, ui.comboBox_2.currentData(), get_fmt(), ui.lineEdit_2.text().strip())

    ui.pushButton_7.clicked.connect(slot(win, choose_file))
    ui.pushButton_8.clicked.connect(slot(win, do_import))
    ui.pushButton_13.clicked.connect(slot(win, export))


SETUP = {
    "user_main": setup_user_main,
    "user_history": setup_user_history,
    "user_progress": setup_user_progress,
    "user_exercise": setup_user_exercise,
    "prepod_results": setup_results,
    "admin_results": setup_results,
    "prepod_rule": setup_rules,
    "admin_rule": setup_rules,
    "prepod_exercise": setup_exercises,
    "prepod_trash": setup_trash,
    "admin_trash_rule": setup_trash,
    "admin_trash_users": setup_trash,
    "admin_main": setup_admin_main,
    "admin_edit_user": setup_admin_users,
    "admin_logs": setup_admin_logs,
    "admin_api": setup_admin_api,
    "admin_copies": setup_admin_copies,
    "user_export": setup_export_dialog,
    "admin_export": setup_export_dialog,
    "prepod_import": setup_prepod_import,
}



def setup(nav, win, key):
    fn = SETUP.get(key)
    if fn is None or nav.user is None:
        return
    win.screen_key = key
    run(win, lambda: fn(nav, win))
