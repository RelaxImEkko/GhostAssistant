"""Quick audio controls and an in-window preferences panel."""
from PySide6.QtCore import Qt, QSize, QSettings
from PySide6.QtGui import QColor, QPainter, QGuiApplication
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

from .motion import animate, tween
from .ui import DeviceList, Meter, button, icon
from .engines import LOCAL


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
    return line


def rule(layout):
    separator = QFrame()
    separator.setObjectName("rule")
    separator.setFixedHeight(1)
    layout.addWidget(separator)


def action(symbol, text, tip, kind="flat", size=36):
    btn = button(symbol, text, tip)
    btn.setObjectName(kind)
    btn.setIconSize(QSize(19, 19))
    btn.setFixedHeight(size)
    if not text:
        btn.setFixedWidth(size)
    return btn


def selector(name):
    combo = DeviceList()
    combo.setAccessibleName(name)
    combo.setFixedHeight(36)
    combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    return combo


class Switch(QAbstractButton):
    def __init__(self, title, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setText(title)
        self.setAccessibleName(title)
        self.slide = tween(self, float(checked), 190)
        self.toggled.connect(lambda enabled: animate(self.slide, enabled))
        self.setFixedSize(44, 26)
        self.setFocusPolicy(Qt.StrongFocus)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor("#cddafa") if self.hasFocus() else Qt.NoPen)
        p.setOpacity(1 if self.isEnabled() else .4)
        progress = self.slide.currentValue()
        p.setBrush(QColor.fromRgbF(.32+.25*progress, .33+.34*progress, .36+.5*progress))
        p.drawRoundedRect(1, 1, 42, 24, 12, 12)
        p.setBrush(QColor("#fafcff"))
        p.drawEllipse(4 + round(18*progress), 4, 18, 18)
        p.end()


def setting(layout, title, control, hint=""):
    line = QHBoxLayout()
    line.setSpacing(12)
    description = QVBoxLayout()
    description.setSpacing(3)
    caption = label(title, "section")
    caption.setWordWrap(True)
    description.addWidget(caption)
    if hint:
        tip = label(hint)
        tip.setWordWrap(True)
        description.addWidget(tip)
    line.addLayout(description, 1)
    line.addWidget(control)
    layout.addLayout(line)
    return caption


def scroller():
    scroll = QScrollArea()
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    content = QWidget()
    scroll.setWidget(content)
    return scroll, QVBoxLayout(content)


class QuickPanel(QFrame):
    def __init__(self, owner):
        super().__init__(owner)
        self.setObjectName("quick")
        self.setFixedWidth(360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        scroll, body = scroller()
        layout.addWidget(scroll)
        body.setContentsMargins(1, 1, 5, 1)
        body.setSpacing(12)
        self.open_settings = action("gear", "  Настройки", "Открыть настройки", "settingsLink", 42)
        self.open_settings.clicked.connect(owner.show_settings)
        body.addWidget(self.open_settings)
        rule(body)
        owner.devices = selector("Выход звука")
        owner.microphones = selector("Мой микрофон для контекста")
        owner.monitor = selector("Монитор для выделения области")
        self.monitors = owner.monitor
        self.refresh_monitors()
        app = QGuiApplication.instance()
        app.screenAdded.connect(self.refresh_monitors)
        app.screenRemoved.connect(self.refresh_monitors)
        for text, combo in (("Наушники", owner.devices), ("Микрофон", owner.microphones),
                            ("Монитор", owner.monitor)):
            title = label(text, "section")
            title.setFixedWidth(105)
            row(body, title, combo)
        rule(body)
        self.prefs = QSettings(str(LOCAL / "view.ini"), QSettings.IniFormat)
        self.opacity = self.slider(body, "Прозрачность", "opacity", 40, 100, 90, "%", owner.set_opacity)
        self.font_size = self.slider(body, "Размер шрифта", "font", 11, 24, 14, "px", owner.chat.set_size)
        rule(body)
        owner.auto = Switch("Автоответы", True)
        owner.knowledge = Switch("База знаний", True)
        owner.knowledge.setToolTip("Использовать загруженное резюме и вакансию")
        owner.multi = Switch("Мульти-скриншот")
        owner.multi.setToolTip("Добавлять несколько выделенных фрагментов в одно условие")
        for control in (owner.auto, owner.knowledge, owner.multi):
            setting(body, control.text(), control)
        rule(body)
        self.quit = action("close", "  Закрыть приложение", "Закрыть приложение", "quit", 40)
        self.quit.setIcon(icon("close", "#ffb6ae"))
        self.quit.clicked.connect(owner.close)
        body.addWidget(self.quit)
        body.addStretch()
        self.hide()

    def slider(self, body, title, key, low, high, default, suffix, apply):
        value = label("")
        slider = QSlider(Qt.Horizontal)
        slider.setAccessibleName(title)
        slider.setRange(low, high)
        slider.setFixedHeight(21)
        line = QVBoxLayout()
        line.setSpacing(3)
        row(line, label(title, "section"), None, value)
        line.addWidget(slider)
        body.addLayout(line)

        def update(number):
            value.setText(f"{number}{suffix}")
            apply(number)
            self.prefs.setValue(key, number)

        slider.setValue(self.prefs.value(key, default, type=int))
        value.setText(f"{slider.value()}{suffix}")
        apply(slider.value())
        slider.valueChanged.connect(update)
        return slider

    def refresh_monitors(self, *_):
        current = self.monitors.currentData()
        self.monitors.clear()
        self.monitors.addItem(icon("monitor"), "Все мониторы", None)
        for i, screen in enumerate(QGuiApplication.screens(), 1):
            area = screen.geometry()
            self.monitors.addItem(icon("monitor"), f"{i}  ·  {area.width()} × {area.height()}", screen.name())
        self.monitors.setCurrentIndex(max(0, self.monitors.findData(current)))


class Preferences(QFrame):
    def __init__(self, owner):
        super().__init__(owner)
        self.setObjectName("settings")
        self.owner = owner
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.dismiss = action("close", "", "Закрыть настройки")
        self.dismiss.clicked.connect(owner.dismiss)
        header = row(layout, label("Настройки", "brand"), None, self.dismiss)
        header.setContentsMargins(22, 11, 16, 11)
        rule(layout)
        split = QHBoxLayout()
        split.setSpacing(0)
        layout.addLayout(split, 1)
        side = self.sidebar = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(196)
        nav = QVBoxLayout(side)
        nav.setSpacing(4)
        nav.setContentsMargins(10, 18, 10, 14)
        split.addWidget(side)
        self.pages = QStackedWidget()
        split.addWidget(self.pages, 1)
        self.group = QButtonGroup(self)
        for i, (symbol, text, make) in enumerate((
                ("gear", "Основные", self.general), ("person", "Профиль", self.profile),
                ("keys", "Горячие клавиши", self.keys), ("book", "Инструкция", self.help))):
            tab = action(symbol, "  " + text, text, "tab", 48)
            tab.setCheckable(True)
            tab.setChecked(i == 0)
            self.group.addButton(tab, i)
            nav.addWidget(tab)
            scroll, body = scroller()
            body.setSpacing(18)
            body.setContentsMargins(24, 24, 24, 28)
            make(body)
            body.addStretch()
            self.pages.addWidget(scroll)
        self.group.idClicked.connect(self.pages.setCurrentIndex)
        nav.addStretch()
        self.version = label("   Реплика   0.5.1")
        nav.addWidget(self.version)
        self.hide()

    def compact(self, small):
        self.sidebar.setFixedWidth(66 if small else 196)
        for btn in self.group.buttons():
            btn.setText("" if small else "  " + btn.accessibleName())
        self.version.setVisible(not small)

    def general(self, body):
        w = self.owner
        w.prompt_style = selector("Базовый промпт")
        w.prompt_style.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        w.prompt_style.addItems(("IT-собеседование", "Краткий ответ"))
        w.prompt_style.setFixedWidth(183)
        setting(body, "Базовый промпт", w.prompt_style, "Для технических ответов")
        body.addWidget(label("ЯЗЫК", "caption"))
        setting(body, "Язык ответов", label("Русский", "section"), "Локальные модели")
        body.addWidget(label("ЗВУК И ЭКРАН", "caption"))
        w.recognizer = selector("Распознавание речи")
        w.recognizer.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        w.recognizer.addItem("Русская речь  ·  GigaAM", True)
        w.recognizer.addItem("ИТ-термины  ·  Whisper", False)
        w.recognizer.setFixedWidth(218)
        setting(body, "Распознавание", w.recognizer)
        w.mic_status = label("Выкл.", "status")
        w.mic_meter = Meter()
        w.mic_meter.setFixedWidth(70)
        row(body, label("Микрофон", "section"), None, w.mic_meter, w.mic_status)
        setting(body, "Экран", label("По запросу", "status"), "Только выделенный фрагмент")
        w.refresh = button("refresh", "", "Обновить список устройств")
        w.demo = button("sound", "Пробный вопрос", "Тихо проиграть вопрос через выбранный выход и получить ответ")
        w.demo.clicked.connect(w.dismiss)
        row(body, w.refresh, w.demo, None)
        rule(body)
        body.addWidget(label("ОКНО", "caption"))
        setting(body, "Поверх других окон", label("Всегда", "status"))
        self.restore = QPushButton("Сбросить размеры")
        self.restore.setFixedHeight(36)
        self.restore.clicked.connect(w.reset_size)
        setting(body, "Размер окна", self.restore, "Потяните за край для изменения размера")
        self.minimize = QPushButton("Свернуть")
        self.minimize.setFixedHeight(36)
        self.minimize.clicked.connect(w.dismiss)
        self.minimize.clicked.connect(w.showMinimized)
        w.stop = button("stop", "Очистить сеанс", "Остановить и очистить сеанс")
        w.stop.clicked.connect(w.dismiss)
        row(body, self.minimize, w.stop, None)

    def profile(self, body):
        w = self.owner
        body.addWidget(label("ПРОФИЛЬ", "caption"))
        w.resume_button = button("resume", "Резюме", "Резюме, вакансия и мои ответы")
        w.resume_button.setCheckable(True)
        setting(body, "Резюме и вакансия", w.resume_button, "Загрузите файл или вставьте текст")
        rule(body)
        for text in ("Во вкладке «Мои ответы» можно проверить слова с микрофона.",
                     "Переключатель «База знаний» в быстром меню управляет использованием резюме и вакансии."):
            tip = label(text)
            tip.setWordWrap(True)
            body.addWidget(tip)

    def keys(self, body):
        w = self.owner
        body.addWidget(label("ГОРЯЧИЕ КЛАВИШИ", "caption"))
        for title, combo in (("Отправить запрос", "Ctrl + Enter"), ("Скриншот", "Ctrl + Shift + Enter"),
                             ("Предыдущая подсказка", "Ctrl + ←"), ("Следующая подсказка", "Ctrl + →"),
                             ("Прокрутка вверх", "Ctrl + ↑"), ("Прокрутка вниз", "Ctrl + ↓"),
                             ("Слушать / пауза", "Ctrl + Shift + S"), ("Отменить запрос", "Esc")):
            setting(body, title, label(combo))
        rule(body)
        body.addWidget(label("ИЗ ДРУГИХ ПРИЛОЖЕНИЙ", "caption"))
        self.bindings = []
        for name in ("Спросить", "Слушать / пауза", "Отменить", "Скриншот"):
            shortcut = label("")
            self.bindings.append(shortcut)
            setting(body, name, shortcut)
        w.keys = button("keys", "Изменить сочетания", "Горячие клавиши")
        body.addWidget(w.keys)

    def help(self, body):
        body.addWidget(label("ИНСТРУКЦИЯ", "caption"))
        for title, tip in (("Начало разговора", "Выберите наушники в меню и нажмите ▶. Микрофон включается отдельно и даёт контекст для следующих ответов."),
                           ("Спросить", "Включите звук и нажмите «Спросить» после вопроса или введите текст и нажмите Ctrl+Enter. Enter добавляет строку."),
                           ("Скриншот", "Выделите условие, проверьте текст и нажмите «Решить». При мульти-скриншоте можно добавить ещё один фрагмент."),
                           ("История", "Листайте ответы стрелками внизу. Нажмите на счётчик, чтобы выбрать вопрос. Карандаш вернёт вопрос в строку ввода."),
                           ("Управление окном", "Перетащите окно за верхний край или дважды нажмите на свободное место вверху, чтобы развернуть его. Esc закрывает настройки.")):
            body.addWidget(label(title, "section"))
            detail = label(tip)
            detail.setWordWrap(True)
            body.addWidget(detail)
