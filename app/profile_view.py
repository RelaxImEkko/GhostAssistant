from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QPlainTextEdit,
                               QPushButton, QTabWidget, QVBoxLayout)

from .imports import MAX_CHARS, ImportProblem, read_document
from .profile import PROFILE_PATH, Profile, save_profile
from .questions import SPOKEN_LIMIT
from .window import label, row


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
        super().__init__(parent)
        self.path = path
        self.profile = profile
        self.original_words = tuple(spoken)
        self.reader = None
        self.setWindowTitle("Реплика  •  Резюме и контекст")
        self.resize(690, 610)
        self.setMinimumSize(540, 480)
        self.setStyleSheet("""
            QTabWidget::pane { border: none; }
            QTabBar::tab { background: #2b3146; padding: 9px 16px; color: #c0c6de; }
            QTabBar::tab:selected { background: #405279; color: #f0f3ff; border-bottom: 2px solid #aebfe8; }
            QCheckBox { color: #e2e8f4; }
            QPlainTextEdit { font-size: 15px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        row(layout, label("Резюме и контекст", "brand"), None, label("Только на этом компьютере", "status"))
        self.hint = label("")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.tabs = QTabWidget()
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
        self.remember = QCheckBox("Сохранять резюме и вакансию между запусками")
        self.remember.setChecked(path.exists())
        self.privacy = label("")
        self.privacy.setWordWrap(True)
        layout.addWidget(self.remember)
        layout.addWidget(self.privacy)
        cancel = QPushButton("Отмена")
        self.apply = QPushButton("Применить")
        self.apply.setObjectName("primary")
        row(layout, None, cancel, self.apply)
        for button in (self.upload, self.reset, cancel, self.apply):
            button.setFixedHeight(38)
            button.setAutoDefault(False)
            button.setCursor(Qt.PointingHandCursor)
        self.tabs.currentChanged.connect(self.refresh)
        self.remember.toggled.connect(self.update_privacy)
        self.upload.clicked.connect(self.choose)
        self.reset.clicked.connect(lambda: self.tabs.currentWidget().clear())
        self.apply.clicked.connect(self.commit)
        cancel.clicked.connect(self.reject)
        self.refresh()
        self.update_privacy()

    def editor(self, title, text, tip):
        field = QPlainTextEdit()
        field.setAccessibleName(title)
        field.setPlaceholderText(tip)
        field.setPlainText(text)
        field.textChanged.connect(self.refresh)
        self.tabs.addTab(field, title)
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
