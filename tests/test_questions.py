import unittest
import wave

from app.buffer import RecentAudio
from app.engines import LOCAL
from app.questions import Dialogue, expects_answer
from app.segments import Segmenter


class IntentTests(unittest.TestCase):
    def test_microphone_is_background_only_even_when_asking_a_question(self):
        dialogue = Dialogue()
        dialogue.hear(1, "Что вы использовали на проекте?")
        self.assertIsNone(dialogue.hear(3, "Redis", microphone=True))
        self.assertIsNone(dialogue.hear(4, "Как это называется?", microphone=True))
        new = dialogue.hear(6, "Какая была нагрузка?")
        self.assertEqual(new.parts, ("Какая была нагрузка?",))
        self.assertIn("Кандидат — Redis", new.context)
        self.assertIn("Кандидат — Как это называется?", new.context)
        dialogue.clear()
        self.assertNotIn("Redis", dialogue.hear(7, "А зачем?").prompt)

    def test_questions_without_punctuation_and_requests(self):
        for phrase in ("А в чём минус", "Чем отличается HTTP от HTTPS", "Расскажите о проекте.",
                       "Объясните на примере", "Покажите свой код", "Знакомы ли вы с Docker",
                       "Сколько лет вы работали", "А если справа два совпадения",
                       "Вы готовы?", "Не могли бы вы повторить", "Ты живая вообще?", "Что это?",
                       "Итак. Как вы организуете тестирование?"):
            self.assertTrue(expects_answer(phrase), phrase)

    def test_neutral_or_unfinished(self):
        for phrase in ("Я знаю, как это работает.", "Сейчас открою резюме.", "Понятно.",
                       "Как раз об этом и говорим", "В команде пять человек", "Спасибо.",
                       "Я расскажу, что происходит", "Как бы вы…", "Объясните, в чём отличие между А и",
                       "Ну", "Что такое...", "Вы же вчера это сделали", "Отличный ответ",
                       "У меня такой вопрос", "Я знаю в чём проблема", "Я не знаю есть ли время"):
            self.assertFalse(expects_answer(phrase), phrase)

    def test_context_and_duplicate(self):
        dialog = Dialogue()
        self.assertEqual(dialog.hear(1, "Что такое LEFT JOIN?").context, "")
        self.assertIsNone(dialog.hear(4, "что такое left join"))
        self.assertIsNone(dialog.hear(5, "Почему так устроен запрос?", microphone=True))
        context = dialog.hear(7, "А в чём минус?").context
        self.assertIn("LEFT JOIN", context)
        self.assertIn("Кандидат", context)
        self.assertEqual(dialog.hear(100, "Что такое SQL?").context, "")
        dialog.clear()
        self.assertEqual(dialog.hear(101, "Что такое SQL?").context, "")

    def test_questions_in_one_segment_and_across_a_long_follow_up(self):
        dialog = Dialogue()
        dialog.hear(1, "Есть две таблицы с заказами.")
        first = dialog.hear(6, "Чем отличаются соединения? Когда использовать каждое?")
        self.assertEqual(first.parts, ("Чем отличаются соединения?", "Когда использовать каждое?"))
        group = dialog.hear(19, "А если справа есть дубликаты?", started=7.5)
        self.assertEqual(group.parts, first.parts + ("А если справа есть дубликаты?",))
        self.assertIn("две таблицы", group.context)
        for part in group.parts:
            self.assertEqual(group.prompt.count(part), 1)

    def test_fast_speech_with_one_question_mark(self):
        group = Dialogue().hear(10, "Что такое кэш? Зачем он нужен, а в чём его недостатки?")
        self.assertEqual(group.parts, ("Что такое кэш?", "Зачем он нужен?", "А в чём его недостатки?"))
        group = Dialogue().hear(12, "Что такое оперативная память и чем она отличается от памяти на диске?")
        self.assertEqual(len(group.parts), 2)
        group = Dialogue().hear(14, "Есть две таблицы. Чем отличаются первая и вторая?")
        self.assertEqual(group.parts, ("Есть две таблицы. Чем отличаются первая и вторая?",))

    def test_pause_topic_change_and_statements_end_series(self):
        for boundary in ("Хорошо, спасибо.", "Новый вопрос.", "Мы используем другую систему."):
            dialog = Dialogue()
            dialog.hear(1, "Что такое API?")
            self.assertIsNone(dialog.hear(2, boundary))
            fresh = dialog.hear(3, "Как работает индекс?")
            self.assertEqual(fresh.parts, ("Как работает индекс?",))
            self.assertNotIn("API", fresh.prompt)
        dialog = Dialogue()
        dialog.hear(1, "Что такое API?")
        self.assertEqual(len(dialog.hear(7, "Как работает индекс?").parts), 1)
        self.assertEqual(len(dialog.hear(12, "А в чём его минус?").parts), 2)
        fresh = dialog.hear(13, "Следующий вопрос. Что такое HTTP?")
        self.assertEqual(len(fresh.parts), 1)
        self.assertNotIn("индекс", fresh.prompt)

    def test_series_keeps_first_question_and_skips_duplicate(self):
        dialog = Dialogue()
        dialog.hear(1, "Что такое кэш?")
        self.assertIsNone(dialog.hear(2, "что такое кэш"))
        for i, question in enumerate(("Зачем он нужен?", "Когда его очищать?", "В чём минусы?",
                                      "Где хранить данные?", "И как их обновлять?"), 3):
            group = dialog.hear(i, question)
        self.assertEqual(len(group.parts), 6)
        self.assertEqual(group.parts[0], "Что такое кэш?")
        self.assertEqual(group.parts[-1], "И как их обновлять?")


class SegmentTests(unittest.TestCase):
    def setUp(self):
        self.audio = RecentAudio()
        self.detector = Segmenter()
        with wave.open(str(LOCAL / "audio/00.wav")) as wav:
            self.question = wav.readframes(wav.getnframes())
        self.now = 0

    def feed(self, pcm):
        for offset in range(0, len(pcm), 640):
            self.audio.add(pcm[offset:offset+640].ljust(640, b"\0"), self.now)
            self.now += .02
        return self.detector.feed(self.audio.drain(), self.now)

    def test_no_callback_during_silence(self):
        self.assertFalse(self.feed(self.question))
        self.assertFalse(self.audio.drain())
        self.assertEqual(len(self.detector.feed([], self.now + .65)), 1)
        self.assertFalse(self.detector.feed([], self.now + 1))

    def test_join_brief_pause_but_split_new_turn(self):
        self.assertFalse(self.feed(self.question + bytes(10 * 640) + self.question))
        self.assertEqual(len(self.feed(bytes(50 * 640) + self.question)), 1)
        self.assertTrue(self.detector.speaking)
        self.detector.reset()
        self.assertFalse(self.detector.feed([], self.now + 1))

    def test_silence_and_click(self):
        self.assertFalse(self.feed(bytes(6400) + b"\xff\x4f" * 320 + bytes(32000)))
