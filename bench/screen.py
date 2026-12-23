"""Synthetic fixtures only. No desktop reads, no code execution."""
import sys
import time
from threading import Event

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.answers import stream_answer
from app.engines import answer_engine
from app.selection import TaskEditor
from app.tasks import ScreenTask, TASK_INSTRUCTIONS, TASK_TOKENS

SAMPLES = (
    "Найдите сумму двух чисел от 1 до 100",
    "Верните индекс первого элемента массива",
    "if x <= 10:\n    return 42",
    "SELECT id FROM users WHERE age >= 18",
    "Найдите максимум\ndef solve(nums):\n    return max(nums)",
)
PROBLEMS = (
    "Напишите функцию is_palindrome(s). Проверьте, читается ли строка одинаково в обе стороны. "
    "Учитывайте все символы. Пустая строка считается палиндромом.",
    "Напишите функцию first_unique(s). Верните индекс первого неповторяющегося символа строки, "
    "начиная с нуля. Если такого нет, верните -1.",
    "Напишите функцию two_sum(nums, target). Верните два различных индекса элементов, сумма которых "
    "равна target. Если решений нет, верните пустой список. Требуется линейное время.",
)


def sample(text, dark=False):
    image = QImage(800, 44 * len(text.splitlines()) + 38, QImage.Format_ARGB32)
    image.fill(Qt.black if dark else Qt.white)
    p = QPainter(image)
    p.setFont(QFont("Consolas", 16))
    p.setPen(Qt.white if dark else Qt.black)
    for i, line in enumerate(text.splitlines()):
        p.drawText(24, 43 + 44*i, line)
    p.end()
    return image


def check_ocr():
    app = QApplication.instance() or QApplication([])
    for i, text in enumerate(SAMPLES):
        start = time.monotonic()
        editor = TaskEditor(sample(text, i in (2, 4)))
        while editor.process and time.monotonic() - start < 18:
            app.processEvents()
            time.sleep(.005)
        actual = editor.text.toPlainText()
        print(i, "exact", actual == text, round(time.monotonic() - start, 2), repr(actual), flush=True)
        editor.reject()


def solutions(url):
    for text in PROBLEMS:
        task = ScreenTask(text, "Python")
        start = time.perf_counter()
        result = list(stream_answer(url, task.prompt, TASK_INSTRUCTIONS, TASK_TOKENS))
        print("first/total", round(result[0][0]-start, 2), round(result[-1][0]-start, 2), flush=True)
        print("".join(p for _, p in result), flush=True)


if __name__ == "__main__":
    if "--solutions" in sys.argv:
        with answer_engine(Event()) as (url, _, _):
            solutions(url)
    else:
        check_ocr()
