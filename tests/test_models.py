import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

from app import engines
from app.profile import Profile
from app.questions import Dialogue, QuestionGroup, coding_task, expects_answer, task_conditions
from app.session import Session, SpokenQuestion


class Models(unittest.TestCase):
    def test_instruct_is_the_default_and_optional_files_are_discovered(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            model = folder / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
            model.write_bytes(b"x")
            extra = folder / "comparison"
            extra.mkdir()
            (extra / "Qwen3.5-4B-Q4_K_M.gguf").write_bytes(b"x")
            (folder / "Qwen3-4B-Q4_K_M.gguf").touch()
            with (patch("app.engines.model_folders", return_value=[folder]),
                  patch("app.engines.nvidia_device", return_value="GPU"),
                  patch("app.engines.serving") as serve):
                self.assertEqual(set(engines.available_models()), {"instruct-2507", "qwen3.5"})
                engines.answer_engine()
                self.assertEqual(serve.call_args.args[1], model)
                with self.assertRaises(ValueError):
                    engines.answer_engine(model_id="../custom")

    def test_switch_unloads_before_reload_and_recovers_from_a_bad_model(self):
        session = Session()
        attempts, active, ready = [], [], []

        @contextmanager
        def start(shutdown, model_id):
            self.assertFalse(active)
            attempts.append(model_id)
            if model_id == "qwen3.5":
                raise RuntimeError("unavailable")
            active.append(model_id)
            try:
                yield "llm", Mock(), 0
            finally:
                active.pop()

        def wait(stt, llm):
            ready.append(session.active_model)
            if len(ready) == 1:
                session.switch_model("qwen3")
            elif len(ready) == 2:
                session.switch_model("qwen3.5")
            else:
                session.shutdown.set()

        with (patch("app.session.answer_engine", start), patch("app.session.stream_answer", return_value=[]),
              patch.object(session, "listen", wait)):
            session.serve_models("stt", Mock())
        self.assertEqual(attempts, ["instruct-2507", "qwen3", "qwen3.5", "qwen3"])
        self.assertEqual(ready, ["instruct-2507", "qwen3", "qwen3"])
        self.assertTrue(session.model_warning)
        self.assertFalse(active)

    def test_hybrid_skips_normal_speech_and_only_corrects_confirmed_terms(self):
        s = Session()
        s.russian = Mock()
        with patch("app.session.recognize") as whisper:
            for text in ("Ты живая вообще?", "Я работал в команде 17 месяцев.", "Что такое SQL?"):
                s.russian.recognize.return_value = text
                self.assertEqual(s.transcribe(b"x", "hybrid"), text)
            whisper.assert_not_called()
            s.russian.recognize.return_value = "Чем Лев Джайн отличается от Инерджайн?"
            whisper.return_value = "Чем LEFT JOIN отличается от INNER JOIN?"
            self.assertEqual(s.transcribe(b"x", "hybrid"), whisper.return_value)
            whisper.assert_called_once()
            s.russian.recognize.return_value = "Заменить инерджайн на лефт?"
            whisper.return_value = "Заменить INNER JOIN на LEFT JOIN?"
            self.assertEqual(s.transcribe(b"x", "hybrid"), whisper.return_value)
            s.russian.recognize.return_value = "Мы не использовали Докер 17 месяцев."
            whisper.return_value = "Мы использовали Docker 7 месяцев и Redis."
            self.assertEqual(s.transcribe(b"x", "hybrid"), "Мы не использовали Docker 17 месяцев.")
            for whisper.return_value in ("", "Просто Redis", "Docker Docker Docker"):
                self.assertEqual(s.transcribe(b"x", "hybrid"), s.russian.recognize.return_value)
            whisper.side_effect = TimeoutError()
            self.assertEqual(s.transcribe(b"x", "hybrid"), s.russian.recognize.return_value)

    def test_hybrid_survives_giga_error(self):
        s = Session()
        s.russian = Mock()
        s.russian.recognize.side_effect = RuntimeError("GigaAM failed")
        with patch("app.session.recognize", return_value="Как работает Redis?"):
            self.assertEqual(s.transcribe(b"data", "hybrid"), "Как работает Redis?")

    def test_code_intent_is_separate_from_discussion(self):
        for text in ("В Python есть список, как убрать дубликаты, сохранив исходный порядок.",
                     "Как в Python развернуть связный список?",
                     "Как на Java написать функцию, которая перевернёт строку?",
                     "Реализуйте бинарный поиск.", "Нужна функция для подсчёта символов.",
                     "Дан массив целых чисел. Требуется найти два наибольших.",
                     "Given an array of integers, return the indices of two numbers.",
                     "Напишите SQL-запрос для подсчёта заказов."):
            self.assertTrue(coding_task(text), text)
            self.assertTrue(expects_answer(text), text)
        for text in ("Что такое SQL?", "Писали ли вы код на Python?", "Составь список вопросов",
                     "Объясните, как работает бинарный поиск.",
                     "Что делает этот код?\ndef f(items):\n    return list(items)"):
            self.assertFalse(coding_task(text), text)
        d = Dialogue()
        self.assertIsNone(d.hear(1, "Дан массив целых чисел."))
        self.assertIsNotNone(d.hear(3, "Найдите два наибольших."))

    def test_long_context_keeps_candidate_labels_on_truncation(self):
        d = Dialogue()
        d.hear(1, "Личное " * 80, microphone=True)
        d.hear(2, "Дан массив чисел. " * 26)
        conditions = task_conditions(d.background(False))
        self.assertNotIn("Личное", conditions)
        self.assertIn("массив", conditions)

    def test_it_coding_tasks_through_automatic_and_manual_audio(self):
        s = Session()
        d = Dialogue()
        self.assertIsNone(d.hear(0, "Реализуйте функцию на Python", microphone=True))
        self.assertIsNone(d.hear(1, "Дан массив чисел."))
        group = d.hear(2, "Верните индексы двух элементов с заданной суммой.")
        self.assertIsInstance(group, QuestionGroup)
        group = d.hear(3, "А можно за один проход?")
        for content in (group, "Дана строка. Найдите длину самой длинной подстроки без повторений.",
                        QuestionGroup(("Как написать функцию на Python для проверки палиндрома?",)),
                        SpokenQuestion(b"wav", "Таблица orders содержит поле user_id.")):
            output = "SELECT COUNT(*) FROM orders" if isinstance(content, SpokenQuestion) else "def f(x):\n    return x"
            with self.subTest(content=content), patch.object(s, "transcribe", return_value="Напишите SQL-запрос для подсчёта заказов."), patch("app.session.stream_answer", return_value=[(0, output)]) as gen:
                s.respond(s.replace(content), content, "", "local", profile=Profile("Личные данные"))
                gen.assert_called_once()
                self.assertIn("```", gen.call_args.kwargs["instructions"])
                self.assertNotIn("Личные данные", gen.call_args.args[1])
                if content is group:
                    self.assertIn("массив", gen.call_args.args[1])
                    self.assertIn("один проход", gen.call_args.args[1])
                    self.assertNotIn("на Python", gen.call_args.args[1])
                if isinstance(content, SpokenQuestion):
                    self.assertIn("user_id", gen.call_args.args[1])
