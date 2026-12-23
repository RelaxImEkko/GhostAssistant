from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                               QSizePolicy, QVBoxLayout, QWidget)

from .chat import ChatHistory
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
QFrame#questionBubble {background: #222b3c; border-radius: 14px; border-top-left-radius: 3px;}
QFrame#agentBubble {background: #15342f; border-radius: 14px; border-top-right-radius: 3px;}
QTextEdit#messageText {background: transparent; padding: 0; border: 0; font-size: 17px; selection-background-color: #426d73;}
QLabel#agentName, QLabel#speakerName {color: #84ecd1; font-size: 13px; font-weight: 650;}
QLabel#speakerName {color: #adc8ff;}
QLabel#messageTime {color: #adbbc8; font-size: 12px;}
QPushButton#messageAction {background: transparent; padding: 0; border: 0; border-radius: 5px;}
QPushButton#messageAction:hover, QPushButton#messageAction:focus {background: #405365;}
QPushButton:focus, QComboBox:focus {border: 1px solid #65e4c2;}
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
        self.resize(740, 736)
        self.setMinimumSize(568, 565)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(9)
        logo = label("")
        logo.setPixmap(self.windowIcon().pixmap(35, 35))
        self.status = label("Запуск…", "status")
        self.keys = button("keys", "", "Горячие клавиши")
        self.pin = button("pin", "", "Поверх других окон")
        self.pin.setCheckable(True)
        self.resume_button = button("resume", "Резюме", "Резюме, вакансия и мои ответы")
        self.resume_button.setCheckable(True)
        row(layout, logo, label("Реплика", "brand"), label("0.4"), None, self.status,
            self.resume_button, self.pin, self.keys)
        layout.addSpacing(2)

        card = QFrame()
        card.setObjectName("card")
        source = QVBoxLayout(card)
        source.setContentsMargins(12, 12, 12, 12)
        source.setSpacing(8)
        self.devices = DeviceList()
        self.devices.setAccessibleName("Выход звука")
        self.devices.setFixedHeight(38)
        self.devices.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.refresh = button("refresh", "", "Обновить список устройств")
        self.demo = button("sound", "Пробный вопрос", "Тихо проиграть вопрос через выбранный выход и получить ответ")
        self.demo.setFixedWidth(172)
        row(source, self.devices, self.refresh, self.demo)
        self.microphones = DeviceList()
        self.microphones.setAccessibleName("Мой микрофон для контекста")
        self.microphones.setFixedHeight(36)
        self.microphones.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.mic_meter = Meter()
        self.mic_meter.setStyleSheet("background: transparent")
        self.mic_meter.setFixedWidth(92)
        self.mic_meter.setToolTip("Уровень вашего микрофона")
        self.mic_status = label("Выкл.")
        self.mic_status.setFixedWidth(118)
        self.mic_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row(source, self.microphones, self.mic_meter, self.mic_status)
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
        row(layout, label("Диалог", "section"), None, self.auto, self.recognizer)
        self.chat = ChatHistory()
        layout.addWidget(self.chat, 1)
        self.timing = label("")
        self.timing.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self.note = label("Обработка на компьютере")
        self.note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row(layout, self.note, self.timing)
        self.question = QuestionEdit()
        self.question.setAccessibleName("Введите вопрос")
        self.question.setPlaceholderText("Введите вопрос   ·   Ctrl+Enter")
        self.question.setFixedHeight(50)
        self.question.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cancel = button("close", "", "Отменить текущий запрос")
        self.manual = button("send", "", "Отправить вопрос  ·  Ctrl+Enter", True)
        self.ask = button("headset", "По звуку", "Ответить по звуку")
        self.manual.setFixedSize(44, 44)
        self.cancel.setFixedSize(44, 44)
        self.ask.setFixedHeight(44)
        self.screen_task = button("screen", "С экрана", "Выделить задачу на экране")
        self.screen_task.setFixedHeight(44)
        row(layout, self.ask, self.screen_task, self.question, self.cancel, self.manual)
