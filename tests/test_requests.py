import unittest
from unittest.mock import patch

from app.profile import Profile
from app.session import Session


class RequestChecks(unittest.TestCase):
    def setUp(self):
        self.worker = Session()
        self.events = []
        self.worker.update.connect(lambda *args: self.events.append(args))

    def submit(self, text, response):
        ident = self.worker.replace(text)
        with patch("app.session.stream_answer", return_value=[(0, response)]) as gen:
            self.worker.respond(ident, text, "", "local", profile=Profile("Создал каталог книг."))
        self.assertEqual(self.events[-1], (ident, "done", ""))
        result = "".join(v for i, t, v in self.events if i == ident and t == "piece")
        return gen, result

    def test_code_fix_keeps_multiline_source(self):
        source = ("Напиши правильный код\n\n# class ListNode:\nclass Solution:\n"
                  "    def addTwoNumbers(self, l1, l2):\n        dummy_head = ListNode(0)\n"
                  "    current = dummy_head\n    while l1 or l2:\n        return dummy_head.next")
        code = ("```python\nclass Solution:\n    def addTwoNumbers(self, l1, l2):\n"
                "        return l1 if l2 is None else l2\n```")
        for detailed in (False, True):
            self.worker.detailed = detailed
            gen, result = self.submit(source, code)
            gen.assert_called_once()
            self.assertIn(source, gen.call_args.args[1])
            self.assertIn("```", gen.call_args.kwargs["instructions"])
            self.assertGreaterEqual(gen.call_args.kwargs["max_tokens"], 700)
            self.assertEqual(result, code)

    def test_direct_output_instead_of_interview_sections(self):
        for text in (
            "Составь письмо рекрутеру о переносе встречи.",
            "Сравни два подхода в таблице, только две строки.",
            "Переведи на английский. Где вы работаете? Когда вы начали?",
            "Можешь, пожалуйста, написать SQL-запрос для подсчёта заказов?",
            "Мне нужен план подготовки к собеседованию на три дня.",
            "Хочу, чтобы ты переписал эту фразу проще.\nОбновление было осуществлено.",
            "Как решить эту задачу? Напиши только код на Python.",
            "Вот мой код, исправь его\ndef x():\nreturn 1",
            "Нужно исправить ошибку\ndef square(x):\nreturn x*x",
            "Отсортируй числа 3, 5, 1. Верни только JSON.",
            "Сделай краткое резюме текста ниже.\nОбсудили релиз. Перенесли на май.",
            "Please fix this function:\nfunction inc(x) { return x - 1; }",
            "def square(x):\n    return x+x\nИсправь ошибку.",
        ):
            with self.subTest(text=text):
                # Coding requests must now include a real code block to finish.
                response = "Результат"
                if "SQL-запрос" in text:
                    response = "SELECT COUNT(*) FROM orders;"
                elif "function inc" in text:
                    response = "```js\nfunction inc(x) { return x + 1; }\n```"
                elif "def x()" in text:
                    response = "def x():\n    return 1"
                elif "def " in text or "код на Python" in text:
                    response = "def square(x):\n    return x*x"
                gen, result = self.submit(text, response)
                gen.assert_called_once()
                self.assertIn(text, gen.call_args.args[1])
                self.assertNotIn("каталог книг", str(gen.call_args))
                self.assertEqual(result, response)

    def test_interview_questions_keep_their_format(self):
        for text in ("Что такое связный список?", "Как написать запрос на SQL?",
                     "Объясни, как работает Python.", "Почему код выдаёт ошибку?",
                     "Что делает этот код?\ndef f(x):\n    return x + 1"):
            gen, result = self.submit(text, "Ответ")
            self.assertEqual(gen.call_count, 2)
            self.assertIn("Подробный ответ", result)
            self.assertNotIn("фреймворка", gen.call_args_list[0].kwargs["instructions"])

    def test_cancel_stops_direct_output(self):
        def generate(*args, **kwargs):
            yield 0, "Начало"
            self.worker.replace()
            yield 1, "Лишнее"
        request = "Напиши поздравление"
        ident = self.worker.replace(request)
        with patch("app.session.stream_answer", generate):
            self.worker.respond(ident, request, "", "local")
        self.assertEqual(self.events, [(ident, "piece", "Начало")])
