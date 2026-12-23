import unittest
from unittest.mock import patch

from app.profile import Profile
from app.session import Session
from app.tasks import ScreenTask, code_block, MAX_TEXT


class Tasks(unittest.TestCase):
    def test_only_confirmed_text_reaches_model_without_candidate_context(self):
        worker = Session()
        task = ScreenTask("Что вы сделали?\nif x <= 2:\n    return x", "Python")
        ident = worker.replace(task)
        events = []
        worker.update.connect(lambda *args: events.append(args))
        with patch("app.session.stream_answer", return_value=[(0, "Идея"), (1, "…")]) as llm:
            worker.respond(ident, task, "", "local", profile=Profile("Секретное резюме", spoken=("Мои слова",)))
        self.assertIn(task.text, llm.call_args.args[1])
        self.assertNotIn("Секретное", str(llm.call_args))
        self.assertNotIn("Мои слова", str(llm.call_args))
        for label in ["Идея", "Код", "Сложность", "Крайние случаи", "Python"]:
            self.assertIn(label, str(llm.call_args))
        self.assertEqual(events, [(ident, "piece", "Идея"), (ident, "piece", "…"), (ident, "done", "")])

    def test_cancel_during_solution(self):
        worker = Session()
        task = ScreenTask("Найти минимум.")
        ident = worker.replace(task)
        events = []
        worker.update.connect(lambda *args: events.append(args))
        def delayed(*_, **kwargs):
            yield 1, "начало"
            worker.replace()
            yield 2, "продолжение"
        with patch("app.session.stream_answer", delayed):
            worker.respond(ident, task, "", "")
        self.assertEqual(events, [(ident, "piece", "начало")])

    def test_copy_only_a_complete_code_block(self):
        code = "def f(x):\n    return x + 1"
        self.assertEqual(code_block("Код\n```python\n" + code + "\n```\nСложность"), code)
        self.assertFalse(code_block("Код\n```py\n" + code))

    def test_never_silently_truncate_the_condition(self):
        for text in ["  \n", "я" * (MAX_TEXT + 1)]:
            with self.assertRaises(ValueError):
                ScreenTask(text)
