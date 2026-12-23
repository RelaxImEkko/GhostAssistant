import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from app.selection import TaskEditor
from app.tasks import MAX_TEXT, ScreenTask


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_only_accept_confirmed_text(self):
        editor = TaskEditor(None)
        self.addCleanup(editor.close)
        self.assertFalse(editor.solve.isEnabled())
        editor.text.setPlainText("a" * (MAX_TEXT + 1))
        self.assertFalse(editor.solve.isEnabled())
        editor.text.setPlainText("SELECT 1")
        editor.language.setCurrentText("SQL")
        self.assertTrue(editor.solve.isEnabled())
        editor.solve.click()
        self.assertEqual(editor.task, ScreenTask("SELECT 1", "SQL"))
        self.assertTrue(editor.image.isNull())

    def test_cancel_drops_pixels_and_late_results(self):
        with patch.object(TaskEditor, "recognize"):
            editor = TaskEditor(QImage(260, 100, QImage.Format_ARGB32))
        editor.setAttribute(Qt.WA_DontShowOnScreen)
        editor.show()
        editor.text.setPlainText("private")
        editor.reject()
        self.assertIsNone(editor.task)
        self.assertTrue(editor.image.isNull())
        self.assertFalse(editor.text.toPlainText())
        self.assertTrue(editor.preview.pixmap().isNull())
