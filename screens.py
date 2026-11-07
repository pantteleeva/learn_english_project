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


import dialogs
import table_tools
import charts
import error_dialog
import toast
import repo

log = app_logging.get("screens")
from repo import ERROR_TYPE_RU
from db import ROLES
from security import validate_password_strength


_TTS_WORKERS = []


class _TtsWorker(QThread):
    """Получает озвучку в отдельном потоке, чтобы окно не зависало на время запроса."""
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
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


def slot(win, fn):
    """Оборачивает обработчик: любая ошибка БД показывается окном, а не роняет приложение."""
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
        except Exception as e:  # noqa: BLE001
            log.exception("Ошибка в обработчике действия")
            toast.JOURNAL.appendleft((datetime.now(), "error", f"{type(e).__name__}: {e}"))
            error_dialog.show_error(win, e)
    return inner


def run(win, fn):
    slot(win, fn)()


def fill_table(view, headers, data):
    """data: список (id, (значения...)). Сортировка: клик по заголовку, Ctrl+клик добавляет столбец в сортировку."""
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
    table_tools.enhance(view, headers)  # перенос и ширина столбцов, мультисортировка, закрепление, контекстное меню


def selected_ids_all(view):
    """Идентификаторы всех выделенных строк (таблицы допускают выделение нескольких строк)."""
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
    """items: [(подпись, значение)]"""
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
    """Короткие сообщения об успехе - всплывающее уведомление, длинные (отчёты) - обычное окно."""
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
    # аккаунт создастся только после ввода кода, который придёт на указанный email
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
        """Подчёркивает найденные ошибки прямо в тексте."""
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

    

    
    #озвучка введённого текста 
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


def setup_user_progress(nav, win):
    ui, uid = win.ui, nav.user["id"]

    def load():
        att, ok, errs, checks = repo.progress(uid)
        ui.label_7.setText(str(att))
        ui.label_8.setText(str(errs))
        ui.label_9.setText(f"{round(ok * 100 / att)}%" if att else "—")
        ui.label_10.setText(str(checks))
        fill_table(ui.tableView, ["Дата", "Тип", "Задание", "Ваш ответ", "Результат"], repo.recent_attempts(uid))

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



