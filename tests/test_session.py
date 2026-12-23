import unittest
from unittest.mock import Mock, patch

from app.session import Session, SpokenQuestion
from app.questions import Dialogue
from app.profile import Profile


class SessionChecks(unittest.TestCase):
    def setUp(self):
        self.worker = Session()
        self.events = []
        self.worker.update.connect(lambda *args: self.events.append(args))

    def test_latest_wins(self):
        self.worker.replace("first")
        ident = self.worker.replace("second")
        self.assertEqual(self.worker.pending, (ident, "second", False, Profile()))
        self.worker.replace()
        self.assertIsNone(self.worker.pending)

    def test_russian_mode_does_not_send_audio_to_whisper(self):
        self.worker.russian = Mock()
        self.worker.russian.recognize.return_value = "Вы меня слышите?"
        ident = self.worker.replace(b"wav", use_russian=True)
        with patch("app.session.recognize") as whisper, patch("app.session.stream_answer", return_value=[]):
            self.worker.respond(ident, b"wav", "", "", True)
        whisper.assert_not_called()
        self.worker.russian.recognize.assert_called_once_with(b"wav")
        self.assertIn((ident, "question", "Вы меня слышите?"), self.events)

    def test_technical_mode_keeps_whisper(self):
        self.worker.russian = Mock()
        ident = self.worker.replace(b"wav")
        with patch("app.session.recognize", return_value="Что такое API?") as whisper, \
                patch("app.session.stream_answer", return_value=[]):
            self.worker.respond(ident, b"wav", "local", "")
        self.worker.russian.recognize.assert_not_called()
        whisper.assert_called_once()
        self.assertIn((ident, "question", "Что такое API?"), self.events)

    def test_microphone_context_is_not_the_manual_audio_question(self):
        context = "Кандидат — В команде было семь человек."
        content = SpokenQuestion(b"wav", context)
        ident = self.worker.replace(content)
        question = "Сколько человек вы назвали?"
        with patch("app.session.recognize", return_value=question), \
                patch("app.session.stream_answer", return_value=[]) as generate:
            self.worker.respond(ident, content, "local", "local",
                                profile=Profile(spoken=("В команде было семь человек.",)))
        self.assertIn((ident, "question", question), self.events)
        generate.assert_not_called()
        self.assertIn((ident, "piece", "У нас в команде было семь человек."), self.events)

    def test_cancel_during_stream(self):
        def delayed(*_, **kwargs):
            yield 1, "first"
            self.worker.replace()
            yield 2, "stale"
        request = self.worker.replace("hi")
        with patch("app.session.stream_answer", delayed):
            self.worker.respond(request, "hi", "", "")
        self.assertEqual(self.events, [(request, "piece", "first")])

    def test_technical_reply_requests_outline_before_details(self):
        for enabled in (True, False):
            self.worker.detailed = enabled
            ident = self.worker.replace("Что такое React?")
            with patch("app.session.stream_answer", return_value=[(0, "Текст")]) as gen:
                self.worker.respond(ident, "Что такое React?", "", "")
            self.assertEqual(gen.call_count, 3 if enabled else 1)
            answer = "".join(v for i, t, v in self.events if i == ident and t == "piece")
            self.assertEqual("Подробный ответ" in answer, enabled)
            self.assertEqual("Ключевые моменты" in answer, enabled)
            self.assertTrue(answer.startswith("Текст"))

    def test_all_questions_reach_model_in_order(self):
        dialogue = Dialogue()
        dialogue.hear(2, "Как работает кэш?")
        group = dialogue.hear(4, "Когда его очищать? Почему?")
        for content in (group, group.text):
            request = self.worker.replace(content)
            with patch("app.session.stream_answer", return_value=[]) as generate:
                self.worker.respond(request, content, "", "")
            self.assertEqual(generate.call_args.args[1], group.prompt)
            self.assertIn("КАЖДЫЙ", generate.call_args.kwargs["instructions"])
            self.assertGreater(generate.call_args.kwargs["max_tokens"], 160)
            self.assertIn("1. Как работает кэш?\n2. Когда его очищать?\n3. Почему?", group.prompt)

    def test_stale_transcript_is_not_sent(self):
        def supersede(*_):
            self.worker.replace("new")
            return "old"
        request = self.worker.replace(b"audio")
        with patch("app.session.recognize", supersede), patch("app.session.stream_answer") as generate:
            self.worker.respond(request, b"audio", "", "")
        generate.assert_not_called()
        self.assertFalse(self.events)
