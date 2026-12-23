"""In-memory conversation view. Only interview questions and assistant replies appear here."""
from datetime import datetime
from math import ceil

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy,
                               QTextEdit, QVBoxLayout, QWidget)

from .tasks import code_block
from .ui import button, icon


class SolutionStyle(QSyntaxHighlighter):
    def highlightBlock(self, text):
        fence = text.strip().startswith("```")
        code = self.previousBlockState() == 1
        self.setCurrentBlockState(int(code != fence))
        fmt = QTextCharFormat()
        if code or fence:
            fmt.setFontFamilies(["Consolas"])
            fmt.setForeground(QColor("#a1c2bb" if fence else "#edfff9"))
        elif text.strip(" #:*") in {"Идея", "Код", "Сложность", "Крайние случаи"}:
            fmt.setForeground(QColor("#80efd3"))
            fmt.setFontWeight(700)
        else:
            return
        self.setFormat(0, len(text), fmt)


class MessageText(QTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        self.setObjectName("messageText")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def wheelEvent(self, event):
        event.ignore()  # Scroll the whole chat, including when pointing at text.


class Message(QFrame):
    selected = Signal(str)

    def __init__(self, answer, text, task=None):
        super().__init__()
        self.answer = answer
        self.task = task
        self.setObjectName("agentBubble" if answer else "questionBubble")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 12)
        layout.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.author = QLabel("Реплика" if answer else "Собеседник")
        self.author.setObjectName("agentName" if answer else "speakerName")
        self.time = QLabel(datetime.now().strftime("%H:%M"))
        self.time.setObjectName("messageTime")
        self.action = (button("copy", "", "Скопировать ответ") if answer else
                       button("edit", "", "Исправить и отправить вопрос заново"))
        self.action.setObjectName("messageAction")
        self.action.setFixedSize(24, 24)
        self.action.clicked.connect(lambda: self.selected.emit(self.body.toPlainText()))
        head.addWidget(self.author)
        head.addWidget(self.time)
        head.addStretch()
        if task:
            if answer:
                self.copy_code = button("code", "Код", "Скопировать только код")
                self.copy_code.setFixedSize(86, 27)
                self.copy_code.hide()
                self.copy_code.clicked.connect(lambda: self.selected.emit(code_block(self.body.toPlainText())))
                head.addWidget(self.copy_code)
            else:
                self.author.setText("Задача с экрана")
        head.addWidget(self.action)
        layout.addLayout(head)
        self.body = MessageText()
        if task and answer:
            self.highlight = SolutionStyle(self.body.document())
        elif task:
            self.body.setStyleSheet('QTextEdit#messageText {font: 15px "Consolas";}')
        self.body.setAccessibleName(self.author.text())
        self.body.setPlainText(text)
        layout.addWidget(self.body)

    def fit(self, available):
        width = min(max(available * 84 // 100, 220), 740)
        if not self.answer:
            longest = max(self.body.fontMetrics().horizontalAdvance(s) for s in self.body.toPlainText().split("\n"))
            width = min(width, max(224, longest + 38))
        self.setFixedWidth(width)
        document = self.body.document()
        document.setTextWidth(width - 30)
        height = ceil(document.size().height()) + 3
        self.body.setFixedHeight(height)
        self.setFixedHeight(height + 50)

    def append(self, piece):
        cursor = self.body.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(piece)


class ChatHistory(QScrollArea):
    edit = Signal(str)
    review = Signal(object)
    copy = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("История диалога")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumHeight(116)
        panel = QWidget()
        self.column = QVBoxLayout(panel)
        self.column.setContentsMargins(0, 4, 8, 4)
        self.column.setSpacing(10)
        self.empty = QWidget()
        intro = QVBoxLayout(self.empty)
        intro.addStretch()
        mark = QLabel()
        mark.setPixmap(icon("chat", "#74dbc2").pixmap(38, 38))
        title = QLabel("Здесь появится диалог")
        title.setObjectName("section")
        tip = QLabel("Нажмите «Слушать» или введите вопрос внизу")
        tip.setObjectName("sub")
        for item in (mark, title, tip):
            intro.addWidget(item, 0, Qt.AlignCenter)
        intro.addStretch()
        self.column.addWidget(self.empty, 1)
        self.column.addStretch(0)
        self.items = []
        self.follow = True
        self.setWidget(panel)
        self.verticalScrollBar().rangeChanged.connect(self._range_changed)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)

    def _range_changed(self, minimum, maximum):
        if self.follow:
            self.verticalScrollBar().setValue(maximum)

    def _scrolled(self, value):
        self.follow = self.verticalScrollBar().maximum() - value < 16

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for item in self.items:
            item.fit(self.viewport().width() - 8)

    def _add(self, answer, text, task=None):
        self.empty.hide()
        item = Message(answer, text, task)
        if task and not answer:
            item.selected.connect(lambda _: self.review.emit(task))
        else:
            item.selected.connect(self.copy if answer else self.edit)
        self.items.append(item)
        self.column.insertWidget(self.column.count() - 1, item, 0, Qt.AlignRight if answer else Qt.AlignLeft)
        item.show()
        item.fit(self.viewport().width() - 8)

    def _pop(self):
        item = self.items.pop()
        self.column.removeWidget(item)
        item.hide()
        item.deleteLater()

    @property
    def question(self):
        if not self.items:
            return ""
        return self.items[-2 if self.items[-1].answer else -1].body.toPlainText()

    @property
    def answer(self):
        return self.items[-1].body.toPlainText() if self.items and self.items[-1].answer else ""

    def begin(self, text, *, extend=False, task=None):
        if extend and self.items:
            if self.items[-1].answer:
                self._pop()
            self.items[-1].body.setPlainText(text)
            self.items[-1].fit(self.viewport().width() - 8)
        else:
            self._add(False, text, task)

    def append(self, piece):
        if not self.items:
            return
        if not self.items[-1].answer:
            self._add(True, piece, self.items[-1].task)
        else:
            self.items[-1].append(piece)
            self.items[-1].fit(self.viewport().width() - 8)

    def finish_task(self):
        if self.items and self.items[-1].answer and self.items[-1].task:
            item = self.items[-1]
            if code_block(self.answer):
                item.copy_code.show()
                doc = item.body.document()
                block = doc.begin()
                while block.isValid():
                    if block.text().strip().startswith("```"):
                        block.setVisible(False)
                        block.setLineCount(0)
                    block = block.next()
                doc.markContentsDirty(0, doc.characterCount())
                item.fit(self.viewport().width() - 8)

    def clear(self):
        while self.items:
            self._pop()
        self.follow = True
        self.empty.show()
