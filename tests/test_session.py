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

    def test_missing_case_supplies_a_labeled_example(self):
        for question in (
            "У тебя вот лично в твоём опыте были какие-то кейсы, когда ты написал модели примеры, "
            "и это сделало хуже, чем было до этого? Мне кажется, оно",
            "Был ли у тебя такой кейс?",
            "Можете привести пример из личного опыта?",
            "В вашем опыте был случай, когда примеры ухудшили ответы модели?",
        ):
            with self.subTest(question=question):
                ident = self.worker.replace(question)
                profile = Profile("Я разработчик. Работал с Python.", "Работа в компании Альфа")
                with patch("app.session.stream_answer", return_value=[(0, "Представим задачу классификации.")]) as gen:
                    self.worker.respond(ident, question, "", "local", profile=profile)
                answer = "".join(v for i, t, v in self.events if i == ident and t == "piece")
                self.assertIn("Гипотетический пример", answer)
                self.assertIn("Представим задачу", answer)
                self.assertNotIn("Нет подтверждённых", answer)
                self.assertNotIn("Альфа", str(gen.call_args))
                self.assertEqual(gen.call_count, 1)

    def test_followup_example_preserves_topic_but_no_unrelated_biography(self):
        from app.questions import QuestionGroup
        group = QuestionGroup(("Был ли у тебя такой кейс?",),
                              "Собеседник — Почему примеры в промпте модели ухудшили результат?")
        ident = self.worker.replace(group)
        with patch("app.session.stream_answer", return_value=[(0, "Допустим, есть классификатор.")]) as gen:
            self.worker.respond(ident, group, "", "local", profile=Profile("Создал каталог книг."))
        prompt = gen.call_args.args[1]
        self.assertIn("примеры в промпте", prompt)
        self.assertIn("Был ли у тебя", prompt)
        self.assertNotIn("каталог книг", prompt)
        self.assertIn("Гипотетический пример", "".join(v for i, t, v in self.events if t == "piece"))

    def test_generic_ml_experience_does_not_confirm_a_specific_failure(self):
        question = "Был ли у вас случай, когда примеры в промпте модели ухудшили ответы?"
        ident = self.worker.replace(question)
        with patch("app.session.stream_answer", return_value=[(0, "Допустим, ответ сместился.")]) as gen:
            self.worker.respond(ident, question, "", "local", profile=Profile("Применял модели для анализа текста."))
        self.assertEqual(gen.call_count, 1)
        self.assertIn("few-shot", gen.call_args.args[1])

    def test_known_case_and_personal_numbers_are_not_invented(self):
        profile = Profile(spoken=("Я настроил мониторинг ошибок в Docker.",))
        with patch("app.session.stream_answer") as gen:
            for question, expected in (("Приведите пример из опыта с Docker.", "мониторинг"),
                                       ("Сколько человек было у вас в команде?", "Нет подтверждённых")):
                ident = self.worker.replace(question)
                self.worker.respond(ident, question, "", "local", profile=profile)
                answer = "".join(v for i, t, v in self.events if i == ident and t == "piece")
                self.assertIn(expected, answer)
            gen.assert_not_called()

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
            self.assertEqual(gen.call_count, 2 if enabled else 1)
            answer = "".join(v for i, t, v in self.events if i == ident and t == "piece")
            self.assertEqual("Подробный ответ" in answer, enabled)
            self.assertNotIn("Ключевые моменты", answer)
            self.assertNotIn("Основной ответ", answer)
            self.assertTrue(answer.startswith("Текст"))

    def test_comparison_has_a_summary_then_a_connected_explanation(self):
        question = "Чем отличается обычная БД от векторной?"
        ident = self.worker.replace(question)
        summary = "**Обычная БД и векторная БД**\n- Поиск по **условиям**."
        detail = "### Главное отличие\nОдин запрос проверяет условия, другой ищет близкие векторы."
        with patch("app.session.stream_answer", side_effect=[[(0,summary)],[(0,detail)]]) as gen:
            self.worker.respond(ident, question, "", "local")
        intro, body = gen.call_args_list
        self.assertIn("4–5", intro.kwargs["instructions"])
        self.assertGreaterEqual(body.kwargs["max_tokens"], 500)
        self.assertIn(summary, body.args[1])
        self.assertIn("пример", body.kwargs["instructions"].lower())
        result = "".join(v for i, t, v in self.events if t == "piece")
        self.assertEqual(result, summary + "\n\n## Подробный ответ\n" + detail)

    def test_topics_only_get_relevant_examples_and_headings(self):
        for question, heading, example in (
            ("Что такое кэш?", "Как это работает", ""),
            ("Чем отличается INNER JOIN от LEFT JOIN?", "Главное отличие", ""),
            ("Что такое векторная база данных и чем отличается от обычной?", "Как работает поиск", "pgvector"),
            ("Чем отличается обычная БД от векторной?", "Главное отличие", "эмбеддинг"),
            ("Сравни обычную и векторную БД", "Главное отличие", "pgvector"),
        ):
            with self.subTest(question=question):
                ident = self.worker.replace(question)
                with patch("app.session.stream_answer", return_value=[(0,"Суть")]) as gen:
                    self.worker.respond(ident, question, "", "local")
                self.assertEqual(gen.call_count, 2)
                self.assertIn("### " + heading, gen.call_args.kwargs["instructions"])
                if example:
                    self.assertIn(example, gen.call_args_list[0].args[1])
                    self.assertIn(example, gen.call_args.args[1])
                else:
                    self.assertNotIn("pgvector", str(gen.call_args_list))
                if "кэш" in question:
                    self.assertNotIn("Главное отличие", gen.call_args.kwargs["instructions"])

    def test_cancel_stops_reading_even_while_checking_for_a_repeated_question(self):
        question = "Как работает канал?"
        ident = self.worker.replace(question)
        def pieces(*args, **kwargs):
            yield 1, "Как"
            self.worker.replace()
            yield 2, " работает"
            self.fail("Kept reading the cancelled answer")
        with patch("app.session.stream_answer", pieces):
            self.worker.respond(ident, question, "", "local")
        self.assertFalse(self.events)

    def test_repeated_question_never_shown_in_stream(self):
        question = "Что такое индекс?"
        ident = self.worker.replace(question)
        self.worker.detailed = False
        chunks = ["**Что та", "кое ин", "декс?**\n\nИндекс", " ускоряет поиск."]
        with patch("app.session.stream_answer", return_value=enumerate(chunks)):
            self.worker.respond(ident, question, "", "local")
        result = "".join(v for i, t, v in self.events if t == "piece")
        self.assertEqual(result, "Индекс ускоряет поиск.")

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
