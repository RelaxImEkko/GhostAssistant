import ctypes
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from app.audio import Output
from app.buffer import RecentAudio
from app.hotkeys import Hotkeys, WM_HOTKEY
from app.main import Assistant
from app.session import Session
from bench.auto import frames
from bench.prepare import audio_path


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch.object(Session, "start"))
        self.enterContext(patch("app.main.Loopback"))
        self.enterContext(patch("app.main.outputs", return_value=[
            Output("Наушники", 20, 1, 2, 48000), Output("Колонки", 21, 2, 2, 96000)]))
        self.w = Assistant()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.w.on_ready()
        self.w.audio.buffer.level.return_value = 0
        # Match the live timer's clock even when an event loop tick lands mid-test.
        self.start_time = time.monotonic() - 10
        self.addCleanup(self.w.close)

    def hotkey(self, ident):
        handle = ctypes.c_void_p(int(self.w.winId()))
        self.assertIn(ident, self.w.hotkeys.bound)
        self.assertTrue(ctypes.windll.user32.PostMessageW(handle, WM_HOTKEY, ident, 0))
        QTest.qWait(45)

    def listen_to(self, stamp, text):
        with patch.object(self.w.worker, "transcribe", return_value=text):
            end = self.start_time + stamp
            self.w.recognizing = self.w.transcriber.enqueue(end - .8, end, b"wav", False)
            self.wait_for_transcription()

    def wait_for_transcription(self):
        deadline = time.monotonic() + 2
        while self.w.recognizing is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.assertIsNone(self.w.recognizing)

    def test_end_of_playback_triggers_without_keypress(self):
        w = self.w
        w.audio.buffer = RecentAudio()
        w.listen.click()
        recording = list(frames(audio_path(0)))
        start = time.monotonic() - 1.2 - len(recording) * .02
        for i, frame in enumerate(recording):
            w.audio.buffer.add(frame, start + i * .02)
        with patch.object(w.worker, "transcribe", return_value="Чем отличается файл от папки?") as stt:
            w.tick()
            self.wait_for_transcription()
            w.tick()
            stt.assert_called_once()
        self.assertEqual(w.worker.pending[1].text, "Чем отличается файл от папки?")
        self.assertTrue(w.automatic_request)
        self.assertTrue(w.busy)

    def test_transcription_error_does_not_clear_previous_answer(self):
        self.w.listen.click()
        self.w.reply.setPlainText("Предыдущий ответ")
        with patch.object(self.w.worker, "transcribe", side_effect=ValueError):
            self.w.recognizing = self.w.transcriber.enqueue(1, 3, b"wav", False)
            self.wait_for_transcription()
        self.assertIn("Не удалось распознать", self.w.note.text())
        self.assertEqual(self.w.reply.toPlainText(), "Предыдущий ответ")
        self.listen_to(7, "Как это сделать?")
        self.assertEqual(self.w.question.toPlainText(), "Как это сделать?")

    def test_auto_answer_and_follow_up(self):
        w = self.w
        self.assertTrue(w.auto.isChecked())
        self.assertFalse(w.live)
        w.listen.click()
        self.listen_to(1, "На прошлом проекте вы не уложились в срок.")
        self.assertIsNone(w.worker.pending)
        self.listen_to(3, "Что вы сделали бы в такой ситуации?")
        self.assertIn("не уложились", w.worker.pending[1].prompt)
        self.assertEqual(w.question.toPlainText(), "Что вы сделали бы в такой ситуации?")
        first = w.ident
        w.received(first, "piece", "Оценю задержку.")
        self.listen_to(5, "Хорошо, спасибо.")
        self.listen_to(7, "Что вы сделали бы в такой ситуации?")
        self.assertEqual(first, w.ident)
        self.assertEqual(w.reply.toPlainText(), "Оценю задержку.")
        self.listen_to(9, "А в чём минус?")
        self.assertIn("в такой ситуации", w.worker.pending[1].prompt)
        self.assertTrue(w.worker.pending[1].prompt.endswith("А в чём минус?"))
        self.assertGreater(w.ident, first)
        w.received(first, "piece", "late")
        self.assertFalse(w.reply.toPlainText())
        w.listen.click()
        self.assertFalse(w.busy)
        self.assertFalse(w.dialogue.turns)
        self.assertIsNone(w.worker.pending)

    def test_manual_edit_survives_automatic_transcription(self):
        self.w.listen.click()
        self.w.question.insertPlainText("Моя правка")
        self.listen_to(2, "Расскажите о себе")
        self.assertEqual(self.w.question.toPlainText(), "Моя правка")
        self.assertIsNone(self.w.worker.pending)
        self.w.manual.click()
        self.w.received(self.w.ident, "done", "")
        self.listen_to(5, "Зачем нужен Docker?")
        self.assertEqual(self.w.question.toPlainText(), "Зачем нужен Docker?")

    def test_wait_for_continuation_then_submit_once(self):
        w = self.w
        w.listen.click()
        w.poll.stop()
        end = time.monotonic() - .6
        w.heard(1, end - 2, end, "Что такое индекс?", False)
        self.assertIsNotNone(w.waiting)
        self.assertIsNone(w.worker.pending)
        w.segments.started = end + .8
        w.send_when_quiet(end + 1.5)
        self.assertIsNone(w.worker.pending)
        w.segments.reset()
        w.recognizing = 2
        w.send_when_quiet(end + 5)
        self.assertIsNone(w.worker.pending)
        w.heard(2, end + .8, end + 5, "Чем он полезен? А в чём минус?", False)
        self.assertIsNone(w.worker.pending)
        w.send_when_quiet(end + 6.1)
        w.send_when_quiet(end + 7)
        self.assertEqual(w.ident, 1)
        self.assertEqual(w.question_title.text(), "Вопросы · 3")
        self.assertEqual(w.question.toPlainText().splitlines(),
                         ["Что такое индекс?", "Чем он полезен?", "А в чём минус?"])
        self.assertEqual(w.worker.pending[1].text, w.question.toPlainText())

    def test_series_replaces_partial_and_completed_answer(self):
        w = self.w
        w.listen.click()
        self.listen_to(1, "Что такое кэш?")
        first = w.ident
        w.received(first, "piece", "Старая подсказка")
        self.listen_to(4, "Где он хранится?")
        w.received(first, "done", "")
        self.assertTrue(w.busy)
        self.assertEqual(len(w.worker.pending[1].parts), 2)
        w.received(w.ident, "piece", "Два ответа")
        w.received(w.ident, "done", "")
        self.listen_to(8, "А когда его очищают?")
        self.assertEqual(w.worker.pending[1].parts, ("Что такое кэш?", "Где он хранится?", "А когда его очищают?"))
        self.assertEqual(w.reply.toPlainText(), "")
        w.cancel.click()
        self.listen_to(9, "Почему?")
        self.assertEqual(w.worker.pending[1].parts, ("Почему?",))

    def test_cancel_or_pause_before_answer(self):
        w = self.w
        w.listen.click()
        for i, button in enumerate((w.cancel, w.auto, w.listen), 1):
            now = time.monotonic()
            w.heard(i, now - 1, now, "Что такое кэш?", False)
            self.assertIsNotNone(w.waiting)
            button.click()
            w.send_when_quiet(now + 4)
            self.assertIsNone(w.waiting)
            self.assertIsNone(w.worker.pending)
            self.assertIsNone(w.dialogue.series)
            if not w.auto.isChecked():
                w.auto.click()

    def test_pending_speech_cannot_cross_user_actions(self):
        w = self.w
        w.listen.click()
        for action in (w.listen, w.cancel, w.auto, w.ask, w.stop):
            serial = w.transcriber.enqueue(0, 1, b"wav", False)
            w.recognizing = serial
            w.enable_actions()
            action.click()
            if not w.live:
                w.listen.click()
            if not w.auto.isChecked():
                w.auto.click()
            w.heard(serial, 0, 1, "Как это работает?", False)
            self.assertFalse(w.question.toPlainText())
            self.assertFalse(w.dialogue.turns)

    def test_switch_to_manual(self):
        self.w.listen.click()
        self.w.auto.click()
        with patch.object(self.w.segments, "feed") as feed:
            self.w.tick()
            feed.assert_not_called()
        self.w.audio.buffer.question.return_value = b"speech"
        self.w.ask.click()
        self.assertEqual(self.w.worker.pending[1], b"speech")

    def test_hotkeys_and_supersession(self):
        self.assertFalse(self.w.live)
        self.hotkey(102)
        self.assertTrue(self.w.live)
        self.w.audio.buffer.question.return_value = b"wav"
        self.hotkey(101)
        first = self.w.ident
        self.assertTrue(self.w.busy)
        self.hotkey(101)
        self.assertGreater(self.w.ident, first)
        self.w.received(first, "piece", "old")
        self.assertFalse(self.w.reply.toPlainText())
        second = self.w.ident
        self.hotkey(103)
        self.w.received(second, "piece", "stale")
        self.assertFalse(self.w.busy)
        self.assertFalse(self.w.reply.toPlainText())
        self.hotkey(102)
        self.assertFalse(self.w.live)

    def test_device_change_silence_disconnect(self):
        self.w.listen.click()
        self.w.audio.buffer.question.return_value = None
        self.w.ask.click()
        self.assertIn("Нет недавней речи", self.w.note.text())
        self.w.devices.setCurrentIndex(1)
        self.assertFalse(self.w.live)
        self.w.audio.stop.assert_called()
        self.w.listen.click()
        self.w.audio.active.return_value = False
        self.w.tick()
        self.assertFalse(self.w.live)
        self.assertIn("недоступен", self.w.note.text())

    def test_manual_edit_and_clear(self):
        self.w.question.setPlainText("Правка")
        QTest.keyClick(self.w.question, Qt.Key_Return, Qt.ControlModifier)
        self.assertEqual(self.w.worker.pending[1], "Правка")
        self.w.received(self.w.ident, "piece", "<b>plain text</b>")
        self.w.received(self.w.ident, "done", "")
        self.assertEqual(self.w.reply.toPlainText(), "<b>plain text</b>")
        self.w.stop.click()
        self.assertEqual(self.w.question.toPlainText() + self.w.reply.toPlainText(), "")

    def test_press_during_word_collects_the_ending(self):
        self.w.listen.click()
        self.w.audio.buffer.level.return_value = 1200
        self.w.audio.buffer.question.return_value = b"cut"
        self.w.ask.click()
        self.assertIsNone(self.w.worker.pending)
        self.w.audio.buffer.question.return_value = b"full"
        QTest.qWait(300)
        self.assertEqual(self.w.worker.pending[1], b"full")

    def test_mode_is_fixed_at_submission(self):
        self.assertFalse(self.w.recognizer.currentData())  # GigaAM unavailable at startup
        self.w.worker.russian = object()
        self.w.recognizer.setCurrentIndex(0)
        self.w.on_ready()
        self.w.send_audio(b"speech")
        self.w.recognizer.setCurrentIndex(1)
        self.assertTrue(self.w.worker.pending[2])
        self.w.send_audio(b"technical")
        self.assertFalse(self.w.worker.pending[2])

    def test_tail_cancelled_by_pause_and_manual_input(self):
        self.w.listen.click()
        self.w.audio.buffer.level.return_value = 100
        self.w.ask.click()
        self.w.listen.click()
        self.assertFalse(self.w.busy)
        self.assertFalse(self.w.tail.isActive())
        self.w.listen.click()
        self.w.ask.click()
        self.w.question.setPlainText("Новый вопрос")
        self.w.manual.click()
        QTest.qWait(300)
        self.assertEqual(self.w.worker.pending[1], "Новый вопрос")
        self.w.audio.buffer.question.assert_not_called()

    def test_conflict_uses_other_keys(self):
        other = Hotkeys(QWidget(), (print, print, print))
        try:
            self.assertTrue(other.conflict)
            self.assertTrue(set(other.names).isdisjoint(self.w.hotkeys.names))
        finally:
            other.clear()
