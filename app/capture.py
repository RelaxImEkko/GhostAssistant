"""One explicit selection per capture. Qt handles scaling on the selected monitor."""
from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget


def selection_rect(start, end, bounds):
    rect = QRect(min(start.x(), end.x()), min(start.y(), end.y()),
                 abs(start.x() - end.x()) + 1, abs(start.y() - end.y()) + 1).intersected(bounds)
    return rect if rect.width() >= 16 and rect.height() >= 12 else QRect()


class Region(QWidget):
    selected = Signal(object, object)
    cancelled = Signal()

    def __init__(self, screen):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Реплика  •  Выделение области")
        self.setCursor(Qt.CrossCursor)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.origin = None
        self.rect_selected = QRect()

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.cancelled.emit()
        elif event.button() == Qt.LeftButton:
            self.origin = event.position().toPoint()
            self.update()

    def mouseMoveEvent(self, event):
        if self.origin is not None:
            self.rect_selected = selection_rect(self.origin, event.position().toPoint(), self.rect())
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.origin is not None:
            self.mouseMoveEvent(event)
            self.origin = None
            if not self.rect_selected.isEmpty():
                self.selected.emit(self.screen(), self.rect_selected)
            self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.cancelled.emit()

    def closeEvent(self, event):
        self.cancelled.emit()
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRegion(QRegion(self.rect()) - QRegion(self.rect_selected))
        painter.fillRect(self.rect(), QColor(10, 15, 26, 105))
        painter.setClipping(False)
        if self.rect_selected.isEmpty():
            panel = QRect((self.width() - 416) // 2, 34, 416, 48)
            painter.setBrush(QColor("#151c2a"))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(panel, 12, 12)
            painter.setPen(QColor("#edfaf6"))
            painter.drawText(panel, Qt.AlignCenter, "Выделите условие мышью     •     Esc для отмены")
        else:
            painter.setPen(QPen(QColor("#99abd8"), 2))
            painter.drawRect(self.rect_selected)
        painter.end()


class Capture:
    def __init__(self, owner, finished):
        self.owner = owner
        self.finished = finished
        self.layers = []
        self.timer = QTimer(owner, singleShot=True)
        self.timer.timeout.connect(self.grab)
        self.pending = None

    def start(self, monitor=None):
        screens = QGuiApplication.screens()
        for screen in [s for s in screens if s.name() == monitor] or screens:
            layer = Region(screen)
            layer.selected.connect(self.accept)
            layer.cancelled.connect(self.cancel)
            self.layers.append(layer)
            layer.show()
        self.owner.hide()
        self.layers[0].activateWindow()

    def accept(self, screen, rect):
        if self.pending is not None:
            return
        self.pending = screen, rect
        for layer in self.layers:
            layer.hide()
        # Allow Windows to remove the overlay from the desktop before reading pixels.
        self.timer.start(140)

    def grab(self):
        screen, rect = self.pending
        image = None
        if screen in QGuiApplication.screens():
            image = screen.grabWindow(0, rect.x(), rect.y(), rect.width(), rect.height()).toImage()
            image.setDevicePixelRatio(1)
        self.finish(image)

    def cancel(self):
        self.finish(None)

    def finish(self, image):
        if not self.layers:
            return
        self.timer.stop()
        self.pending = None
        for layer in self.layers:
            layer.hide()
            layer.deleteLater()
        self.layers.clear()
        self.owner.showNormal()
        self.owner.raise_()
        self.owner.activateWindow()
        self.finished(image)
