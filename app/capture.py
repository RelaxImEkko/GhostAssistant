"""Hide the assistant for one composited frame and capture entire displays in memory."""
from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage, QPainter


def selection_rect(start, end, bounds):
    rect = QRect(min(start.x(), end.x()), min(start.y(), end.y()),
                 abs(start.x() - end.x()) + 1, abs(start.y() - end.y()) + 1).intersected(bounds)
    return rect if rect.width() >= 16 and rect.height() >= 12 else QRect()


def desktop_image(screens):
    if not screens:
        return QImage()
    if len(screens) == 1:
        image = screens[0].grabWindow(0).toImage()
        image.setDevicePixelRatio(1)
        return image
    bounds = QRect()
    for screen in screens:
        bounds = bounds.united(screen.geometry())
    size = bounds.size()
    size.scale(3840, 2160, Qt.KeepAspectRatio)
    result = QImage(size.boundedTo(bounds.size()), QImage.Format_RGB32)
    result.fill(Qt.black)
    painter = QPainter(result)
    try:
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.scale(result.width()/bounds.width(), result.height()/bounds.height())
        for screen in screens:
            image = screen.grabWindow(0).toImage()
            if image.isNull():
                return QImage()
            image.setDevicePixelRatio(1)
            painter.drawImage(screen.geometry().translated(-bounds.topLeft()), image)
    finally:
        painter.end()
    return result


class Capture:
    def __init__(self, owner, finished):
        self.owner = owner
        self.finished = finished
        self.timer = QTimer(owner, singleShot=True)
        self.timer.timeout.connect(self.grab)
        self.pending = False
        self.monitor = None

    def start(self, monitor=None):
        if self.pending:
            return
        self.monitor = monitor
        self.pending = True
        self.owner.hide()
        self.timer.start(145)

    def grab(self):
        if not self.pending:
            return
        screens = QGuiApplication.screens()
        if self.monitor is not None:
            screens = [s for s in screens if s.name() == self.monitor]
        try:
            image = desktop_image(screens)
        except (RuntimeError, OSError, MemoryError):
            image = QImage()
        self.finish(image)

    def cancel(self):
        self.finish(None)

    def finish(self, image):
        if not self.pending:
            return
        self.pending = False
        self.timer.stop()
        if getattr(self.owner, "closing", False) is True:
            return
        self.owner.show()
        self.owner.raise_()
        self.finished(image)
