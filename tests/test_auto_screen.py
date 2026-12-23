import unittest
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from app.capture import Capture, desktop_image
from app.profile import Profile
from app.session import Session
from app.vision import ScreenFrame, content_for


class AutoScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.image = QImage(800, 450, QImage.Format_RGB32)
        self.image.fill(Qt.white)

    def test_capture_hides_assistant_and_reads_whole_display(self):
        owner = QWidget()
        owner.setAttribute(Qt.WA_DontShowOnScreen)
        owner.show()
        self.addCleanup(owner.close)
        done = MagicMock()
        capture = Capture(owner, done)
        screen = MagicMock()
        screen.name.return_value = "test"
        screen.geometry.return_value = QRect(0, 0, 800, 450)
        screen.grabWindow.return_value = QPixmap.fromImage(self.image)
        with patch("app.capture.QGuiApplication.screens", return_value=[screen]):
            capture.start("test")
            self.assertTrue(owner.isHidden())
            capture.grab()
        self.assertTrue(owner.isVisible())
        screen.grabWindow.assert_called_once_with(0)
        self.assertEqual(done.call_args.args[0].size(), self.image.size())

    def test_two_monitors_with_negative_origin(self):
        def display(left, color):
            screen = MagicMock()
            screen.geometry.return_value = QRect(left, 0, 800, 450)
            pixels = QPixmap(800, 450)
            pixels.fill(color)
            screen.grabWindow.return_value = pixels
            return screen
        right = display(0, Qt.red)
        left = display(-800, Qt.blue)
        result = desktop_image([right, left])
        self.assertEqual(result.size(), QRect(0, 0, 1600, 450).size())
        self.assertEqual(result.pixelColor(4, 444), Qt.blue)
        self.assertEqual(result.pixelColor(1595, 6), Qt.red)

    def test_auto_capture_has_no_region_or_manual_prompt(self):
        content = content_for(self.image)
        self.assertTrue(content[0]["image_url"]["url"].startswith("data:image/"))
        self.assertIn("Перепиши задание", content[1]["text"])

    def test_private_context_excluded_and_pixels_released(self):
        frame = ScreenFrame(self.image)
        worker = Session()
        ident = worker.replace(frame)
        events = []
        worker.update.connect(lambda *args: events.append(args))
        with patch("app.vision.read_text", return_value="Как работает очередь?"), \
                patch.object(worker, "vision_url", return_value="local"), \
                patch("app.vision.stream_answer", side_effect=[[(0, "Что такое "), (1, "очередь?")], [(2, "FIFO")]]) as generate:
            worker.respond(ident, frame, "", "text", profile=Profile("Личное резюме", spoken=("Мои слова",)))
            self.assertNotIn("Личное резюме", str(generate.call_args_list))
            self.assertNotIn("Мои слова", str(generate.call_args_list))
            self.assertEqual(generate.call_args_list[0].args[0], "local")
            self.assertEqual(generate.call_args.args[:2], ("text", "Что такое очередь?"))
        self.assertEqual(events[-2:], [(ident, "piece", "FIFO"), (ident, "done", "")])
        self.assertTrue(frame.image.isNull())

    def test_cancel_during_image_read_does_not_send_or_display_transcript(self):
        worker = Session()
        frame = ScreenFrame(self.image)
        ident = worker.replace(frame)
        events = []
        worker.update.connect(lambda *args: events.append(args))

        def pieces(*args):
            yield 0, "фрагмент"
            worker.replace()
            yield 1, "после отмены"

        with patch.object(worker, "vision_url", return_value="local"), \
                patch("app.vision.stream_answer", side_effect=pieces) as generate:
            worker.respond(ident, frame, "", "text")
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(events, [])
        self.assertTrue(frame.image.isNull())

    def test_ocr_fallback_and_supersession(self):
        worker = Session()
        for cancel in (False, True):
            frame = ScreenFrame(self.image)
            ident = worker.replace(frame)
            def read(img):
                if cancel:
                    worker.replace()
                return "Верните индекс элемента"
            with patch("app.vision.read_text", side_effect=read), \
                    patch.object(worker, "vision_url", side_effect=FileNotFoundError), \
                    patch("app.vision.stream_answer", return_value=[(0, "Решение")]) as generate:
                worker.respond(ident, frame, "", "text")
                if cancel:
                    generate.assert_not_called()
                else:
                    self.assertEqual(generate.call_args.args[0], "text")
                    self.assertIn("Верните индекс", generate.call_args.args[1])
            self.assertTrue(frame.image.isNull())
