"""Optional microphone capture. No pathway from this source to question submission."""
from PySide6.QtCore import QObject, Signal

from .audio import microphones
from .segments import Segmenter
from .ui import icon


class VoiceInput(QObject):
    warning = Signal(str)

    def __init__(self, selector, meter, status, transcriber, dialogue):
        super().__init__(selector)
        self.selector = selector
        self.meter = meter
        self.status = status
        self.transcriber = transcriber
        self.dialogue = dialogue
        self.detector = Segmenter()
        self.active = False
        self.last = None
        self.transcriber.own_result.connect(self.heard)

    def refresh(self, audio):
        self.selector.blockSignals(True)
        try:
            self.selector.clear()
            self.selector.addItem(icon("micOff"), "Микрофон выключен", None)
            for device in microphones(audio.api):
                self.selector.addItem(icon("mic"), device.name, device)
        finally:
            self.selector.blockSignals(False)
            self.selector.setToolTip("Выберите микрофон для контекста. Ваша речь не запускает подсказки.")
            self.status.setText("Выкл.")

    def start(self, audio):
        device = self.selector.currentData()
        if not device:
            return
        try:
            audio.start_mic(device)
        except (ValueError, OSError):
            self.unavailable(audio)
            return
        self.active = True
        self.status.setText("●  Слушаю вас")

    def stop(self, audio):
        self.active = False
        self.transcriber.clear_mic()
        self.detector.reset()
        self.last = None
        if audio:
            try:
                audio.stop_mic()
            except OSError:
                pass
        self.meter.samples.clear()
        self.meter.update()
        self.status.setText("На паузе" if self.selector.currentData() else "Выкл.")

    def unavailable(self, audio):
        self.stop(audio)
        self.dialogue.clear()
        self.selector.blockSignals(True)
        self.selector.setCurrentIndex(0)
        self.selector.blockSignals(False)
        self.status.setText("Нет связи")
        self.warning.emit("Микрофон недоступен. Продолжаю слушать наушники.")

    def poll(self, audio, now, speech_mode=True):
        if not self.active:
            return
        try:
            if not audio.mic_active():
                self.unavailable(audio)
                return
        except OSError:
            self.unavailable(audio)
            return
        self.meter.push(audio.mic_buffer.level())
        for started, stamp, sound in self.detector.feed(audio.mic_buffer.drain(), now):
            self.transcriber.enqueue(started, stamp, sound, speech_mode, microphone=True)
        if self.detector.speaking:
            self.status.setText("●  Вы говорите")
        elif self.last is not None and now - self.last < 3:
            self.status.setText("✓  Учтено")
        else:
            self.status.setText("●  Слушаю вас")

    def heard(self, serial, stamp, text, failed):
        if not self.active or serial <= max(self.transcriber.discarded, self.transcriber.mic_discarded):
            return
        if failed:
            self.warning.emit("Не удалось распознать речь с микрофона.")
        elif text.strip():
            self.dialogue.hear(stamp, text, microphone=True)
            self.last = stamp
