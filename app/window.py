from PySide6.QtCore import QEvent, Qt, Signal, QTimer, QSize
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from .chat import ChatHistory
from .controls import Preferences, QuickPanel, action, label, row
from .hotkeys import DEFAULTS, LOCAL_KEYS, chord, display
from .motion import install_motion, position_popup
from .theme import STYLE, paint_surface
from .ui import ActionMenu as QMenu, Dots, INK, icon, text_menu


class QuestionEdit(QPlainTextEdit):
    command = Signal(str)

    def contextMenuEvent(self, event):
        text_menu(self, event)

    def keyPressEvent(self, event):
        text = chord(event)
        if text in self.shortcuts:
            name = self.shortcuts[text]
            editing = (not self.document().isEmpty() and name in ("previous", "next")
                       and text in ("Ctrl+Left", "Ctrl+Right"))
            if not editing:
                self.command.emit(name)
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
        self.chat.changed.connect(self.page_changed)
        self.page_changed(0, 0)
        self.commands = {
            "previous": self.previous.click, "next": self.next_page.click,
            "up": lambda: self.scroll(-1), "down": lambda: self.scroll(1),
            "screen": self.screen_task.click, "pause": self.listen.click,
            "submit": self.submit_line, "menu": self.toggle_menu,
            "cancel": lambda: self.dismiss() or self.cancel.click(),
        }
        self.shortcuts = {}
        for name in LOCAL_KEYS:
            shortcut = QShortcut(self)
            shortcut.activated.connect(lambda key=name: self.run_command(key))
            self.shortcuts[name] = shortcut
        self.close_panel = QShortcut(QKeySequence("Esc"), self, activated=self.dismiss)
        self.question.command.connect(self.run_command)
        self.set_shortcuts(DEFAULTS)
        self.place()

    def run_command(self, name):
        if self.shade.isHidden() or name in ("menu", "cancel"):
            self.commands[name]()

    def set_shortcuts(self, values):
        self.bindings = values.copy()
        self.question.shortcuts = {values[key]: key for key in LOCAL_KEYS}
        for name, binding in values.items():
            self.settings.bindings[name].set_binding(binding)
            if name in self.shortcuts:
                keys = [QKeySequence(binding)]
                if binding.endswith("Enter"):
                    keys.append(QKeySequence(binding.replace("Enter", "Return")))
                self.shortcuts[name].setKeys(keys)
        self.close_panel.setEnabled(values["cancel"] != "Esc")
        send = display(values["submit"])
        self.question.setPlaceholderText(f"Введите запрос вручную...   ·   {send}")
        self.settings.ask_help.setText(f"Включите звук и нажмите «Спросить» после вопроса или введите текст и нажмите {send}. Enter добавляет строку.")
        self.menu_button.setToolTip("Быстрые настройки   " + display(values["menu"]))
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
        self.menu_button.setFocusPolicy(Qt.NoFocus)
        self.menu_button.installEventFilter(self)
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
        self.question.setAccessibleName("Введите запрос вручную...")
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
        self.previous = QPushButton(icon("previous"), "")
        self.counter = QPushButton()
        self.next_page = QPushButton(icon("next"), "")
        for b, tip in ((self.previous, "Предыдущая подсказка"), (self.counter, "История вопросов"),
                       (self.next_page, "Следующая подсказка")):
            b.setObjectName("counter" if b == self.counter else "nav")
            b.setFixedSize(68 if b == self.counter else 32, 32)
            b.setIconSize(QSize(18, 18))
            b.setAccessibleName(tip)
            b.setToolTip(tip)
        self.previous.clicked.connect(lambda: self.chat.go(self.chat.index-1))
        self.next_page.clicked.connect(lambda: self.chat.go(self.chat.index+1))
        self.counter.clicked.connect(self.show_history)
        left = QHBoxLayout()
        right = QHBoxLayout()
        self.actions = QHBoxLayout()
        self.actions.setSpacing(4)
        left.addLayout(self.actions)
        self.show_question = action("chat", "", "Показать текст вопроса", "messageAction", 26)
        self.show_question.setCheckable(True)
        self.show_question.setFixedSize(28, 26)
        self.show_question.toggled.connect(self.toggle_question)
        left.addWidget(self.show_question)
        left.addStretch()
        left.addWidget(self.mode)
        right.addWidget(self.timing)
        right.addStretch()
        bar.addLayout(left, 1)
        bar.addSpacing(9)
        bar.addWidget(self.previous)
        bar.addSpacing(4)
        bar.addWidget(self.counter)
        bar.addSpacing(4)
        bar.addWidget(self.next_page)
        bar.addSpacing(9)
        bar.addLayout(right, 1)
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

    def toggle_question(self, visible):
        self.chat.show_source(visible)
        caption = "Скрыть текст вопроса" if visible else "Показать текст вопроса"
        self.show_question.setAccessibleName(caption)
        self.show_question.setToolTip(caption)

    def page_changed(self, current, total):
        if self.auto_height and self.shade.isHidden() and not self.isMaximized():
            self.adjust_height(bool(total))
        self.counter.setText(f"{current}/{total}")
        self.counter.setEnabled(bool(total))
        self.previous.setEnabled(current > 1)
        self.next_page.setEnabled(current < total)
        source = self.chat.pages[current-1][0] if current else None
        self.show_question.setVisible(bool(source and not source.task))
        self.show_question.setChecked(bool(source and not source.isHidden()))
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
        if hasattr(self, "quick"):
            self.quick.setWindowOpacity(value / 100)

    def eventFilter(self, obj, event):
        if obj is self.menu_button and event.type() == QEvent.Leave:
            self.menu_button.custom_hover = False
        return super().eventFilter(obj, event)

    def clear_menu_button(self):
        self.menu_button.clearFocus()
        self.menu_button.custom_hover = self.menu_button.underMouse()
        layer = getattr(self.menu_button, "hover_layer", None)
        if layer:
            layer.clear()

    def dismiss(self):
        if self.shade.isHidden() and self.quick.isHidden():
            return False
        self.quick.hide()
        self.settings.hide()
        self.shade.hide()
        self.body.setEnabled(True)
        if self.auto_height and not self.isMaximized():
            self.adjust_height(bool(self.chat.pages))
        self.clear_menu_button()
        return True

    def toggle_menu(self):
        if not self.dismiss():
            self.quick.open_at(self)

    def show_settings(self):
        self.quick.hide()
        if self.auto_height and not self.isMaximized():
            self.adjust_height(True)
        self.body.setEnabled(False)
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
        for button, title, command, compact_width, normal_width in (
                (self.ask, "Спросить", "submit", 113, 162),
                (self.screen_task, "Скриншот", "screen", 117, 194)):
            shortcut = display(self.bindings[command]).replace("Shift", "⇧").replace("Enter", "↵").replace("+", "  ")
            caption = title + "   " + shortcut
            width = max(normal_width, button.fontMetrics().horizontalAdvance(caption)+30)
            button.setText(title if small or width > 220 else caption)
            button.setFixedWidth(compact_width if small else min(220, width))
        pad = 7 if tiny else 50
        self.end_space.setContentsMargins(pad, 0, pad, 0)
        self.bottom.setFixedHeight(47 if self.height() < 540 else 60)
        self.mode.setMaximumWidth(0 if tiny else 114)
        self.timing.setMaximumWidth(0 if tiny else 114)
        self.mode.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.shade.setGeometry(self.rect())
        self.settings.setGeometry(self.rect().adjusted(9, 8, -9, -8))
        self.settings.compact(self.width() < 675)

    def resizeEvent(self, event):
        if hasattr(self, "settings"):
            self.place()
        super().resizeEvent(event)

    def paintEvent(self, event):
        paint_surface(self)

    def contextMenuEvent(self, event):
        if self.shade.isHidden() and event.pos().y() < self.question.mapTo(self, self.question.rect().topLeft()).y():
            menu = QMenu(self)
            menu.setObjectName("windowActions")
            menu.addAction(icon("minus"), "Свернуть", self.showMinimized)
            menu.addAction(icon("close"), "Закрыть", self.close)
            menu.popup(event.globalPos())
            event.accept()
        else:
            super().contextMenuEvent(event)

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
