from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFileDialog, QPlainTextEdit,
                               QPushButton, QStackedWidget, QVBoxLayout)

from .imports import MAX_CHARS, ImportProblem, read_document
from .profile import PROFILE_PATH, Profile, save_profile
from .questions import SPOKEN_LIMIT
from .controls import Switch, action, label, row, rule
from .motion import install_motion
from .theme import STYLE, paint_surface
from .ui import text_menu


class ProfileText(QPlainTextEdit):
    def contextMenuEvent(self, event):
        text_menu(self, event)


class DocumentReader(QThread):
    def __init__(self, path, parent):
        super().__init__(parent)
        self.path = path
        self.text = self.error = ""

    def run(self):
        try:
            self.text = read_document(self.path)
        except ImportProblem as exc:
            self.error = str(exc)


class ProfileDialog(QDialog):
    def __init__(self, profile, spoken, parent=None, *, path=PROFILE_PATH):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        install_motion()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("profile")
        self.path = path
        self.profile = profile
        self.original_words = tuple(spoken)
        self.reader = None
        self.setWindowTitle("Реплика  •  Резюме и контекст")
        self.resize(690, min(610, self.screen().availableGeometry().height() - 12))
        self.setMinimumSize(540, 480)
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(21, 12, 21, 18)
        layout.setSpacing(11)
        self.dismiss = action("close", "", "Закрыть профиль")
        self.dismiss.setAutoDefault(False)
        self.dismiss.clicked.connect(self.reject)
        row(layout, label("Резюме и контекст", "brand"), None, label("Только на этом компьютере", "status"),
            self.dismiss)
        rule(layout)
        self.hint = label("")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.tabs = QStackedWidget()
        self.sections = QButtonGroup(self)
        buttons = []
        for i, title in enumerate(("Резюме", "Вакансия", "Мои ответы")):
            tab = QPushButton(title)
            tab.setObjectName("sectionTab")
            tab.setFixedHeight(36)
            tab.setCheckable(True)
            tab.setChecked(i == 0)
            tab.setAutoDefault(False)
            self.sections.addButton(tab, i)
            buttons.append(tab)
        self.sections.idClicked.connect(self.tabs.setCurrentIndex)
        row(layout, *buttons, None)
        self.resume = self.editor("Резюме", profile.resume, "Загрузите файл или вставьте текст резюме…")
        self.vacancy = self.editor("Вакансия", profile.vacancy, "Необязательно. Вставьте описание вакансии…")
        self.words = self.editor("Мои ответы", "\n".join(self.original_words), "Здесь появятся ваши фразы с микрофона.")
        layout.addWidget(self.tabs, 1)
        self.upload = QPushButton("Загрузить файл…")
        self.reset = QPushButton("Очистить вкладку")
        self.counter = label("")
        row(layout, self.upload, self.reset, None, self.counter)
        self.message = label("")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.remember = Switch("Сохранять резюме и вакансию между запусками", path.exists())
        self.privacy = label("")
        self.privacy.setWordWrap(True)
        rule(layout)
        row(layout, label(self.remember.text(), "section"), None, self.remember)
        layout.addWidget(self.privacy)
        cancel = QPushButton("Отмена")
        self.apply = QPushButton("Применить")
        self.apply.setObjectName("primary")
        row(layout, None, cancel, self.apply)
        for button in (self.upload, self.reset, cancel, self.apply):
            button.setFixedHeight(38)
            button.setAutoDefault(False)
        self.tabs.currentChanged.connect(self.refresh)
        self.remember.toggled.connect(self.update_privacy)
        self.upload.clicked.connect(self.choose)
        self.reset.clicked.connect(lambda: self.tabs.currentWidget().clear())
        self.apply.clicked.connect(self.commit)
        cancel.clicked.connect(self.reject)
        self.refresh()
        self.update_privacy()

    def paintEvent(self, event):
        paint_surface(self)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            x, y = event.position().x(), event.position().y()
            edges = Qt.Edge(0)
            if x < 6:
                edges |= Qt.LeftEdge
            elif x >= self.width()-6:
                edges |= Qt.RightEdge
            if y < 6:
                edges |= Qt.TopEdge
            elif y >= self.height()-6:
                edges |= Qt.BottomEdge
            if edges:
                self.windowHandle().startSystemResize(edges)
                return
            if y < 60:
                self.windowHandle().startSystemMove()
                return
        super().mousePressEvent(event)

    def editor(self, title, text, tip):
        field = ProfileText()
        field.setAccessibleName(title)
        field.setPlaceholderText(tip)
        field.setPlainText(text)
        field.textChanged.connect(self.refresh)
        self.tabs.addWidget(field)
        return field

    def refresh(self):
        index = self.tabs.currentIndex()
        self.hint.setText((
            "Проверьте текст перед применением. Оставьте опыт, проекты и результаты. Контакты можно убрать.",
            "Требования работодателя помогут выбрать тему ответа. Они не подтверждают ваш опыт.",
            "Проверьте распознавание и при необходимости исправьте текст. Каждая строка — отдельный ответ."
        )[index])
        self.upload.setVisible(index != 2)
        text = self.tabs.currentWidget().toPlainText()
        self.counter.setText(f"{len(text.splitlines())} / {SPOKEN_LIMIT} фраз" if index == 2
                             else f"{len(text):,} / 60 000 символов".replace(",", " "))
        self.message.setText("Мои ответы хранятся в памяти до остановки сеанса." if index == 2
                             else "Поддерживаются TXT, DOCX и PDF с текстовым слоем до 12 МБ.")

    def update_privacy(self):
        if self.remember.isChecked():
            text = "Текст сохранится в файле .local/profile.json без шифрования. Фразы с микрофона в него не попадут."
        elif self.path.exists():
            text = "При применении сохранённая копия удалится. Исходный документ останется на месте."
        else:
            text = "Резюме и вакансия останутся в памяти до закрытия приложения."
        self.privacy.setText(text)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите документ", "",
                                              "Документы (*.pdf *.docx *.txt)")
        if path:
            self.read(path)

    def read(self, path):
        self.reader = DocumentReader(path, self)
        self.reader.finished.connect(self.loaded)
        self.message.setText("Читаю документ…")
        self.setEnabled(False)
        self.reader.start()

    def loaded(self):
        self.setEnabled(True)
        if self.reader.error:
            self.message.setText(self.reader.error)
        else:
            self.tabs.currentWidget().setPlainText(self.reader.text)
            self.message.setText("Документ прочитан. Проверьте текст и нажмите «Применить».")
        self.reader.deleteLater()
        self.reader = None

    def reject(self):
        if self.reader is None:
            super().reject()

    def commit(self):
        profile = Profile(self.resume.toPlainText().strip(), self.vacancy.toPlainText().strip())
        if max(len(profile.resume), len(profile.vacancy)) > MAX_CHARS:
            self.message.setText("Сократите резюме и вакансию до 60 000 символов каждое.")
            return
        words = [s.strip() for s in self.words.toPlainText().splitlines() if s.strip()]
        if len(words) > SPOKEN_LIMIT or any(len(s) > 1200 for s in words):
            self.message.setText(f"Оставьте до {SPOKEN_LIMIT} ответов по 1200 символов в каждой строке.")
            return
        try:
            save_profile(profile, self.remember.isChecked(), self.path)
        except OSError:
            self.message.setText("Не удалось обновить сохранённую копию. Проверьте доступ к папке .local.")
            return
        self.profile = profile
        self.edited = words if tuple(words) != self.original_words else None
        self.accept()
