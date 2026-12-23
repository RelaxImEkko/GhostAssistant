import unittest

from PySide6.QtCore import QPoint, QRect
from app.capture import selection_rect
from app.ocr import Word, format_lines


class CaptureTests(unittest.TestCase):
    def test_numeric_and_comparison_recovery(self):
        from PySide6.QtWidgets import QApplication
        from app.printed import recover
        from bench.screen import sample
        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        for value in ["120", "2026", "0", "19", ">=", "<=", "==", "<", ">"]:
            img = sample(value)
            actual = recover(bytes(img.constBits()), img.width(), img.height(), 18, 19, 130, 48, value.isdecimal())
            self.assertEqual(value, actual)
        img = sample("text")
        self.assertFalse(recover(bytes(img.constBits()), img.width(), img.height(), 18, 19, 130, 48, False))

    def test_drag_backwards_clip_and_reject_small_area(self):
        area = QRect(0, 0, 500, 300)
        self.assertEqual(selection_rect(QPoint(450, 90), QPoint(-5, 40), area), QRect(0, 40, 451, 51))
        self.assertTrue(selection_rect(QPoint(11, 12), QPoint(12, 12), area).isEmpty())

    def test_reconstruct_code_indentation(self):
        rows = [[Word("if", 10, 20), Word("value", 40, 50), Word("<=", 100, 20), Word("2:", 130, 20)],
                [Word("return", 50, 60), Word("value", 120, 50)]]
        self.assertEqual(format_lines(rows), "if value <= 2:\n    return value")
        self.assertEqual(format_lines([]), "")
