import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent, Qt, QRect
from PySide6.QtGui import QEnterEvent
from PySide6.QtCore import QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QPushButton

from app.window import Window


class Appearance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.w = Window()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.addCleanup(self.w.close)
        self.app.processEvents()

    def test_arrow_and_uniform_background(self):
        w = self.w
        self.assertEqual(self.app.overrideCursor().shape(), Qt.ArrowCursor)
        for b in w.findChildren(QPushButton):
            self.assertEqual(b.cursor().shape(), Qt.ArrowCursor)
        img = w.grab().toImage()
        pixels = [img.pixelColor(int(img.width()*x), int(img.height()*.53)) for x in (.12,.28,.84)]
        self.assertEqual(len(set(c.name() for c in pixels)), 1)
        self.assertEqual(pixels[0].red(), pixels[0].blue())

    def test_motion_can_reverse(self):
        w = self.w
        w.toggle_menu()
        w.auto.click()
        w.auto.slide.setCurrentTime(80)
        self.assertLess(w.auto.slide.currentValue(), 1)
        self.assertGreater(w.auto.slide.currentValue(), 0)
        w.auto.click()
        w.auto.slide.setCurrentTime(w.auto.slide.duration())
        self.assertAlmostEqual(w.auto.slide.currentValue(), 1)
        self.app.sendEvent(w.menu_button, QEnterEvent(QPointF(2, 2), QPointF(2, 2), QPointF(2, 2)))
        w.menu_button.hover_layer.fade.setCurrentTime(70)
        self.assertTrue(0 < w.menu_button.hover_layer.fade.currentValue() < 1)

    def test_history_has_space_below_footer_when_maximized(self):
        w = Window()
        self.addCleanup(w.close)
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.auto_height = False
        area = w.screen().availableGeometry()
        w.setGeometry(area)
        w.show()
        for i in range(12):
            w.chat.begin(f"Вопрос {i}")
        self.app.processEvents()
        before = w.counter.mapToGlobal(w.counter.rect().bottomLeft())
        menu = QMenu(w)
        menu.setAttribute(Qt.WA_DontShowOnScreen)
        with patch("app.window.QMenu", return_value=menu), patch.object(w, "isMaximized", return_value=True):
            w.show_history()
            self.app.processEvents()
            point = w.counter.mapToGlobal(w.counter.rect().bottomLeft())
            self.assertGreater(menu.geometry().top(), point.y())
            self.assertGreater(menu.height(), 90)
            self.assertLessEqual(menu.geometry().bottom(), area.bottom())
            menu.close()
            self.app.processEvents()
        self.assertEqual(w.counter.mapToGlobal(w.counter.rect().bottomLeft()), before)

    def test_popup_bounds(self):
        from app.motion import popup_geometry
        anchor = QRect(720, 470, 160, 35)
        result = popup_geometry(anchor, QRect(0,0,900,600), 280, 400)
        self.assertGreater(result.top(), anchor.bottom())
        self.assertLess(result.bottom(), 600)
        self.assertLess(result.right(), 900)
