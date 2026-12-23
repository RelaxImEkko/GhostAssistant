from collections import deque

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QComboBox, QPushButton, QWidget

MINT = "#65e4c2"
INK = "#0e1b19"
PATHS = {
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
    "chevron": "M6 9l6 6 6-6",
}


def icon(name, color="#ccd5e2"):
    mark = name == "wave"
    bg = '<rect width="24" height="24" rx="7" fill="#65e4c2"/>' if mark else ""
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
    b = QPushButton(icon(symbol, INK if primary else "#ccd5e2"), label)
    b.setAccessibleName(tip)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(38)
    if not label:
        b.setFixedWidth(38)
    if primary:
        b.setObjectName("primary")
    return b


class DeviceList(QComboBox):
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
            p.setPen(QPen(QColor(MINT if amp else "#465063"), 2.6, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x, center-h), QPointF(x, center+h))
        p.end()
