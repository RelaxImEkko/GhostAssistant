import unittest
import wave

from app.buffer import RecentAudio
from app.engines import LOCAL
from app.questions import Dialogue, expects_answer
from app.segments import Segmenter


class IntentTests(unittest.TestCase):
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
        self.assertEqual(dialog.hear(1, "Что такое LEFT JOIN?"), "")
        self.assertIsNone(dialog.hear(4, "что такое left join"))
        self.assertIsNone(dialog.hear(5, "Почему так устроен запрос?", microphone=True))
        context = dialog.hear(7, "А в чём минус?")
        self.assertIn("LEFT JOIN", context)
        self.assertIn("Кандидат", context)
        self.assertEqual(dialog.hear(100, "Что такое SQL?"), "")
        dialog.clear()
        self.assertEqual(dialog.hear(101, "Что такое SQL?"), "")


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
