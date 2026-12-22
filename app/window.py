from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                               QSizePolicy, QVBoxLayout, QWidget)

from .ui import DeviceList, INK, Meter, button, icon

STYLE = """
QWidget { background: #10131b; color: #eef2fa; font: 14px "Segoe UI"; }
QLabel { background: transparent; }
QLabel#brand { font-size: 23px; font-weight: 700; }
QLabel#sub { font-size: 13px; color: #a4afc2; }
QLabel#section { font-size: 16px; font-weight: 600; }
QLabel#status { font-size: 13px; color: #76e3ca; }
QFrame#card { background: #1b202c; border-radius: 15px; border: 1px solid #2c3443; }
QPushButton, QComboBox {
    background: #252c3b; border: 1px solid #343d50; border-radius: 9px;
    color: #edf2fb; padding: 0 11px; font-weight: 500;
}
QPushButton:hover, QComboBox:hover {background: #30394b; border-color: #53617b;}
QPushButton:checked {background: #193733; border-color: #65e4c2;}
QPushButton:pressed {background: #141a25;}
QPushButton#primary { background: #65e4c2; color: #10251f; font-weight: 650; border: 0; }
QPushButton#primary:hover { background: #87eed2; }
QPushButton#primary:pressed { background: #56ccaf; }
QPushButton:disabled, QPushButton#primary:disabled {background: #1f2531; color: #8591a5; border-color: #2b3240;}
QComboBox::drop-down {width: 28px; border: 0;}
QComboBox QAbstractItemView {background: #202734; selection-background-color: #354155; padding: 6px;}
QPlainTextEdit {
    border: 1px solid #30394a; background: #181e29; border-radius: 12px;
    padding: 8px 11px; font-size: 16px; selection-background-color: #336e68;
}
QPlainTextEdit:focus {border: 1px solid #60bda9;}
QPlainTextEdit#reply {font-size: 18px; background: #191f2c; padding: 11px 13px;}
QScrollBar:vertical {border: none; background: transparent; width: 7px; margin: 8px 1px;}
QScrollBar::handle:vertical {background: #485668; min-height: 20px; border-radius: 2px;}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
QToolTip {color: #eef2fa; background: #252e40; padding: 6px; border: 1px solid #495568;}
"""


def label(text, kind="sub"):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(kind)
    return w


def row(parent, *items):
    line = QHBoxLayout()
    line.setSpacing(9)
    for item in items:
        if item is None:
            line.addStretch()
        else:
            line.addWidget(item)
    parent.addLayout(line)


class QuestionEdit(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.modifiers() == Qt.ControlModifier and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Реплика  •  Помощник для собеседований")
        self.setWindowIcon(icon("wave", INK))
        self.setStyleSheet(STYLE)
        self.resize(660, 680)
        self.setMinimumSize(568, 565)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 18, 23, 19)
        layout.setSpacing(11)
        logo = label("")
        logo.setPixmap(self.windowIcon().pixmap(35, 35))
        self.status = label("Запуск…", "status")
        self.keys = button("keys", "", "Горячие клавиши")
        self.pin = button("pin", "", "Поверх других окон")
        self.pin.setCheckable(True)
        row(layout, logo, label("Реплика", "brand"), label("0.2.1"), None, self.status, self.pin, self.keys)
        layout.addSpacing(2)

        card = QFrame()
        card.setObjectName("card")
        source = QVBoxLayout(card)
        source.setContentsMargins(14, 14, 14, 14)
        source.setSpacing(11)
        self.devices = DeviceList()
        self.devices.setAccessibleName("Выход звука")
        self.devices.setFixedHeight(38)
        self.devices.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.refresh = button("refresh", "", "Обновить список устройств")
        self.demo = button("sound", "Пробный вопрос", "Тихо проиграть вопрос через выбранный выход и получить ответ")
        self.demo.setFixedWidth(172)
        row(source, self.devices, self.refresh, self.demo)
        self.listen = button("play", "Слушать", "Начать захват звука", True)
        self.listen.setMinimumWidth(127)
        self.stop = button("stop", "", "Остановить и очистить сеанс")
        self.meter = Meter()
        self.meter.setStyleSheet("background: transparent")
        self.meter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.meter.setToolTip("Уровень звука за последние несколько секунд")
        self.mode = label("Остановлено")
        row(source, self.listen, self.stop, self.meter, self.mode)
        layout.addWidget(card)

        self.recognizer = DeviceList()
        self.recognizer.setAccessibleName("Распознавание речи")
        self.recognizer.setFixedSize(222, 34)
        self.recognizer.addItem("Русская речь  ·  GigaAM", True)
        self.recognizer.addItem("ИТ-термины  ·  Whisper", False)
        self.recognizer.setToolTip("Выбирайте Whisper для английских названий и технических терминов.")
        self.auto = button("check", "Автоответ", "Показывать подсказку после вопроса собеседника")
        self.auto.setCheckable(True)
        self.auto.setChecked(True)
        self.auto.setFixedHeight(34)
        self.question_title = label("Вопрос", "section")
        row(layout, self.question_title, None, self.auto, self.recognizer)
        self.question = QuestionEdit()
        self.question.setAccessibleName("Вопрос")
        self.question.setPlaceholderText("Нажмите «Слушать» или введите вопрос здесь…")
        self.question.setFixedHeight(87)
        layout.addWidget(self.question)
        self.timing = label("")
        self.copy = button("copy", "", "Скопировать ответ")
        self.copy.setFixedSize(32, 32)
        row(layout, label("Подсказка", "section"), None, self.timing, self.copy)
        self.reply = QPlainTextEdit()
        self.reply.setAccessibleName("Подсказка")
        self.reply.setObjectName("reply")
        self.reply.setReadOnly(True)
        self.reply.setPlaceholderText("Здесь появится ответ. Для проверки нажмите «Пробный вопрос».")
        self.reply.setMinimumHeight(69)
        layout.addWidget(self.reply, 1)

        self.note = label("Микрофон выключен  ·  Обработка на компьютере")
        self.note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.note)
        self.cancel = button("close", "Отмена", "Отменить текущий запрос")
        self.manual = button("arrow", "По тексту", "Ответить по тексту вопроса  ·  Ctrl+Enter")
        self.ask = button("arrow", "Ответить", "Ответить по звуку", True)
        self.ask.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for b in (self.ask, self.manual, self.cancel):
            b.setFixedHeight(44)
        row(layout, self.cancel, self.manual, self.ask)
