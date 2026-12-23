import sys
import time
from dataclasses import replace

from PySide6.QtCore import QEvent, QLockFile, QSignalBlocker, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from .audio import Loopback, outputs
from .buffer import MIN_RMS
from .capture import Capture
from .directives import DirectRequest, direct_request
from .engines import AUDIO, LOCAL
from .hotkeys import Hotkeys, display
from .microphone import VoiceInput
from .profile import Profile, load_profile
from .profile_view import ProfileDialog
from .questions import Dialogue, QuestionGroup, code_followup, coding_task, question_parts
from .segments import Segmenter
from .selection import TaskEditor
from .session import Session, SpokenQuestion, Transcriber
from .tasks import ScreenTask
from .vision import ScreenFrame
from .ui import icon
from .window import Window

DEFAULT_NOTE = "Диалог хранится в памяти до остановки сеанса"
AUTO_NOTE = "Если вопрос пропущен, нажмите «Спросить»."
MANUAL_NOTE = "После вопроса нажмите «Спросить». В памяти последние 10 секунд."
ANSWER_PAUSE = 1.0  # From last voice frame, including VAD and transcription time.


class Assistant(Window):
    def __init__(self):
        super().__init__()
        self.audio = None
        self.live = self.testing = self.loaded = self.busy = False
        self.reviewing = self.solving = False
        self.capture = Capture(self, self.captured)
        self.closing = False
        self.ident = 0
        self.automatic_request = False
        self.recognizing = None
        self.waiting = None
        self.dialogue = Dialogue()
        self.profile = Profile()
        self.resume_button.clicked.connect(self.configure_profile)
        self.segments = Segmenter()
        self.worker = Session()
        self.worker.switch_model(self.generator.currentData())
        self.generator.currentIndexChanged.connect(self.change_generator)
        self.generator.setEnabled(False)
        self.recognizer.setEnabled(False)
        self.transcriber = Transcriber(self.worker)
        self.transcriber.result.connect(self.heard)
        self.voice = VoiceInput(self.microphones, self.mic_meter, self.mic_status, self.transcriber, self.dialogue)
        self.voice.warning.connect(self.note.setText)
        self.microphones.currentIndexChanged.connect(self.microphone_changed)
        self.worker.status.connect(self.status.setText)
        self.worker.ready.connect(self.on_ready)
        self.worker.failed.connect(self.on_failed)
        self.worker.update.connect(self.received)
        self.hotkeys = Hotkeys(self, (self.by_audio, self.toggle, self.abort, self.by_screen))
        self.screen_task.clicked.connect(self.by_screen)
        self.chat.review.connect(self.review_task)
        self.keys.clicked.connect(lambda: self.configure())
        for entry in self.settings.bindings.values():
            entry.chosen.connect(self.configure)
        self.listen.clicked.connect(self.toggle)
        self.auto.toggled.connect(self.change_auto)
        self.stop.clicked.connect(self.reset)
        self.demo.clicked.connect(self.example)
        self.cancel.clicked.connect(self.abort)
        self.ask.clicked.connect(self.by_audio)
        self.chat.copy.connect(self.copy_answer)
        self.chat.edit.connect(self.edit_question)
        self.refresh.clicked.connect(self.scan)
        self.devices.currentIndexChanged.connect(self.device_changed)
        self.question.textChanged.connect(self.question_changed)
        self.poll = QTimer(self, interval=50)
        self.poll.timeout.connect(self.tick)
        # A keypress on the final syllable may precede the last WASAPI packets.
        self.tail = QTimer(self, interval=220, singleShot=True)
        self.tail.timeout.connect(self.finish_audio)
        self.scan()
        self.update_keys()
        self.prompt_style.currentIndexChanged.connect(self.change_format)
        try:
            self.profile = load_profile()
        except (ValueError, OSError):
            self.note.setText("Сохранённый профиль не читается. Загрузите резюме заново.")
        self.show_profile_state()
        self.transcriber.start()
        self.worker.start()

    def nativeEvent(self, event_type, message):
        if hasattr(self, "hotkeys") and self.hotkeys.dispatch(message):
            return True, 0
        return super().nativeEvent(event_type, message)

    def configure(self, name=None, text=None):
        error = self.hotkeys.update(name, text)
        self.update_keys()
        if error:
            if name is not None:
                self.settings.bindings[name].value.setText("Занято" if "занят" in error or "назначено" in error else "Не принято")
                QTimer.singleShot(1400, self.restore_keys)
            self.settings.key_hint.setText(error)
        elif name is None and self.hotkeys.conflict:
            self.settings.key_hint.setText("Часть стандартных сочетаний занята в Windows. Показаны доступные замены.")
        else:
            self.settings.key_hint.setText("Нажмите на строку и введите сочетание. Esc отменяет ввод.")

    def restore_keys(self):
        for row in self.settings.bindings.values():
            if not row.recording:
                row.set_binding(row.binding)

    def change_format(self):
        self.worker.detailed = self.prompt_style.currentIndex() == 0

    def change_generator(self):
        if self.generator.isEnabled() and self.loaded:
            self.loaded = False
            self.status.setText("Загрузка модели ответов…")
            self.enable_actions()
            self.worker.switch_model(self.generator.currentData())

    def show_profile_state(self):
        loaded = bool(self.profile.resume)
        self.resume_button.setChecked(loaded)
        self.resume_button.setText("Резюме ✓" if loaded else "Резюме")

    def configure_profile(self):
        self.show_profile_state()
        count = self.dialogue.spoken_count
        editor = ProfileDialog(self.profile, self.dialogue.spoken, self)
        if editor.exec():
            if self.busy or self.waiting is not None:
                self.abort()
            self.profile = editor.profile
            if editor.edited is not None:
                self.dialogue.replace_spoken(editor.edited, count)
            self.show_profile_state()
            self.note.setText("Резюме учитывается в ответах." if self.profile.resume else "Настройки обновлены. Резюме не подключено.")
        editor.deleteLater()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "hotkeys"):
            self.refresh_shortcuts()

    def refresh_shortcuts(self):
        if self.closing or any(row.recording for row in self.settings.bindings.values()):
            return
        current = self.hotkeys.effective()
        if current != self.bindings:
            self.update_keys(current)

    def update_keys(self, current=None):
        answer, pause, cancel, screen = self.hotkeys.names
        self.set_shortcuts(current or self.hotkeys.effective())
        temporary = [k for k, text in self.bindings.items() if self.hotkeys.values[k] != text]
        for name in temporary:
            row = self.settings.bindings[name]
            row.setToolTip(f"{display(self.hotkeys.values[name])} занято другой программой. Временно действует {display(self.bindings[name])}.")
        if temporary:
            self.note.setText("Некоторые сочетания заняты. Временные замены указаны в настройках клавиш.")
        for btn, action in ((self.previous, "previous"), (self.next_page, "next")):
            btn.setToolTip(btn.accessibleName() + "   " + display(self.bindings[action]))
        self.screen_task.setToolTip(f"Снять экран и получить ответ   {display(self.bindings['screen'])}   ·   {display(screen)}")
        self.ask.setToolTip("Спросить по звуку   " + display(answer))
        self.listen.setToolTip(f"Слушать / пауза   {display(self.bindings['pause'])}   ·   {display(pause)}")
        self.cancel.setToolTip(f"Отменить запрос   {display(self.bindings['cancel'])}   ·   {display(cancel)}")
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
        if self.audio:
            try:
                self.voice.refresh(self.audio)
            except (OSError, ValueError, LookupError):
                self.note.setText("Не удалось получить список микрофонов.")
        self.devices.setPlaceholderText("Выход звука не найден")
        if not self.devices.count():
            self.note.setText("Подключите наушники и обновите список. Ввод текста доступен.")
        self.enable_actions()

    def device_changed(self):
        self.devices.setToolTip(self.devices.currentText())
        if self.live:
            self.pause()
            self.note.setText("Устройство изменилось. Нажмите ▶ для нового захвата.")
        else:
            self.note.setText(DEFAULT_NOTE)
        self.enable_actions()

    def microphone_changed(self):
        self.voice.stop(self.audio)
        self.dialogue.clear()
        if self.live and not self.testing:
            self.voice.start(self.audio)
        elif self.microphones.currentData():
            self.note.setText("Микрофон включится после нажатия ▶. Ваша речь нужна только для контекста.")
        else:
            self.note.setText(DEFAULT_NOTE)

    def question_changed(self):
        lines = self.question.document().lineCount()
        self.question.setFixedHeight(min(108, max(38, 17 + 21 * lines)))
        self.enable_actions()

    def enable_actions(self):
        device = self.devices.currentData()
        self.listen.setEnabled(bool(device) and not self.testing and self.loaded)
        self.stop.setEnabled(self.live or self.busy or bool(self.question.toPlainText() or self.chat.items))
        self.cancel.setEnabled(self.busy or self.testing or self.recognizing is not None or self.waiting is not None)
        self.auto.setEnabled(not self.testing)
        self.microphones.setEnabled(not self.testing and self.microphones.count() > 1)
        self.recognizer.setEnabled(self.loaded and not self.testing and self.worker.russian is not None)
        self.generator.setEnabled(self.loaded and not (self.live or self.testing or self.busy or self.reviewing))
        if not self.loaded:
            hint = self.status.text()
        elif self.live:
            hint = "Поставьте захват на паузу, чтобы сменить модель."
        elif self.busy or self.reviewing:
            hint = "Сменить модель можно после завершения запроса."
        elif self.generator.count() == 1:
            hint = "Установлена одна модель. Дополнительные модели можно положить в папку models рядом с EXE."
        else:
            hint = "При смене модели история и профиль сохраняются."
        self.settings.model_hint.setText(self.worker.model_warning or hint)
        self.demo.setEnabled(self.loaded and not self.live and not self.busy and
                             device is not None and device.playback is not None)
        self.screen_task.setEnabled(self.loaded and not self.testing and not self.reviewing and not self.solving)
        self.ask.setEnabled(self.live and self.loaded and not self.testing and not self.reviewing)
        self.cancel.setVisible(self.cancel.isEnabled())
        self.chat.streaming(self.busy and not self.tail.isActive())
        self.mode.setVisible(self.live)
        self.timing.setVisible(self.busy or self.waiting is not None)
        self.chat.hint.setText("Слушаю звук из наушников" if self.live else
                               "Нажмите ▶ для захвата звука или введите вопрос сверху")

    def on_ready(self):
        self.loaded = True
        if self.worker.active_model:
            with QSignalBlocker(self.generator):
                self.generator.setCurrentIndex(self.generator.findData(self.worker.active_model))
            self.quick.prefs.setValue("generator", self.worker.active_model)
        if self.worker.russian is None:
            with QSignalBlocker(self.recognizer):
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

    def toggle(self, *, demo=False):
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
        self.listen.setAccessibleName("Приостановить захват звука")
        self.listen.setIcon(icon("pause", "#f7f8ff"))
        self.listening_hint()
        if not demo:
            self.voice.start(self.audio)
        self.enable_actions()
        self.poll.start()

    def listening_hint(self):
        self.note.setText(AUTO_NOTE if self.auto.isChecked() else MANUAL_NOTE)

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
        self.voice.stop(self.audio)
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
        self.listen.setAccessibleName("Начать захват звука")
        self.listen.setIcon(icon("play", "#f7f8ff"))
        self.note.setText("Захват на паузе. Буфер очищен.")
        self.enable_actions()

    def disconnected(self):
        self.pause()
        self.mode.setText("Нет связи")
        self.note.setText("Выход недоступен. Обновите список устройств и выберите наушники.")

    def example(self):
        if not self.demo.isEnabled():
            return
        self.toggle(demo=True)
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
            self.audio.play_example(self.devices.currentData(), AUDIO / name)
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
            self.dialogue.expire(now)
            self.voice.poll(self.audio, now, self.recognizer.currentData())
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
            elif self.auto.isChecked() and not (self.tail.isActive() or self.reviewing or self.solving):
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
        if self.reviewing or self.solving:
            return
        if failed:
            self.note.setText("Не удалось распознать фразу. Попробуйте сменить режим распознавания.")
            return
        if self.question.toPlainText().strip():
            self.note.setText("Черновик открыт. Отправьте его или очистите для автоответа.")
            return
        previous = self.dialogue.series
        group = self.dialogue.hear(stamp, text, started=started)
        if group is None:
            return
        unfinished = self.waiting is not None or (self.busy and self.automatic_request)
        if self.busy:
            self.ident = self.worker.replace()
            self.busy = False
        self.waiting = (stamp, group)
        extend = (unfinished and previous is not None and len(group.parts) > len(previous.parts)
                  and group.parts[:len(previous.parts)] == previous.parts and self.chat.question == previous.text)
        self.chat.begin(group.text, extend=extend)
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
        if self.question.toPlainText().strip():
            self.timing.clear()
            self.enable_actions()
            return
        self.submit(group, automatic=True, since=stamp)

    def by_screen(self):
        if not self.screen_task.isEnabled() or QApplication.activeModalWidget():
            return
        self.dismiss()
        self.abort()
        self.reviewing = True
        self.enable_actions()
        self.capture.start(self.monitor.currentData())

    def captured(self, image):
        if self.closing:
            return
        self.reviewing = False
        if image is None or image.isNull():
            self.note.setText("Снимок отменён." if image is None else "Не удалось получить снимок экрана.")
            self.enable_actions()
            return
        self.discard_speech()
        self.dialogue.clear()
        title = ScreenTask("Скриншот экрана", automatic=True)
        self.chat.begin(title.text, task=title)
        self.submit(ScreenFrame(image))

    def review_task(self, task):
        if task.automatic or not self.screen_task.isEnabled():
            return
        self.abort()
        self.reviewing = True
        self.enable_actions()
        editor = TaskEditor(None, self, task=task)
        result = editor.exec()
        self.reviewing = False
        editor.deleteLater()
        self.enable_actions()
        if self.closing:
            return
        if result == TaskEditor.RETAKE:
            QTimer.singleShot(0, self.by_screen)
        elif editor.task:
            self.solve_task(editor.task)

    def solve_task(self, task):
        self.discard_speech()
        self.dialogue.clear()
        self.chat.begin(task.text, task=task)
        self.submit(task)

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
            self.note.setText("Дождитесь готовности моделей и нажмите ▶.")

    def finish_audio(self):
        self.tail.stop()
        if self.live:
            self.send_audio(self.audio.buffer.question())

    def send_audio(self, sound):
        if not sound:
            self.abort()
            self.note.setText("Нет недавней речи. Проверьте выход и нажмите сразу после вопроса.")
            return
        context = self.dialogue.background(True) if self.voice.active else ""
        previous = self.dialogue.series
        task = previous.text if previous and coding_task(previous.text) else ""
        self.submit(SpokenQuestion(sound, context, task) if context or task else sound)

    def by_text(self):
        if self.loaded and not self.testing and not self.reviewing and self.question.toPlainText().strip():
            text = self.question.toPlainText().strip()
            if len(text) > 1600:
                self.note.setText("Сократите запрос до 1600 символов.")
                return
            self.discard_speech()
            self.question.clear()
            request = direct_request(text, self.chat.selected_answer)
            if code_followup(text) and self.chat.index >= 0:
                previous = self.chat.pages[self.chat.index][0].source
                if coding_task(previous):
                    request = DirectRequest(previous + "\n\nУточнение\n" + text)
            self.chat.begin(text)
            if request:
                if self.live and coding_task(request.text):
                    self.dialogue.remember(time.monotonic(), request.text, QuestionGroup((request.text,)))
                self.submit(request)
                return
            context = self.dialogue.background(True) if self.voice.active else ""
            if self.live:
                self.dialogue.remember(time.monotonic(), text)
            self.submit(QuestionGroup(question_parts(text), context) if context else text)

    def submit(self, content, automatic=False, since=None):
        self.tail.stop()
        self.automatic_request = automatic
        self.busy = True
        self.started = time.monotonic() if since is None else since
        self.solving = isinstance(content, (ScreenTask, ScreenFrame, DirectRequest))
        base = self.profile if self.knowledge.isChecked() else Profile()
        profile = Profile() if self.solving else replace(base, spoken=tuple(self.dialogue.spoken))
        self.ident = self.worker.replace(content, use_russian=self.recognizer.currentData(), profile=profile)
        self.timing.setText("Распознаю…" if isinstance(content, (bytes, SpokenQuestion)) else "Готовлю ответ…")
        self.note.setText("Уточнения добавятся к текущему вопросу." if automatic else "Повторный запрос заменит текущий.")
        if isinstance(content, DirectRequest):
            self.timing.setText("Выполняю…")
            self.note.setText("Автоответы продолжатся после выполнения запроса.")
        elif self.solving:
            self.timing.setText("Анализирую…")
            self.note.setText("Разбираю экран локально. Автоответы продолжатся после решения.")
        self.enable_actions()

    def received(self, ident, kind, value):
        if self.closing or self.ident != ident or not self.busy:
            return
        if kind == "question":
            self.chat.begin(value)
            self.chat.streaming(True)
            if self.live:
                self.dialogue.remember(time.monotonic(), value)
            self.timing.setText("Готовлю ответ…")
        elif kind == "retry":
            self.chat.retry()
            self.timing.setText("Проверяю код…")
        elif kind == "revise":
            self.chat.revise(value)
        elif kind == "piece":
            if not self.chat.answer:
                self.timing.setText("Печатаю…")
            self.chat.append(value)
        else:
            self.busy = False
            was_task = self.solving
            self.solving = False
            if kind == "done":
                self.chat.finish_task()
            elapsed = time.monotonic() - self.started
            duration = "< 0,1 с" if elapsed < .1 else f"{elapsed:.1f} с".replace(".", ",")
            self.timing.setText(duration if kind == "done" else "")
            if kind == "error":
                self.note.setText(value)
            elif was_task:
                self.note.clear()
                self.note.hide()
            elif self.live and self.auto.isChecked():
                self.note.setText(AUTO_NOTE)
            else:
                self.note.setText("Чтобы поправить вопрос, нажмите карандаш внизу.")
            self.enable_actions()

    def edit_question(self, text):
        if self.question.toPlainText().strip():
            self.note.setText("Сначала отправьте или очистите черновик.")
            return
        self.question.setPlainText(text)
        self.question.setFocus()
        send = display(self.bindings["submit"])
        self.note.setText(f"Исправьте вопрос и нажмите {send}. Ответ появится в конце диалога.")

    def copy_answer(self, text):
        QApplication.clipboard().setText(text)
        self.note.setText("Подсказка скопирована.")

    def abort(self):
        if self.capture.pending:
            self.capture.cancel()
            return
        self.solving = False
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
        self.note.setText("Запрос отменён.")
        self.enable_actions()

    def reset(self):
        self.abort()
        self.pause()
        self.dialogue.spoken.clear()
        self.mode.setText("Остановлено")
        self.timing.clear()
        self.question.clear()
        self.chat.clear()
        self.note.setText(DEFAULT_NOTE)
        self.enable_actions()

    def closeEvent(self, event):
        self.closing = True
        if self.capture.pending:
            self.capture.cancel()
        self.tail.stop()
        self.hotkeys.clear()
        self.voice.stop(self.audio)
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
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Реплика")
    LOCAL.mkdir(exist_ok=True, parents=True)
    lock = QLockFile(str(LOCAL / "live.lock"))
    if not lock.tryLock(0):
        QMessageBox.information(None, "Реплика", "Приложение уже запущено. Откройте его на панели задач.")
        return 0
    window = Assistant()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
