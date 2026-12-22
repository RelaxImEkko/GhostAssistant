import ctypes
import sys
import time

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox

from .audio import Loopback, outputs
from .buffer import MIN_RMS
from .engines import LOCAL
from .hotkeys import Hotkeys
from .questions import Dialogue, question_parts
from .segments import Segmenter
from .session import Session, Transcriber
from .ui import icon, INK
from .window import Window

DEFAULT_NOTE = "Микрофон выключен  ·  Обработка на компьютере"
AUTO_NOTE = "Если вопрос пропущен, нажмите «Ответить по звуку»."
MANUAL_NOTE = "После вопроса нажмите «Ответить по звуку». В памяти последние 10 секунд."
ANSWER_PAUSE = 1.0  # From last voice frame, including VAD and transcription time.


class Assistant(Window):
    def __init__(self):
        super().__init__()
        self.audio = None
        self.live = self.testing = self.loaded = self.busy = False
        self.closing = False
        self.ident = 0
        self.automatic_request = False
        self.recognizing = None
        self.waiting = None
        self.dialogue = Dialogue()
        self.segments = Segmenter()
        self.worker = Session()
        self.transcriber = Transcriber(self.worker)
        self.transcriber.result.connect(self.heard)
        self.worker.status.connect(self.status.setText)
        self.worker.ready.connect(self.on_ready)
        self.worker.failed.connect(self.on_failed)
        self.worker.update.connect(self.received)
        self.hotkeys = Hotkeys(self, (self.by_audio, self.toggle, self.abort))
        self.keys.clicked.connect(self.configure)
        self.pin.clicked.connect(self.set_pinned)
        self.listen.clicked.connect(self.toggle)
        self.auto.toggled.connect(self.change_auto)
        self.stop.clicked.connect(self.reset)
        self.demo.clicked.connect(self.example)
        self.cancel.clicked.connect(self.abort)
        self.ask.clicked.connect(self.by_audio)
        self.manual.clicked.connect(self.by_text)
        self.copy.clicked.connect(self.copy_answer)
        self.refresh.clicked.connect(self.scan)
        self.devices.currentIndexChanged.connect(self.device_changed)
        self.question.textChanged.connect(self.question_changed)
        self.question.submitted.connect(self.by_text)
        QShortcut(QKeySequence("Escape"), self, activated=self.abort)
        self.poll = QTimer(self, interval=50)
        self.poll.timeout.connect(self.tick)
        # A keypress on the final syllable may precede the last WASAPI packets.
        self.tail = QTimer(self, interval=220, singleShot=True)
        self.tail.timeout.connect(self.finish_audio)
        self.scan()
        self.update_keys()
        self.transcriber.start()
        self.worker.start()

    def nativeEvent(self, event_type, message):
        if hasattr(self, "hotkeys") and self.hotkeys.dispatch(message):
            return True, 0
        return super().nativeEvent(event_type, message)

    def configure(self):
        self.hotkeys.configure()
        self.update_keys()

    def set_pinned(self, pinned):
        # Preserve the HWND holding RegisterHotKey registrations.
        ok = ctypes.windll.user32.SetWindowPos(
            ctypes.c_void_p(int(self.winId())), ctypes.c_void_p(-1 if pinned else -2),
            0, 0, 0, 0, 0x0013)  # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        if not ok:
            self.pin.setChecked(not pinned)
            self.note.setText("Не удалось изменить закрепление окна.")

    def update_keys(self):
        answer, pause, cancel = self.hotkeys.names
        self.ask.setText("Ответить по звуку    " + answer)
        self.listen.setToolTip("Слушать / пауза   " + pause)
        self.cancel.setToolTip("Отменить запрос   " + cancel)
        self.keys.setToolTip(f"Ответить по звуку   {answer}\nСлушать / пауза   {pause}\nОтмена   {cancel}")
        if self.hotkeys.conflict:
            self.note.setText("Часть клавиш занята. Проверьте замены в меню клавиатуры.")

    def scan(self):
        previous = self.devices.currentText()
        self.device_changed()
        self.devices.blockSignals(True)
        self.devices.clear()
        try:
            if self.audio:
                self.audio.close()
            self.audio = Loopback()
            for device in outputs(self.audio.api):
                self.devices.addItem(icon("headset"), device.name, device)
            if previous:
                self.devices.setCurrentText(previous)
        except (OSError, ValueError, LookupError):
            self.devices.clear()
        finally:
            self.devices.blockSignals(False)
        self.devices.setPlaceholderText("Выход звука не найден")
        if not self.devices.count():
            self.note.setText("Подключите наушники и обновите список. Ввод текста доступен.")
        self.enable_actions()

    def device_changed(self):
        self.devices.setToolTip(self.devices.currentText())
        if self.live:
            self.pause()
            self.note.setText("Устройство изменилось. Нажмите «Слушать» для нового захвата.")
        else:
            self.note.setText(DEFAULT_NOTE)
        self.enable_actions()

    def question_changed(self):
        count = len(question_parts(self.question.toPlainText()))
        self.question_title.setText(f"Вопросы · {count}" if count > 1 else "Вопрос")
        self.question.setFixedHeight(min(140, max(87, 30 + 22 * count)))
        self.enable_actions()

    def enable_actions(self):
        device = self.devices.currentData()
        self.listen.setEnabled(bool(device) and not self.testing and self.loaded)
        self.stop.setEnabled(self.live or self.busy or bool(self.question.toPlainText() or self.reply.toPlainText()))
        self.cancel.setEnabled(self.busy or self.testing or self.recognizing is not None or self.waiting is not None)
        self.auto.setEnabled(not self.testing)
        self.recognizer.setEnabled(self.loaded and not self.testing and self.worker.russian is not None)
        self.demo.setEnabled(self.loaded and not self.live and not self.busy and
                             device is not None and device.playback is not None)
        self.ask.setEnabled(self.live and self.loaded and not self.testing)
        self.manual.setEnabled(self.loaded and not self.testing and bool(self.question.toPlainText().strip()))
        self.copy.setEnabled(bool(self.reply.toPlainText()))

    def on_ready(self):
        self.loaded = True
        if self.worker.russian is None:
            self.recognizer.setCurrentIndex(1)
            self.note.setText("GigaAM недоступна. Включено распознавание Whisper.")
        self.status.setText("●  Модели готовы")
        self.enable_actions()

    def on_failed(self, error):
        if self.live:
            self.pause()
        self.loaded = self.busy = False
        self.status.setText("Модели недоступны")
        self.note.setText(error)
        self.enable_actions()

    def toggle(self):
        if not self.listen.isEnabled():
            return
        if self.live:
            self.pause()
            return
        try:
            self.audio.start(self.devices.currentData())
        except (ValueError, OSError):
            self.disconnected()
            return
        self.live = True
        self.mode.setText("Слушаю")
        self.reply.setPlaceholderText("Здесь появится ответ на вопросы собеседника.")
        self.listen.setText("Пауза")
        self.listen.setIcon(icon("pause", INK))
        self.listening_hint()
        self.enable_actions()
        self.poll.start()

    def listening_hint(self):
        if self.auto.isChecked():
            self.question.setPlaceholderText("Слушаю. Вопрос собеседника появится здесь автоматически.")
            self.note.setText(AUTO_NOTE)
        else:
            self.question.setPlaceholderText("После вопроса нажмите «Ответить по звуку».")
            self.note.setText(MANUAL_NOTE)

    def discard_speech(self):
        self.transcriber.clear()
        self.recognizing = None
        if self.waiting is not None:
            self.waiting = None
            self.timing.clear()
        self.segments.reset()
        if self.audio:
            self.audio.buffer.drain()
        if self.live and not self.testing:
            self.mode.setText("Слушаю")
        self.enable_actions()

    def change_auto(self, enabled):
        self.auto.setIcon(icon("check" if enabled else "minus"))
        self.auto.setText("Автоответ" if enabled else "Автоответ выкл.")
        if self.busy and self.automatic_request:
            self.abort()
        self.discard_speech()
        self.dialogue.clear()
        if self.live:
            self.listening_hint()
        else:
            self.note.setText(DEFAULT_NOTE if enabled else "Автоответ выключен. Для запроса используйте кнопку или клавиши.")

    def pause(self):
        if self.tail.isActive() or (self.busy and self.automatic_request):
            self.abort()
        self.poll.stop()
        self.live = self.testing = False
        try:
            if self.audio:
                self.audio.stop()
        except OSError:
            pass
        self.discard_speech()
        self.dialogue.clear()
        self.meter.samples.clear()
        self.meter.update()
        self.mode.setText("Пауза")
        self.question.setPlaceholderText("Нажмите «Слушать» или введите вопрос здесь…")
        self.reply.setPlaceholderText("Здесь появится ответ. Для проверки нажмите «Пробный вопрос».")
        self.listen.setText("Слушать")
        self.listen.setIcon(icon("play", INK))
        self.note.setText("Захват на паузе. Буфер очищен.")
        self.enable_actions()

    def disconnected(self):
        self.pause()
        self.mode.setText("Нет связи")
        self.note.setText("Выход недоступен. Обновите список устройств и выберите наушники.")

    def example(self):
        if not self.demo.isEnabled():
            return
        self.toggle()
        if not self.live:
            return
        self.testing = True
        self.end_demo = None
        self.demo_start = time.monotonic()
        self.mode.setText("Проверка")
        self.note.setText("Играет пример. После вопроса захват остановится автоматически.")
        self.enable_actions()
        try:
            name = "00.wav" if self.recognizer.currentData() else "04.wav"
            self.audio.play_example(self.devices.currentData(), LOCAL / "audio" / name)
        except (OSError, ValueError):
            self.pause()
            self.note.setText("Не удалось воспроизвести пример. Проверьте выход и пробные записи.")

    def tick(self):
        try:
            if not self.audio.active():
                self.disconnected()
                return
            self.meter.push(self.audio.buffer.level())
            frames = self.audio.buffer.drain()
            now = time.monotonic()
            if self.testing:
                if now - self.demo_start > 10:
                    self.disconnected()
                elif not self.audio.player.is_active():
                    if self.end_demo is None:
                        self.end_demo = now + .35
                    elif now >= self.end_demo:
                        sound = self.audio.buffer.question()
                        self.pause()
                        self.send_audio(sound)
            elif self.auto.isChecked() and not self.tail.isActive():
                self.dialogue.expire(now)
                for started, stamp, audio in self.segments.feed(frames, now):
                    self.recognizing = self.transcriber.enqueue(started, stamp, audio, self.recognizer.currentData())
                    self.enable_actions()
                self.send_when_quiet(now)
                if self.segments.speaking:
                    self.mode.setText("Слышу речь")
                elif self.recognizing is not None:
                    self.mode.setText("Распознаю…")
                else:
                    self.mode.setText("Слушаю")
        except OSError:
            self.disconnected()

    def heard(self, serial, started, stamp, text, failed):
        if (self.closing or not self.live or self.testing or not self.auto.isChecked()
                or serial <= self.transcriber.discarded):
            return
        if self.recognizing == serial:
            self.recognizing = None
            self.enable_actions()
        if failed:
            self.note.setText("Не удалось распознать фразу. Попробуйте сменить режим распознавания.")
            return
        if self.question.document().isModified() and self.question.toPlainText().strip():
            self.note.setText("Вопрос редактируется. Нажмите «По тексту» или очистите поле для автоответа.")
            return
        group = self.dialogue.hear(stamp, text, started=started)
        if group is None:
            return
        if self.busy:
            self.ident = self.worker.replace()
            self.busy = False
        self.waiting = (stamp, group)
        self.question.setPlainText(group.text)
        self.reply.clear()
        self.timing.setText("Жду продолжения…")
        self.enable_actions()
        self.send_when_quiet(time.monotonic())

    def send_when_quiet(self, now):
        if self.waiting is None or self.recognizing is not None or self.segments.started is not None:
            return
        stamp, group = self.waiting
        if now - stamp < ANSWER_PAUSE:
            return
        self.waiting = None
        if self.question.toPlainText() != group.text:
            self.timing.clear()
            self.enable_actions()
            return
        self.submit(group, automatic=True)

    def by_audio(self):
        if self.ask.isEnabled():
            self.discard_speech()
            self.automatic_request = False
            if self.audio.buffer.level() >= MIN_RMS:
                self.ident = self.worker.replace()
                self.busy = True
                self.timing.setText("Дослушиваю…")
                self.tail.start()
                self.enable_actions()
            else:
                self.finish_audio()
        elif not self.testing:
            self.note.setText("Нажмите «Слушать» и дождитесь готовности моделей.")

    def finish_audio(self):
        self.tail.stop()
        if self.live:
            self.send_audio(self.audio.buffer.question())

    def send_audio(self, sound):
        if not sound:
            self.abort()
            self.note.setText("Нет недавней речи. Проверьте выход и нажмите сразу после вопроса.")
            return
        self.question.clear()
        self.submit(sound)

    def by_text(self):
        if self.manual.isEnabled():
            text = self.question.toPlainText().strip()
            if len(text) > 1600:
                self.note.setText("Сократите вопрос до 1600 символов.")
                return
            self.discard_speech()
            self.question.document().setModified(False)
            if self.live and self.auto.isChecked():
                self.dialogue.remember(time.monotonic(), text)
            self.submit(text)

    def submit(self, content, automatic=False):
        self.tail.stop()
        self.automatic_request = automatic
        self.busy = True
        self.reply.clear()
        self.started = time.monotonic()
        self.ident = self.worker.replace(content, use_russian=self.recognizer.currentData())
        self.timing.setText("Распознаю…" if isinstance(content, bytes) else "Готовлю ответ…")
        self.note.setText("Уточнения добавятся к текущему вопросу." if automatic else "Повторный запрос заменит текущий.")
        self.enable_actions()

    def received(self, ident, kind, value):
        if self.closing or self.ident != ident or not self.busy:
            return
        if kind == "question":
            self.question.setPlainText(value)
            if self.live and self.auto.isChecked():
                self.dialogue.remember(time.monotonic(), value)
            self.timing.setText("Готовлю ответ…")
        elif kind == "piece":
            if self.reply.document().isEmpty():
                self.timing.setText("Печатаю…")
                self.copy.setEnabled(True)
            cursor = self.reply.textCursor()
            cursor.movePosition(QTextCursor.End)
            cursor.insertText(value)
        else:
            self.busy = False
            self.timing.setText(f"{time.monotonic() - self.started:.1f} с".replace(".", ",") if kind == "done" else "")
            if kind == "error":
                self.note.setText(value)
            elif self.live and self.auto.isChecked():
                self.note.setText(AUTO_NOTE)
            else:
                self.note.setText("Уточните вопрос в поле выше и нажмите «По тексту» для нового ответа.")
            self.enable_actions()

    def copy_answer(self):
        QApplication.clipboard().setText(self.reply.toPlainText())
        self.note.setText("Подсказка скопирована.")

    def abort(self):
        self.tail.stop()
        pending = self.recognizing is not None or self.segments.speaking or self.waiting is not None
        if pending or self.busy:
            self.dialogue.clear()
        self.discard_speech()
        if self.testing:
            self.pause()
        elif not self.busy:
            if pending:
                self.note.setText("Реплика пропущена.")
            return
        self.ident = self.worker.replace()
        self.busy = False
        self.timing.clear()
        self.reply.clear()
        self.note.setText("Запрос отменён.")
        self.enable_actions()

    def reset(self):
        self.abort()
        self.pause()
        self.mode.setText("Остановлено")
        self.timing.clear()
        self.question.clear()
        self.reply.clear()
        self.note.setText(DEFAULT_NOTE)
        self.enable_actions()

    def closeEvent(self, event):
        self.closing = True
        self.tail.stop()
        self.hotkeys.clear()
        self.transcriber.stop()
        self.worker.stop()
        self.poll.stop()
        if self.audio:
            self.audio.close()
            self.audio = None
        self.hide()
        self.transcriber.wait()
        self.worker.wait()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Реплика")
    LOCAL.mkdir(exist_ok=True)
    lock = QLockFile(str(LOCAL / "live.lock"))
    if not lock.tryLock(0):
        QMessageBox.information(None, "Реплика", "Приложение уже запущено. Откройте его на панели задач.")
        return 0
    window = Assistant()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
