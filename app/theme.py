"""Shared surfaces for the floating window, quick controls and settings."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter

SURFACE = "#303030"

CHOICES = """
QFrame#choices {background:@surface; border:1px solid #5b5b5b; border-radius:14px; padding:5px;}
""".replace("@surface", SURFACE)

STYLE = """
QWidget { color:#c6c8e3; font: 14px "Segoe UI"; background:transparent; }
QDialog, QMessageBox {background:@surface;}
QDialog#profile {background:transparent;}
QPushButton#shortcut {background:transparent; border:1px solid transparent; border-radius:9px;}
QPushButton#shortcut:focus {border:1px solid #656979;}
QPushButton#shortcut:checked {background:#414755; border:1px solid #94a8d7;}
QPushButton#shortcut QLabel {font-size:14px; color:#e7e8f4; font-weight:550;}
QPushButton#shortcut QLabel#keyValue {font-size:13px; color:#c1ceef; font-weight:550;}
QPushButton#sectionTab {background:transparent;border:none;border-radius:9px;padding:0 16px;color:#c6c8e3;}
QPushButton#sectionTab:checked {background:#525252;color:#f5f6ff;font-weight:600;}
QPushButton#sectionTab:focus {border:1px solid #929ab5;}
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
QPushButton:checked {background:#435477;border-color:#819bce;}
QPushButton:pressed {background:rgba(170,186,242,65);}
QPushButton#primary { background: #99abd8; color: #141c36; font-weight:650; border:none; }
QPushButton:disabled, QPushButton#primary:disabled {color:#8f95b2;border-color:#555c71;}
QPushButton#listen {background:#91a5d7;border-radius:22px;border:none;padding:0;}
QPushButton#listen:disabled { background:#575e79; }
QPushButton#pill {color:#c1c3e1;border:2px solid #b5b8d5;background:transparent;
    border-radius:22px;font-size:16px;font-weight:400;padding:0 12px;}
QPushButton#pill:pressed {background:rgba(204,214,255,50);}
QPushButton#pill:disabled {color:#a7a9c5;border-color:#8589a8;}
QPushButton#flat, QPushButton#messageAction, QPushButton#nav, QPushButton#tab {
    background:transparent; border:none; border-radius:8px; padding:0 3px; color:#b9bbda;}
QPushButton#nav {font-size:13px;font-weight:500;}
QPushButton#nav:disabled {color:#777b93;}
QPushButton#messageAction:checked {background:rgba(160,180,236,48);}
QPushButton#counter {border:1px solid rgba(190,200,250,26);background:rgba(206,214,255,6);
    border-radius:16px;color:#b5b9d3;font-weight:500;}
QPushButton#tab, QPushButton#settingsLink, QPushButton#quit {
    text-align:left;padding-left:13px;color:#ebefff;font-size:15px; font-weight:600; border:0; border-radius:12px;}
QPushButton#quit {color:#ffb6ae;}
QPushButton#tab:checked {background:#525252; color:white;}

QPushButton:focus, QComboBox:focus {border:1px solid #aebfe8;}
QPushButton#flat:focus,QPushButton#nav:focus,QPushButton#pill:focus {background:rgba(200,214,255,21);}
QComboBox {font-size:13px;}
QComboBox::drop-down {width:27px;border:0;}
QMenu {background:@surface;color:#eef0ff;border:1px solid #5b5b5b;border-radius:14px;}
QComboBox QAbstractItemView {background:transparent; color:#eef0ff; font-size:13px; border:none;outline:0;}
QMenu {menu-scrollable: 1; padding:6px; font-size:13px;}
QMenu::item {padding:8px 14px; border-radius:9px;}
QMenu::item:selected {background:transparent;color:#f1f3ff;}
QMenu::item:disabled {color:#878897;}
QMenu::separator {height:1px; background:#494949; margin:4px 8px;}
QPlainTextEdit {border:1px solid #48516b; background:#252525; border-radius:9px;
    padding:7px 10px; font-size:15px;selection-background-color:#495a87;}
QPlainTextEdit:focus { border-color:#98aada; }
QPlainTextEdit#entry {background:rgba(17,19,30,10); border:0; border-bottom:1px solid rgba(177,185,225,19);
    border-radius:8px; font-size:14px; padding:6px 6px; color:#e0e3fa;placeholder-text-color:#87899d;}
QPlainTextEdit#entry:focus {border-bottom:1px solid #7e85a6;background:rgba(27,30,44,55);}
QTextEdit#messageText,QTextEdit#questionText {color:#bfc2df;padding:0;border:none;
    selection-background-color:#485b8b;font-size:14px;}
QTextEdit#questionText {font-weight:600;color:#c8cbe8;background:#38383c;
    border-left:2px solid #99abd8;border-radius:4px;padding:6px 9px;margin-bottom:8px;}
QFrame#settings {background:@surface;border:1px solid #565656;border-radius:15px;}
QFrame#sidebar {border-right:1px solid #565656;}
QSlider::groove:horizontal {height:5px;background:#596680;border-radius:2px;}
QSlider::sub-page:horizontal {background:#e8edff;border-radius:2px;}
QSlider::handle:horizontal {background:#f9fbff;width:17px;margin:-6px 0;border-radius:8px;}
QScrollBar:vertical {border:none;background:transparent;width:6px;margin:2px 0;}
QScrollBar::handle:vertical {background:rgba(180,192,234,83);min-height:20px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QToolTip {color:#eef2fa;background:#252e40;padding:6px;border:1px solid #495568;}
""".replace("@surface", SURFACE)


def paint_surface(widget):
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(SURFACE))
    painter.setPen(Qt.NoPen)
    radius = 0 if widget.isMaximized() else 11
    painter.drawRoundedRect(QRectF(widget.rect()), radius, radius)
