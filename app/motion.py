"""Small, reversible transitions shared by the Qt windows and their popups."""
from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QRect, Qt,
                            QVariantAnimation)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication,
                               QComboBox, QScrollArea, QWidget)


def tween(parent, start=0., ms=180):
    anim = QVariantAnimation(parent)
    anim.setStartValue(float(start))
    anim.setEndValue(float(start))
    anim.setDuration(ms)
    anim.setEasingCurve(QEasingCurve.InOutCubic)
    anim.valueChanged.connect(lambda _: parent.update())
    return anim


def animate(animation, target):
    value = animation.currentValue()
    animation.stop()
    animation.setStartValue(value)
    animation.setEndValue(float(target))
    animation.start()


class Hover(QWidget):
    """Paint a soft tint over the native control without changing layout or focus."""
    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.fade = tween(self)
        self.fade.finished.connect(self.finish)
        self.radius = 8
        self.hide()

    def finish(self):
        if self.fade.endValue() == 0:
            self.hide()

    def clear(self):
        self.fade.stop()
        self.fade.setStartValue(0.)
        self.fade.setEndValue(0.)
        self.hide()

    def move_to(self, rect):
        if rect.isEmpty():
            animate(self.fade, 0)
            return
        if self.isVisible() and self.geometry() == rect and self.fade.endValue() == 1.:
            return
        if self.geometry() != rect:
            self.fade.stop()
            self.fade.setStartValue(0.)
            self.fade.setEndValue(0.)
        self.setGeometry(rect)
        name = self.parentWidget().objectName()
        self.radius = {"listen":22, "pill":22, "tab":12, "counter":16}.get(name, 9)
        self.show()
        self.raise_()
        animate(self.fade, 1)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(220, 226, 255, round(31 * self.fade.currentValue())))
        p.drawRoundedRect(self.rect(), self.radius, self.radius)
        p.end()


class Motion(QObject):
    def eventFilter(self, obj, event):
        kind = event.type()
        if kind not in (QEvent.Enter, QEvent.Leave, QEvent.MouseMove, QEvent.Hide, QEvent.EnabledChange):
            return False
        if not isinstance(obj, QWidget):
            return False
        layer = getattr(obj, "hover_layer", None)
        if kind in (QEvent.Hide, QEvent.Leave, QEvent.EnabledChange):
            if layer:
                if kind == QEvent.Leave:
                    animate(layer.fade, 0)
                else:
                    layer.clear()
            return False
        if not obj.isEnabled() or getattr(obj, "custom_hover", False):
            return False
        if isinstance(obj, (QAbstractButton, QComboBox)):
            if kind == QEvent.MouseMove:
                return False
            rect = obj.rect()
        elif isinstance(obj.parentWidget(), QAbstractItemView) and obj.parentWidget().viewport() is obj:
            view = obj.parentWidget()
            rect = view.visualRect(view.indexAt(event.position().toPoint())).adjusted(2, 1, -2, -1)
        else:
            return False
        if not layer:
            layer = obj.hover_layer = Hover(obj)
        layer.move_to(rect)
        return False


def install_motion():
    app = QApplication.instance()
    if not hasattr(app, "replika_motion"):
        app.replika_motion = Motion(app)
        app.installEventFilter(app.replika_motion)
        app.setOverrideCursor(Qt.ArrowCursor)


def popup_geometry(anchor, screen, width, height):
    width = min(screen.width(), max(anchor.width(), width))
    x = max(screen.left(), min(anchor.left(), screen.right()+1-width))
    top = anchor.bottom() + 4
    return QRect(x, top, width, max(1, min(height, screen.bottom()+1-top)))


def position_popup(control, popup, width, height):
    """Keep long lists scrollable below the control, even next to the taskbar."""
    available = control.screen().availableGeometry().adjusted(3, 3, -3, -3)
    owner = control.window()
    def bounds():
        return QRect(control.mapToGlobal(QPoint()), control.size())

    parent = control.parentWidget()
    while parent and not isinstance(parent, QScrollArea):
        parent = parent.parentWidget()
    required = min(height, 145)
    missing = bounds().bottom()+4+required-available.bottom()
    if missing > 0 and parent:
        bar = parent.verticalScrollBar()
        bar.setValue(bar.value() + missing)
    missing = bounds().bottom()+4+required-available.bottom()
    if missing > 0 and not owner.isMaximized():
        owner.move(owner.x(), max(available.top(), owner.y()-missing))
    if bounds().bottom()+32 > available.bottom() and not owner.isMaximized():
        owner.resize(owner.width(), max(owner.minimumHeight(), owner.height()-required))
        if owner.layout():
            owner.layout().activate()
    geo = popup_geometry(bounds(), available, width, height)
    popup.setMinimumSize(0, 0)
    popup.setMaximumHeight(geo.height())
    popup.setGeometry(geo)
