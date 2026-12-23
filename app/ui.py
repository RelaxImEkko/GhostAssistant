from collections import deque

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QComboBox, QListView, QMenu, QPushButton, QStyledItemDelegate, QStyle, QWidget

from .motion import position_popup, tween
from .theme import CHOICES

MINT = "#99abd8"
INK = "#182035"
PATHS = {
    "gear": "M10 2h4l.6 3 2 .9 2.5-1.6 2 3.5-2.2 2 .2 2.2 2.6 1.7-1.7 3.7-3-.6-1.8 1.3-.1 3.2H9l-.2-3.1-1.8-1.4-3 .6-1.7-3.7L5 12l.2-2.2-2.2-2 2-3.5 2.5 1.6 2-.9zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "person": "M5 21v-3a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v3M16 6a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
    "book": "M12 5Q8 2 2 4v15q6-2 10 1 4-3 10-1V4Q16 2 12 5v15",
    "monitor": "M2 4h20v14H2zM12 18v3M8 21h8",
    "menu": "M5 6h14M5 12h14M5 18h14",
    "expand": "M4 5h16v14H4z",
    "back": "M20 12H4m7 7-7-7 7-7",
    "screen": "M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M8 9h8m-8 3h8m-8 3h5",
    "code": "M8 6l-6 6 6 6m8-12 6 6-6 6M14 4l-4 16",
    "wave": "M3 10v4m4-8v12m5-15v18m5-14v10m4-8v6",
    "headset": "M3 14v-2a9 9 0 0 1 18 0v2M3 14a2 2 0 0 1 2-2h2v8H5a2 2 0 0 1-2-2zM21 14a2 2 0 0 0-2-2h-2v8h2a2 2 0 0 0 2-2z",
    "play": "M6 4l13 8-13 8Z",
    "pause": "M6 4h3v16H6zM15 4h3v16h-3z",
    "stop": "M5 5h14v14H5Z",
    "refresh": "M20 5v6h-6M20 11a8 8 0 1 0-2 7",
    "sound": "M3 9h4l5-4v14l-5-4H3zM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12",
    "copy": "M8 8h12v13H8zM15 5V3H4v13h1",
    "keys": "M2 5h20v14H2zM5 9h.3m3 0h.3m3 0h.3m3 0h.3m3 0h.3M5 12h.3m3 0h.3m3 0h.3m3 0h.3m3 0h.3M8 15h8",
    "arrow": "M5 12h14m-6-6 6 6-6 6",
    "pin": "M8 3h8M9 3v6l-4 5v1h14v-1l-4-5V3M12 15v6",
    "check": "M4 12l5 5L20 6",
    "minus": "M5 12h14",
    "mic": "M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0M12 18v4M9 22h6",
    "micOff": "M3 3l18 18M9 5a3 3 0 0 1 6 0v5M9 9v3a3 3 0 0 0 5 2M5 11a7 7 0 0 0 11 6M19 11l-.5 3M12 18v4M9 22h6",
    "chat": "M6 17H4V4h16v13h-8l-6 4zM8 9h8M8 12h5",
    "edit": "M4 16l12-12 4 4L8 20H4zM14 6l4 4M13 20h7",
    "send": "M12 20V4m-7 7 7-7 7 7",
    "resume": "M5 2h10l4 4v16H5zM14 3v5h5M9 12h6M9 16h6",
    "close": "M6 6l12 12M18 6 6 18",
    "previous": "M15 5l-7 7 7 7",
    "next": "M9 5l7 7-7 7",
    "chevron": "M6 9l6 6 6-6",
}


def icon(name, color="#c0c2df"):
    mark = name == "wave"
    bg = '<rect width="24" height="24" rx="7" fill="#99abd8"/>' if mark else ""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{bg}'
           f'<path d="{PATHS[name]}" stroke="{color}" stroke-width="1.8" fill="none" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pix = QPixmap(96, 96)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pix)


def button(symbol, label, tip, primary=False):
    b = QPushButton(icon(symbol, INK if primary else "#c0c2df"), label)
    b.setAccessibleName(tip)
    b.setToolTip(tip)
    b.setFixedHeight(38)
    if not label:
        b.setFixedWidth(38)
    if primary:
        b.setObjectName("primary")
    return b


class ActionMenu(QMenu):
    """Paint the tint once per frame on the menu's own background."""
    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DontShowOnScreen, owner.window().testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowFlag(Qt.NoDropShadowWindowHint)
        self.fade = tween(self, ms=135)
        self.fade.setEndValue(1.)
        self.hovered.connect(self.highlight)

    def highlight(self, action):
        self.fade.stop()
        self.fade.start()

    def paintEvent(self, event):
        super().paintEvent(event)
        action = self.activeAction()
        if action and action.isEnabled() and not action.isSeparator():
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(192, 204, 244, round(39*self.fade.currentValue())))
            p.drawRoundedRect(self.actionGeometry(action).adjusted(0, 1, 0, -1), 8, 8)
            p.end()


def text_menu(widget, event):
    menu = ActionMenu(widget)
    selected = widget.textCursor().hasSelection()
    if not widget.isReadOnly():
        menu.addAction("Отменить\tCtrl+Z", widget.undo).setEnabled(widget.document().isUndoAvailable())
        menu.addAction("Повторить\tCtrl+Y", widget.redo).setEnabled(widget.document().isRedoAvailable())
        menu.addSeparator()
        menu.addAction("Вырезать\tCtrl+X", widget.cut).setEnabled(selected)
    menu.addAction("Копировать\tCtrl+C", widget.copy).setEnabled(selected)
    if not widget.isReadOnly():
        menu.addAction("Вставить\tCtrl+V", widget.paste).setEnabled(widget.canPaste())
        menu.addAction("Удалить\tDel", lambda: widget.textCursor().removeSelectedText()).setEnabled(selected)
    menu.addSeparator()
    menu.addAction("Выделить всё\tCtrl+A", widget.selectAll).setEnabled(not widget.document().isEmpty())
    menu.popup(event.globalPos())
    event.accept()


class ChoiceDelegate(QStyledItemDelegate):
    def __init__(self, combo):
        super().__init__(combo)
        self.combo = combo
        self.check = icon("check", "#b8caff")

    def sizeHint(self, option, index):
        return QSize(option.fontMetrics.horizontalAdvance(index.data()) + 64, 34)

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = option.rect.adjusted(2, 1, -2, -1)
        selected = self.combo.currentIndex() == index.row()
        if selected or (option.state & QStyle.State_Selected and not option.state & QStyle.State_MouseOver):
            painter.setBrush(QColor("#474a55" if selected else "#404044"))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(rect, 9, 9)
        text = rect.adjusted(11, 0, -30, 0)
        mark = index.data(Qt.DecorationRole)
        if isinstance(mark, QIcon):
            mark.paint(painter, text.left(), text.center().y()-8, 16, 16)
            text.adjust(24, 0, 0, 0)
        painter.setFont(option.font)
        painter.setPen(QColor("#eff2ff" if selected else "#d7daec"))
        caption = option.fontMetrics.elidedText(index.data(), Qt.ElideRight, text.width())
        painter.drawText(text, Qt.AlignLeft | Qt.AlignVCenter, caption)
        if selected:
            self.check.paint(painter, rect.right()-24, rect.center().y()-8, 17, 17)
        painter.restore()


class DeviceList(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        view = QListView()
        view.setMouseTracking(True)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setUniformItemSizes(True)
        self.setView(view)
        self.setItemDelegate(ChoiceDelegate(self))
        view.setAutoFillBackground(False)
        view.viewport().setAutoFillBackground(False)
        popup = view.window()
        popup.setObjectName("choices")
        popup.setStyleSheet(CHOICES)
        popup.setWindowFlag(Qt.NoDropShadowWindowHint)
        popup.setAttribute(Qt.WA_TranslucentBackground)
        popup.setAutoFillBackground(False)

    def showPopup(self):
        if not self.count():
            return
        view = self.view()
        popup = view.window()
        popup.setMaximumHeight(16777215)
        popup.setAttribute(Qt.WA_DontShowOnScreen, self.window().testAttribute(Qt.WA_DontShowOnScreen))
        super().showPopup()
        if popup.isVisible():
            height = 34 * min(8, self.count()) + 12
            longest = max(view.fontMetrics().horizontalAdvance(self.itemText(i)) for i in range(self.count()))
            width = max(self.width()+55, min(440, longest+80))
            position_popup(self, popup, width, height)
            view.scrollTo(view.currentIndex())

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        icon("chevron").paint(p, self.width()-29, (self.height()-16)//2, 16, 16)
        p.end()


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.samples = deque(maxlen=400)
        self.setMinimumSize(75, 38)

    def push(self, energy):
        self.samples.append(min(1, (energy / 3500) ** .45) if energy > 10 else 0)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        center = self.height()/2
        for i in range(self.width() // 5):
            amp = self.samples[-i-1] if i < len(self.samples) else 0
            x = self.width() - 3 - i * 5
            h = max(.5, amp * (center-2))
            p.setPen(QPen(QColor(MINT if amp else "#73758c"), 2.6, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x, center-h), QPointF(x, center+h))
        p.end()

class Dots(Meter):
    """The seven audio samples in the compact toolbar."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(86, 44)
        self.setAccessibleName("Уровень звука в наушниках")
        self.setToolTip("Уровень звука в наушниках")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(220, 224, 255, 17))
        p.drawRoundedRect(self.rect(), 22, 22)
        p.setPen(QPen(QColor("#c1c3d6"), 3, Qt.SolidLine, Qt.RoundCap))
        for i in range(7):
            level = self.samples[-i-1] if i < len(self.samples) else 0
            x, h = self.width()/2 + (3-i)*5.5, max(.1, level*12)
            p.drawLine(QPointF(x, 22-h), QPointF(x, 22+h))
        p.end()
