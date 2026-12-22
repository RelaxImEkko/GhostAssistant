import ctypes
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from app.audio import Output
from app.hotkeys import Hotkeys, WM_HOTKEY
from app.main import Assistant
from app.session import Session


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
        self.addCleanup(self.w.close)

    def hotkey(self, ident):
        handle = ctypes.c_void_p(int(self.w.winId()))
        self.assertIn(ident, self.w.hotkeys.bound)
        self.assertTrue(ctypes.windll.user32.PostMessageW(handle, WM_HOTKEY, ident, 0))
        QTest.qWait(45)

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
