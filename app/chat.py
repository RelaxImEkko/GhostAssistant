"""One visible answer per page. The source stays in memory for editing and navigation."""
from math import ceil

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QFrame, QLabel, QScrollArea, QSizePolicy,
                               QTextEdit, QVBoxLayout, QWidget)

from .formatting import render
from .tasks import code_block
from .ui import button, text_menu


class SolutionStyle(QSyntaxHighlighter):
    def highlightBlock(self, text):
        fence = text.strip().startswith("```")
        code = self.previousBlockState() == 1
        self.setCurrentBlockState(int(code != fence))
        fmt = QTextCharFormat()
        if code or fence:
            fmt.setFontFamilies(["Consolas"])
            fmt.setForeground(QColor("#afb4d5" if fence else "#e1e4ff"))
        elif text.strip(" #:*") in {"Идея", "Код", "Сложность", "Крайние случаи"}:
            fmt.setForeground(QColor("#c1ccff"))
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

    def contextMenuEvent(self, event):
        text_menu(self, event)

    def wheelEvent(self, event):
        event.ignore()  # Scroll the whole chat, including when pointing at text.


class Message(QFrame):
    selected = Signal(str)

    def __init__(self, answer, text, task=None):
        super().__init__()
        self.answer, self.task = answer, task
        self.setObjectName("message")
        self.body = MessageText()
        if not answer:
            self.body.setObjectName("questionText")
        self.body.setAccessibleName("Реплика" if answer else ("Задача с экрана" if task else "Собеседник"))
        if task and answer and not task.automatic:
            self.highlight = SolutionStyle(self.body.document())
        elif task and not task.automatic:
            self.body.setStyleSheet('QTextEdit#questionText {font: 15px "Consolas";}')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.body)
        self.action = (button("copy", "", "Скопировать ответ") if answer else
                       button("edit", "", "Исправить и отправить вопрос заново"))
        self.action.setObjectName("messageAction")
        self.action.setParent(self)
        self.action.hide()
        self.action.setFixedSize(26, 24)
        self.action.clicked.connect(lambda: self.selected.emit(self.body.toPlainText()))
        if answer:
            self.copy_code = button("code", "Код", "Скопировать только код")
            self.copy_code.setFixedSize(78, 28)
            self.copy_code.hide()
            self.copy_code.clicked.connect(lambda: self.selected.emit(code_block(self.source)))
            layout.addWidget(self.copy_code, 0, Qt.AlignLeft)
        if not answer or (task and not task.automatic):
            self.replace(text)

    def replace(self, text):
        self.source = text
        if not self.answer or (self.task and not self.task.automatic):
            self.body.setPlainText(text)
            return
        selected = self.body.textCursor()
        start, end = selected.anchor(), selected.position()
        self.body.setHtml(render(text, self.body.font().pixelSize()))
        if start != end:
            cursor = self.body.textCursor()
            last = self.body.document().characterCount() - 1
            cursor.setPosition(min(start, last))
            cursor.setPosition(min(end, last), QTextCursor.KeepAnchor)
            self.body.setTextCursor(cursor)

    def fit(self, width):
        doc = self.body.document()
        margins = self.body.contentsMargins()
        doc.setTextWidth(max(50, width - margins.left() - margins.right()))
        height = ceil(doc.size().height()) + 2 + margins.top() + margins.bottom()
        self.body.setFixedHeight(height)
        extra = 34 if self.answer and not self.copy_code.isHidden() else 0
        self.setFixedHeight(height + extra)


class ChatHistory(QScrollArea):
    edit = Signal(str)
    review = Signal(object)
    copy = Signal(str)
    changed = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("История диалога")
        self.setObjectName("history")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumHeight(116)
        panel = QWidget()
        panel.setObjectName("paper")
        self.column = QVBoxLayout(panel)
        self.column.setContentsMargins(0, 0, 1, 8)
        self.column.setSpacing(0)
        self.empty = QWidget()
        self.empty.setObjectName("empty")
        intro = QVBoxLayout(self.empty)
        intro.setSpacing(8)
        intro.addStretch()
        self.status = QLabel("Запуск…")
        self.status.setObjectName("headline")
        self.hint = QLabel("Нажмите ▶ для захвата звука или введите вопрос сверху")
        self.hint.setObjectName("sub")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignCenter)
        intro.addWidget(self.status, 0, Qt.AlignCenter)
        intro.addWidget(self.hint)
        intro.addStretch()
        self.column.addWidget(self.empty, 1)
        self.cursor_mark = QLabel()
        self.cursor_mark.setObjectName("caret")
        self.cursor_mark.setFixedSize(7, 15)
        self.cursor_mark.hide()
        self.column.addWidget(self.cursor_mark)
        self.column.addStretch()
        self.blink = QTimer(self, interval=540)
        self.blink.timeout.connect(self._blink)
        self.items, self.pages = [], []
        self.index = -1
        self.setWidget(panel)

    def _blink(self):
        self.cursor_mark.setStyleSheet("" if self.cursor_mark.styleSheet() else "background:transparent")

    def streaming(self, active):
        if active and not self.blink.isActive():
            self.blink.start()
        if not active:
            self.blink.stop()
            self.cursor_mark.setStyleSheet("")
        self.cursor_mark.setVisible(active and self.index == len(self.pages)-1 and bool(self.pages))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.index >= 0:
            self._fit()

    def _fit(self):
        for item in self.pages[self.index]:
            if not item.isHidden():
                item.fit(self.viewport().width() - 1)
        self.column.activate()

    def show_source(self, visible):
        if self.index < 0:
            return
        question = self.pages[self.index][0]
        question.setVisible(visible)
        self._fit()
        self.verticalScrollBar().setValue(0)

    def set_size(self, size):
        self.setStyleSheet("QTextEdit#messageText,QTextEdit#questionText {font-size:%dpx;}" % size)
        for item in self.items:
            if item.answer and (not item.task or item.task.automatic):
                item.replace(item.source)
        if self.index >= 0:
            self._fit()

    def _add(self, answer, text, task=None):
        item = Message(answer, text, task)
        if task and not answer:
            item.selected.connect(lambda _: self.review.emit(task))
        else:
            item.selected.connect(self.copy if answer else self.edit)
        self.items.append(item)
        self.pages[-1].append(item)
        item.hide()
        self.column.insertWidget(self.column.count() - 2, item)
        item.body.ensurePolished()
        if answer and (not task or task.automatic):
            item.replace(text)

    def go(self, index):
        if not 0 <= index < len(self.pages):
            return
        if self.index != -1:
            for item in self.pages[self.index]:
                item.hide()
        self.empty.hide()
        self.index = index
        for item in self.pages[index]:
            item.setVisible(item.answer)
        self.streaming(self.blink.isActive())
        self._fit()
        self.verticalScrollBar().setValue(0)
        self.changed.emit(index + 1, len(self.pages))

    @property
    def question(self):
        return self.pages[-1][0].source if self.pages else ""

    @property
    def answer(self):
        return self.items[-1].source if self.items and self.items[-1].answer else ""

    @property
    def selected_answer(self):
        if self.index < 0:
            return ""
        last = self.pages[self.index][-1]
        return last.source if last.answer else ""

    def begin(self, text, *, extend=False, task=None):
        self.streaming(False)
        if extend and self.pages:
            if self.items[-1].answer:
                self.pages[-1].pop()
                self._remove_last()
            self.items[-1].replace(text)
            if self.index == len(self.pages)-1:
                self._fit()
            self.changed.emit(self.index + 1, len(self.pages))
        else:
            self.pages.append([])
            self._add(False, text, task)
            self.go(len(self.pages)-1)

    def append(self, piece):
        if not self.items:
            return
        visible = self.index == len(self.pages)-1
        if not self.items[-1].answer:
            self._add(True, piece, self.items[-1].task)
            if visible:
                self.items[-1].show()
            self.changed.emit(self.index + 1, len(self.pages))
        elif self.items[-1].task and not self.items[-1].task.automatic:
            item = self.items[-1]
            item.source += piece
            cursor = QTextCursor(item.body.document())
            cursor.movePosition(QTextCursor.End)
            cursor.insertText(piece)
        else:
            self.items[-1].replace(self.answer + piece)
        if visible:
            self.items[-1].fit(self.viewport().width() - 1)
            self.column.activate()

    def revise(self, text):
        if self.items and self.items[-1].answer:
            self.items[-1].replace(text)
            if self.index == len(self.pages)-1:
                self.items[-1].fit(self.viewport().width() - 1)
                self.column.activate()

    def finish_task(self):
        if not code_block(self.answer):
            return
        item = self.items[-1]
        item.copy_code.show()
        if item.task and not item.task.automatic:
            doc = item.body.document()
            block = doc.begin()
            while block.isValid():
                if block.text().strip().startswith("```"):
                    block.setVisible(False)
                    block.setLineCount(0)
                block = block.next()
            doc.markContentsDirty(0, doc.characterCount())
        item.fit(self.viewport().width() - 1)

    def retry(self):
        if self.items and self.items[-1].answer:
            self.pages[-1].pop()
            self._remove_last()
            self.changed.emit(self.index + 1, len(self.pages))

    def _remove_last(self):
        item = self.items.pop()
        self.column.removeWidget(item)
        item.hide()
        item.action.hide()
        item.action.deleteLater()
        item.deleteLater()

    def clear(self):
        self.streaming(False)
        while self.items:
            self._remove_last()
        self.pages.clear()
        self.index = -1
        self.empty.show()
        self.changed.emit(0, 0)
