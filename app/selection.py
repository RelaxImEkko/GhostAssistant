"""Review one crop in memory before submitting any text."""
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout

from .startup import ocr_command
from .tasks import LANGUAGES, MAX_TEXT, ScreenTask
from .ui import DeviceList, button
from .window import label, row


def prepare(image):
    zoom = min(2, 3000 / image.width(), 2400 / image.height())
    scaled = image.scaledToWidth(max(1, round(image.width() * zoom)), Qt.SmoothTransformation)
    return scaled.convertToFormat(QImage.Format_ARGB32)


class TaskEditor(QDialog):
    RETAKE = 2
    ADD = 3

    def __init__(self, image, parent=None, *, task=None, multi=False, previous=None):
        super().__init__(parent)
        self.setWindowTitle("Реплика  •  Задача с экрана")
        self.setMinimumSize(550, 455)
        self.resize(790, 654 if image else 480)
        self.image = image if image is not None else QImage()
        self.prefix = previous.text + "\n\n" if previous else ""
        self.task = self.process = None
        self.closed = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(10)
        row(layout, label("Задача с экрана", "brand"), None, label("Локальная обработка", "status"))
        self.preview = QLabel()
        self.preview.setAccessibleName("Выделенный фрагмент")
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setMinimumHeight(78)
        self.scroll.setStyleSheet("QScrollArea {border:1px solid #343d50; border-radius:10px;}")
        self.scroll.setWidget(self.preview)
        layout.addWidget(self.scroll, 3)
        self.scroll.setVisible(not self.image.isNull())
        self.mode = DeviceList()
        self.mode.setAccessibleName("Язык распознавания")
        for name, tag in (("Авто · RU + EN", "auto"), ("Код · EN", "en-US"), ("Русский", "ru")):
            self.mode.addItem(name, tag)
        self.mode.setFixedSize(156, 32)
        self.mode.setVisible(not self.image.isNull())
        self.mode.currentIndexChanged.connect(self.recognize)
        self.counter = label("")
        self.counter.setMinimumWidth(103)
        row(layout, label("Условие и код", "section"), self.counter, None, self.mode)
        self.text = QPlainTextEdit()
        self.text.setAccessibleName("Проверенное условие")
        self.text.setStyleSheet('QPlainTextEdit {font: 15px "Consolas";}')
        self.text.setPlaceholderText("Вставьте условие или уточните задачу…")
        self.text.setTabStopDistance(4 * self.text.fontMetrics().horizontalAdvance(" "))
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        layout.addWidget(self.text, 4)
        self.status = label("В модель уйдёт только текст из поля выше.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.language = DeviceList()
        self.language.addItems(LANGUAGES)
        self.language.setAccessibleName("Язык решения")
        self.language.setFixedSize(128, 35)
        self.solve = button("send", "Решить", "Отправить проверенный текст   Ctrl+Enter", True)
        self.retake = button("screen", "Заново", "Выделить другую область")
        self.more = button("screen", "Добавить фрагмент", "Выделить ещё одну область")
        self.more.setVisible(multi)
        self.more.setAutoDefault(False)
        self.more.clicked.connect(self.add_fragment)
        layout.addWidget(self.more, 0, Qt.AlignLeft)
        cancel = QPushButton("Отмена")
        cancel.setFixedHeight(38)
        row(layout, label("Язык кода"), self.language, None, self.retake, cancel, self.solve)
        for btn in (self.solve, self.retake, cancel):
            btn.setAutoDefault(False)
        self.text.textChanged.connect(self.update_buttons)
        self.solve.clicked.connect(self.confirm)
        self.retake.clicked.connect(lambda: self.done(self.RETAKE))
        cancel.clicked.connect(self.reject)
        for key in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(key), self, activated=self.confirm)
        if task:
            self.text.setPlainText(task.text)
            self.language.setCurrentText(task.language)
        elif previous:
            self.language.setCurrentText(previous.language)
            self.text.setPlainText(previous.text)
        if not self.image.isNull():
            self.scale_preview()
            self.recognize()
        self.update_buttons()

    def scale_preview(self):
        if not self.image.isNull():
            width = max(410, self.width() - 68)
            pixmap = QPixmap.fromImage(self.image)
            if pixmap.width() > width:
                pixmap = pixmap.scaledToWidth(max(width, pixmap.width() // 2), Qt.SmoothTransformation)
            self.preview.setPixmap(pixmap)
            self.preview.adjustSize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.scale_preview()

    def update_buttons(self):
        value = self.text.toPlainText()
        self.counter.setText(f"{len(value)} / {MAX_TEXT}")
        self.counter.setStyleSheet("color:#ffa799;" if len(value) > MAX_TEXT else "")
        self.solve.setEnabled(not self.process and bool(value.strip()) and len(value) <= MAX_TEXT)
        self.more.setEnabled(self.solve.isEnabled() and len(value) + 2 < MAX_TEXT)
        self.mode.setEnabled(not self.process and not self.text.document().isModified())
        self.text.setReadOnly(self.process is not None)

    def recognize(self):
        if self.process or self.closed or self.image.isNull():
            return
        image = prepare(self.image)
        proc = self.process = QProcess(self)
        self.status.setText("Распознаю текст на этом компьютере…")
        self.update_buttons()
        proc.setWorkingDirectory(str(Path(__file__).resolve().parents[1]))
        proc.finished.connect(self.finished_ocr)
        proc.errorOccurred.connect(self.failed_ocr)
        QTimer.singleShot(16000, proc, proc.kill)
        proc.start(*ocr_command(image.width(), image.height(), self.mode.currentData()))
        proc.write(bytes(image.constBits()))
        proc.closeWriteChannel()

    def failed_ocr(self, error):
        if error == QProcess.FailedToStart:
            self.finished_ocr(1)

    def finished_ocr(self, code):
        if self.closed or not self.process:
            return
        proc, self.process = self.process, None
        result = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace") if not code else ""
        proc.deleteLater()
        self.text.setPlainText((self.prefix + result).rstrip())
        if code:
            self.status.setText("Не удалось запустить OCR. Проверьте языки Windows или введите текст вручную.")
        elif not result.strip():
            self.status.setText("Текст не найден. Выделите другую область или введите условие вручную.")
        else:
            self.status.setText("Сверьте числа, знаки и отступы. Модель получит только исправленный текст.")
        self.update_buttons()
        self.text.setFocus()

    def add_fragment(self):
        if self.more.isEnabled():
            self.task = ScreenTask(self.text.toPlainText(), self.language.currentText())
            self.done(self.ADD)

    def confirm(self):
        if self.solve.isEnabled():
            self.task = ScreenTask(self.text.toPlainText(), self.language.currentText())
            self.accept()

    def done(self, result):
        self.closed = True
        if self.process:
            self.process.kill()
            self.process.waitForFinished(1000)
            self.process = None
        self.preview.clear()
        self.image = QImage()
        self.text.clear()
        super().done(result)
