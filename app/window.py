from PySide6.QtCore import Qt, Signal, QTimer, QSize
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from .chat import ChatHistory
from .controls import Preferences, QuickPanel, action, label, row
from .motion import install_motion, position_popup
from .theme import STYLE, paint_surface
from .ui import Dots, INK, icon


class QuestionEdit(QPlainTextEdit):
    submitted = Signal()
    step = Signal(int)

    def keyPressEvent(self, event):
        if (event.modifiers() == Qt.ControlModifier and event.key() in (Qt.Key_Left, Qt.Key_Right)
                and self.document().isEmpty()):
            self.step.emit(-1 if event.key() == Qt.Key_Left else 1)
            return
        if event.modifiers() == Qt.ControlModifier and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class Notice(QLabel):
    """Keep feedback available without reserving a permanent row under the text."""
    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setObjectName("sub")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.timer = QTimer(self, singleShot=True, interval=5000)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)
        if text.startswith(("Диалог хранится", "Чтобы поправить", "Если вопрос пропущен",
                            "После вопроса нажмите", "Повторный запрос", "Уточнения добавятся")):
            self.hide()
        else:
            self.show()
            if "Не удалось запустить модели" not in text:
                self.timer.start()


class Shade(QWidget):
    def mousePressEvent(self, event):
        self.parentWidget().dismiss()


class Window(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint)
        install_motion()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Реплика  •  Помощник для собеседований")
        self.setWindowIcon(icon("wave", INK))
        self.setStyleSheet(STYLE)
        self.setMinimumSize(520, 300)
        self.compact_height = 300
        self.auto_height = True
        self.reset_size()
        self.body = QWidget(self)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(7, 5, 7, 2)
        layout.setSpacing(0)
        self.toolbar(layout)
        self.compose_bar(layout)
        self.chat = ChatHistory()
        self.status = self.chat.status
        layout.addSpacing(15)
        layout.addWidget(self.chat, 1)
        self.footer(layout)
        self.shade = Shade(self)
        self.shade.hide()
        self.quick = QuickPanel(self)
        self.settings = Preferences(self)
        self.menu_button.clicked.connect(self.toggle_menu)
        self.menu_button.setShortcut(QKeySequence("Ctrl+,"))
        self.chat.changed.connect(self.page_changed)
        self.page_changed(0, 0)
        for chord, handler in (("Ctrl+Left", self.previous.click), ("Ctrl+Right", self.next_page.click),
                               ("Ctrl+Up", lambda: self.scroll(-1)), ("Ctrl+Down", lambda: self.scroll(1)),
                               ("Ctrl+Shift+Return", self.screen_task.click),
                               ("Ctrl+Shift+Enter", self.screen_task.click),
                               ("Ctrl+Shift+S", self.listen.click), ("Ctrl+Return", self.submit_line),
                               ("Ctrl+Enter", self.submit_line)):
            QShortcut(QKeySequence(chord), self.body, activated=handler)
        self.question.submitted.connect(self.submit_line)
        self.question.step.connect(lambda delta: self.chat.go(self.chat.index + delta))
        self.place()

    def toolbar(self, layout):
        self.listen = action("play", "", "Начать захват звука", "listen", 44)
        self.listen.setIcon(icon("play", "#f7f8ff"))
        self.listen.setIconSize(QSize(22, 22))
        self.meter = Dots()
        self.ask = QPushButton()
        self.screen_task = QPushButton()
        for b, tip in ((self.ask, "Спросить по звуку"), (self.screen_task, "Скриншот")):
            b.setObjectName("pill")
            b.setFixedHeight(44)
            b.setAccessibleName(tip)
        self.menu_button = action("menu", "", "Меню и настройки", size=42)
        self.menu_button.setIconSize(QSize(19, 19))
        self.head = QHBoxLayout()
        self.head.setContentsMargins(4, 3, 4, 5)
        self.head.setSpacing(0)
        self.head.addWidget(self.listen)
        self.head.addSpacing(12)
        self.head.addWidget(self.meter)
        self.head.addStretch()
        self.head.addWidget(self.ask)
        self.head.addSpacing(10)
        self.head.addWidget(self.screen_task)
        self.head.addStretch()
        self.end_space = QHBoxLayout()
        self.end_space.setSpacing(0)
        self.end_space.addWidget(self.menu_button)
        self.head.addLayout(self.end_space)
        layout.addLayout(self.head)

    def compose_bar(self, layout):
        self.question = QuestionEdit()
        self.question.setObjectName("entry")
        self.question.document().setDocumentMargin(0)
        self.question.setAccessibleName("Введите вопрос")
        self.question.setPlaceholderText("Введите вопрос   ·   Ctrl+Enter")
        self.question.setFixedHeight(38)
        self.question.setTabChangesFocus(True)
        self.question.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout.addWidget(self.question)
        self.cancel = action("close", "", "Отменить текущий запрос", size=32)
        self.end_space.insertWidget(0, self.cancel)

    def footer(self, layout):
        self.note = Notice()
        layout.addWidget(self.note)
        bottom = QFrame()
        bottom.setObjectName("bottom")
        bar = QHBoxLayout(bottom)
        bar.setContentsMargins(0, 7, 0, 5)
        bar.setSpacing(0)
        self.mode = label("Остановлено")
        self.timing = label("")
        self.mode.setObjectName("caption")
        self.timing.setObjectName("caption")
        self.previous = QPushButton("Ctrl    ←")
        self.counter = QPushButton()
        self.next_page = QPushButton("Ctrl    →")
        for b, tip in ((self.previous, "Предыдущая подсказка"), (self.counter, "История вопросов"),
                       (self.next_page, "Следующая подсказка")):
            b.setObjectName("counter" if b == self.counter else "nav")
            b.setFixedSize(76, 33)
            b.setAccessibleName(tip)
            b.setToolTip(tip)
        self.previous.clicked.connect(lambda: self.chat.go(self.chat.index-1))
        self.next_page.clicked.connect(lambda: self.chat.go(self.chat.index+1))
        self.counter.clicked.connect(self.show_history)
        bar.addWidget(self.previous)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(1)
        bar.addLayout(self.actions)
        bar.addStretch()
        left = QWidget()
        right = QWidget()
        self.labels = (left, right)
        for box, widget in ((left, self.mode), (right, self.timing)):
            inside = QHBoxLayout(box)
            inside.setContentsMargins(0, 0, 0, 0)
            inside.addWidget(widget)
        bar.addWidget(left)
        bar.addSpacing(10)
        bar.addWidget(self.counter)
        bar.addSpacing(10)
        bar.addWidget(right)
        bar.addStretch()
        bar.addSpacing(53)
        bar.addWidget(self.next_page)
        self.bottom = bottom
        layout.addWidget(bottom)

    def scroll(self, direction):
        bar = self.chat.verticalScrollBar()
        bar.setValue(bar.value() + direction * max(55, bar.pageStep() // 3))

    def submit_line(self):
        if self.question.toPlainText().strip():
            self.by_text()
        else:
            self.ask.click()

    def page_changed(self, current, total):
        if self.auto_height and self.shade.isHidden() and not self.isMaximized():
            self.adjust_height(bool(total))
        self.counter.setText(f"{current}/{total}")
        self.counter.setEnabled(bool(total))
        self.previous.setEnabled(current > 1)
        self.next_page.setEnabled(current < total)
        while self.actions.count():
            self.actions.takeAt(0).widget().hide()
        if current:
            for item in self.chat.pages[current-1]:
                if not item.answer and item.task and item.task.automatic:
                    continue
                self.actions.addWidget(item.action)
                item.action.show()

    def show_history(self):
        menu = QMenu(self)
        for index, page in enumerate(self.chat.pages):
            text = " ".join(page[0].source.split())
            title = text[:52] + ("…" if len(text) > 52 else "")
            act = menu.addAction(f"{index+1}. " + title.replace("&", "&&"))
            act.setCheckable(True)
            act.setChecked(index == self.chat.index)
            act.triggered.connect(lambda _, i=index: self.chat.go(i))
        menu.setAttribute(Qt.WA_DeleteOnClose)
        # Reserve room below the footer when it sits against the taskbar.
        size = menu.sizeHint()
        anchor = self.counter.rect().bottomLeft()
        bottom = self.counter.screen().availableGeometry().bottom()
        gap = bottom - self.counter.mapToGlobal(anchor).y() - 7
        extra = min(size.height(), 220, self.height() // 3) - gap
        if extra > 0:
            layout = self.body.layout()
            margins = layout.contentsMargins()
            layout.setContentsMargins(margins.left(), margins.top(), margins.right(), margins.bottom() + extra)
            layout.activate()
            menu.aboutToHide.connect(lambda: layout.setContentsMargins(margins))
        menu.popup(self.counter.mapToGlobal(anchor))
        position_popup(self.counter, menu, size.width(), size.height())

    def set_opacity(self, value):
        self.opacity = value
        self.setWindowOpacity(value / 100)

    def dismiss(self):
        if self.shade.isHidden():
            return False
        self.quick.hide()
        self.settings.hide()
        self.shade.hide()
        self.setWindowOpacity(self.opacity / 100)
        self.body.setEnabled(True)
        if self.auto_height and not self.isMaximized():
            self.adjust_height(bool(self.chat.pages))
        self.menu_button.setFocus(Qt.OtherFocusReason)
        return True

    def toggle_menu(self):
        if not self.shade.isHidden():
            self.dismiss()
            return
        if self.auto_height and not self.isMaximized():
            self.adjust_height(True)
        self.shade.setStyleSheet("background:transparent;")
        self.shade.show()
        self.quick.show()
        self.quick.open_settings.setFocus(Qt.OtherFocusReason)

    def show_settings(self):
        self.quick.hide()
        self.shade.setStyleSheet("background:rgba(6,9,18,125);")
        self.shade.show()
        self.settings.show()
        self.settings.dismiss.setFocus(Qt.OtherFocusReason)

    def reset_size(self):
        self.auto_height = True
        if self.isMaximized():
            self.showNormal()
        available = self.screen().availableGeometry()
        self.resize(min(912, available.width()-16), self.compact_height)
        if hasattr(self, "settings"):
            self.adjust_height(True)

    def adjust_height(self, full):
        available = self.screen().availableGeometry()
        height = min(680, available.height()-16) if full else self.compact_height
        if self.height() != height:
            self.resize(self.width(), height)
            if self.isVisible() and self.y() + height > available.bottom():
                self.move(self.x(), max(available.top(), available.bottom()-height))

    def place(self):
        self.body.setGeometry(self.rect().adjusted(5, 4, -5, -4))
        small = self.width() < 780
        tiny = self.width() < 625
        self.meter.setVisible(not tiny)
        self.ask.setText("Спросить" if small else "Спросить   Ctrl  ↵")
        self.screen_task.setText("Скриншот" if small else "Скриншот   Ctrl  ⇧  ↵")
        self.ask.setFixedWidth(113 if small else 162)
        self.screen_task.setFixedWidth(117 if small else 194)
        pad = 7 if tiny else 50
        self.end_space.setContentsMargins(pad, 0, pad, 0)
        self.bottom.setFixedHeight(47 if self.height() < 540 else 60)
        for box in self.labels:
            box.setFixedWidth(0 if tiny else 114)
        self.mode.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.shade.setGeometry(self.rect())
        height = min(557, self.height()-68)
        self.quick.setGeometry(self.width()-373, 56, 360, height)
        self.settings.setGeometry(self.rect().adjusted(9, 8, -9, -8))
        self.settings.compact(self.width() < 675)

    def resizeEvent(self, event):
        if hasattr(self, "settings"):
            self.place()
        super().resizeEvent(event)

    def paintEvent(self, event):
        paint_surface(self)

    def mouseDoubleClickEvent(self, event):
        if event.position().y() < 62:
            self.showNormal() if self.isMaximized() else self.showMaximized()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        x, y = event.position().x(), event.position().y()
        edges = Qt.Edge(0)
        if x <= 6:
            edges |= Qt.LeftEdge
        elif x >= self.width()-7:
            edges |= Qt.RightEdge
        if y <= 6:
            edges |= Qt.TopEdge
        elif y >= self.height()-7:
            edges |= Qt.BottomEdge
        if edges and not self.isMaximized():
            self.auto_height = False
            self.windowHandle().startSystemResize(edges)
        elif y < 62 or y > self.height()-60:
            self.windowHandle().startSystemMove()
