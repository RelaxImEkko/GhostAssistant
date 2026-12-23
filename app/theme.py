"""Shared surfaces for the floating window, quick controls and settings."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QRadialGradient

STYLE = """
QWidget { color:#c6c8e3; font: 14px "Segoe UI"; background:transparent; }
QDialog, QMessageBox {background:#262a39;}
QLabel#brand { font-size: 19px; font-weight: 700; color:#f1f3ff; }
QLabel#headline { color:#dddff6; font-size:18px; font-weight:650; }
QLabel#sub { font-size: 14px; color:#aeb3cc; }
QLabel#section { font-size: 15px; font-weight: 650; color:#edf1ff; }
QLabel#status { font-size: 13px; font-weight: 600; color:#a5e5d7; }
QLabel#caption {font-size:13px;font-weight:650;color:#c6d4f4;}
QLabel#caret {background:#babddb;}
QFrame#rule { background:rgba(195,205,252,31);border:none; }
QFrame#bottom { border-top: 1px solid rgba(195,205,252,15); }
QPushButton, QComboBox {
    background:rgba(195,210,255,20); border:1px solid rgba(194,204,248,48);
    border-radius:9px; color:#e4e6f4; padding:0 10px; font-weight:550;
}
QPushButton:hover, QComboBox:hover {background:rgba(180,195,245,40);}
QPushButton:checked {background:#435477;border-color:#819bce;}
QPushButton:pressed {background:rgba(170,186,242,65);}
QPushButton#primary { background: #99abd8; color: #141c36; font-weight:650; border:none; }
QPushButton#primary:hover, QPushButton#listen:hover { background:#b3c5ee; }
QPushButton:disabled, QPushButton#primary:disabled {color:#8f95b2;border-color:#555c71;}
QPushButton#listen {background:#91a5d7;border-radius:22px;border:none;padding:0;}
QPushButton#listen:disabled { background:#575e79; }
QPushButton#pill {color:#c1c3e1;border:2px solid #b5b8d5;background:transparent;
    border-radius:22px;font-size:16px;font-weight:400;padding:0 12px;}
QPushButton#pill:hover {background:rgba(204,214,255,30);color:white;border-color:#e4eaff;}
QPushButton#pill:pressed {background:rgba(204,214,255,50);}
QPushButton#pill:disabled {color:#a7a9c5;border-color:#8589a8;}
QPushButton#flat, QPushButton#messageAction, QPushButton#submit, QPushButton#nav, QPushButton#tab {
    background:transparent; border:none; border-radius:8px; padding:0 3px; color:#b9bbda;}
QPushButton#submit {font-weight:650;font-size:14px;}
QPushButton#submit:enabled { color:#e5e9ff; }
QPushButton#nav {font-size:13px;font-weight:500;}
QPushButton#nav:disabled {color:#777b93;}
QPushButton#counter {border:1px solid rgba(190,200,250,26);background:rgba(206,214,255,6);
    border-radius:16px;color:#b5b9d3;font-weight:500;}
QPushButton#tab, QPushButton#settingsLink, QPushButton#quit {
    text-align:left;padding-left:13px;color:#ebefff;font-size:15px; font-weight:600; border:0; border-radius:12px;}
QPushButton#quit {color:#ffb6ae;}
QPushButton#tab:checked {background:#3e547e; color:white;}
QPushButton#flat:hover,QPushButton#nav:hover,QPushButton#counter:hover,QPushButton#messageAction:hover,
QPushButton#tab:hover,QPushButton#settingsLink:hover,QPushButton#quit:hover,QPushButton#submit:hover {
    background:rgba(205,214,255,24);}
QPushButton:focus, QComboBox:focus {border:1px solid #aebfe8;}
QPushButton#flat:focus,QPushButton#nav:focus,QPushButton#pill:focus,QPushButton#submit:focus {
    background:rgba(200,214,255,21);}
QComboBox::drop-down {width:27px;border:0;}
QComboBox QAbstractItemView, QMenu {background:#252c41;color:#eef0ff;selection-background-color:#445373;
    padding:6px;border:1px solid #485372;}
QMenu::item { padding:7px 14px;border-radius:6px;}
QMenu::item:selected {background:#485676;}
QPlainTextEdit {border:1px solid #48516b; background:#1f2332; border-radius:9px;
    padding:7px 10px; font-size:15px;selection-background-color:#495a87;}
QPlainTextEdit:focus { border-color:#98aada; }
QPlainTextEdit#entry {background:rgba(17,19,30,10); border:0; border-bottom:1px solid rgba(177,185,225,19);
    border-radius:8px; font-size:14px; padding:6px 6px; color:#e0e3fa;placeholder-text-color:#87899d;}
QPlainTextEdit#entry:focus {border-bottom:1px solid #7e85a6;background:rgba(27,30,44,55);}
QTextEdit#messageText,QTextEdit#questionText {color:#bfc2df;padding:0;border:none;
    selection-background-color:#485b8b;font-size:14px;}
QTextEdit#questionText {font-weight:700;color:#c8cbe8;}
QFrame#quick {background:#242b3d; border:1px solid #4d5872;border-radius:21px;}
QFrame#settings {background:#1d273e;border:1px solid #475b7e;border-radius:15px;}
QFrame#sidebar {border-right:1px solid #394765;}
QSlider::groove:horizontal {height:5px;background:#596680;border-radius:2px;}
QSlider::sub-page:horizontal {background:#e8edff;border-radius:2px;}
QSlider::handle:horizontal {background:#f9fbff;width:17px;margin:-6px 0;border-radius:8px;}
QScrollBar:vertical {border:none;background:transparent;width:6px;margin:2px 0;}
QScrollBar::handle:vertical {background:rgba(180,192,234,83);min-height:20px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QToolTip {color:#eef2fa;background:#252e40;padding:6px;border:1px solid #495568;}
"""


def paint_surface(widget):
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(widget.rect()), 0 if widget.isMaximized() else 11,
                         0 if widget.isMaximized() else 11)
    p.setClipPath(shape)
    p.scale(widget.width()/912, widget.height()/680)
    base = QLinearGradient(180, 0, 570, 670)
    base.setColorAt(0, QColor("#34353e"))
    base.setColorAt(.28, QColor("#24252d"))
    base.setColorAt(.84, QColor("#31323c"))
    base.setColorAt(1, QColor("#282932"))
    p.fillRect(0, 0, 912, 680, base)
    glow = QRadialGradient(330, 340, 305)
    glow.setColorAt(0, QColor(182, 170, 179, 34))
    glow.setColorAt(1, QColor(110, 108, 126, 0))
    p.fillRect(0, 0, 912, 680, glow)
    p.setPen(Qt.NoPen)
    for start, end, depth, alpha in ((66, 270, 63, 65), (135, 376, 30, 80), (515, 715, 90, 50)):
        wave = QPainterPath()
        wave.moveTo(0, start)
        wave.cubicTo(420, start-7, 586, end-87, 930, end)
        wave.lineTo(930, end+depth)
        wave.cubicTo(694, end+depth-132, 300, start+depth+20, 0, start+depth)
        wave.closeSubpath()
        p.fillPath(wave, QColor(13, 14, 22, alpha))
    p.end()
