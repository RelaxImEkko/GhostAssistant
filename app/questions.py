"""Fast, offline cues for Russian interview requests and follow-up questions."""
import re
from collections import deque

FILLER = re.compile(r"^(?:(?:и|а|ну|так|вот|хорошо|ладно|тогда|теперь|пожалуйста|давайте|"
                    r"скажите пожалуйста|подскажите пожалуйста) )+")
REQUEST = re.compile(
    r"^(?:расскаж|покаж|подскаж|скаж|объясн|опиш|перечисл|сравн|назов|напиш|реш|"
    r"предлож|привед|докаж|поясн|уточн|нарису|прокомментиру|сформулиру|реализу|"
    r"продемонстриру|представ|раскро|оцен|разбер|продолж)(?:и|ите|й|йте|ь|ьте)\b"
)
QUESTION = re.compile(
    r"^(?:(?:в|во|при|с|со|из|на|для|по|о|об|за|от|к|до|про|через|над) )?"
    r"(?:что|чем|чему|чего|чей|чья|как|како\w*|каки\w*|каков\w*|какая|какую|"
    r"почему|зачем|когда|где|куда|откуда|кто|кем|кого|кому|сколько|насколько|"
    r"можете|можешь|сможете|сможешь|можно ли|расскажете|поясните|назовете|"
    r"приходилось ли|правильно ли|не могли бы|не могли б|хотелось бы узнать|"
    r"не подскажете|не расскажете|помните ли|бывало ли|пользовались ли|видите ли вы|"
    r"what|why|how|where|when|who|could you|can you|tell me|explain)\b"
)


def normalized(text):
    return " ".join(re.findall(r"[\w+#]+", text.lower().replace("ё", "е")))


def expects_answer(text):
    for sentence in re.split(r"(?<=[.!?…])\s+", text):
        phrase = FILLER.sub("", normalized(sentence))
        if not phrase or phrase in {"да", "нет", "угу", "понятно", "спасибо", "добрый день",
                                     "здравствуйте", "привет", "секунду", "ясно", "окей"}:
            continue
        if re.search(r"\b(?:и|или|но|в|для|при|с|если|про|на|о|об|что такое|"
                     r"чем отличается|как вы|как бы вы|что бы вы|между|потому что)$", phrase):
            continue
        if phrase in {"у меня вопрос", "у меня такой вопрос", "следующий вопрос",
                      "расскажите пожалуйста", "скажите пожалуйста", "скажите", "подскажите"}:
            continue
        if "?" in sentence:
            return True
        if re.match(r"^(?:как (?:раз|обычно|всегда|я уже|мы уже)|что ж|вот почему|"
                    r"можете (?:подождать|не отвечать)|когда я|когда мы)\b", phrase):
            continue
        if QUESTION.match(phrase) or REQUEST.match(phrase):
            return True
        if re.match(r"^(?:есть ли|были ли|вы бы|вам приходилось|вы когда нибудь|"
                    r"вы работали с|вы знакомы с|интересно узнать|у меня (?:такой )?вопрос|"
                    r"вы можете|вы не могли бы|хочу спросить)\b", phrase):
            return True
        if re.search(r"\b(?:ли вы|ли вам|ли у вас|вы как думаете|а если)\b", phrase):
            return True
        if phrase.startswith("если ") and re.search(r"\b(?:как|что|почему|какой|куда)\b", phrase):
            return True
        if normalized(sentence).startswith("а если "):
            return True
    return False


class Dialogue:
    """Keep only recent turn context. Never use a microphone turn as a trigger."""
    def __init__(self):
        self.turns = deque(maxlen=4)
        self.last = None

    def clear(self):
        self.turns.clear()
        self.last = None

    def expire(self, now):
        while self.turns and now - self.turns[0][0] >= 80:
            self.turns.popleft()
        if self.last and now - self.last[1] >= 6:
            self.last = None

    def hear(self, stamp, text, *, microphone=False):
        self.expire(stamp)
        key = normalized(text)
        if not key:
            return None
        if microphone or not expects_answer(text):
            if len(key.split()) >= 3:
                speaker = "Кандидат" if microphone else "Собеседник"
                self.turns.append((stamp, speaker, text[-400:]))
            return None
        if self.last and key == self.last[0] and stamp - self.last[1] < 6:
            return None
        context = [f"{speaker} — {words}" for when, speaker, words in self.turns if when <= stamp]
        self.remember(stamp, text)
        return "\n".join(context)[-850:]

    def remember(self, stamp, question):
        self.last = (normalized(question), stamp)
        self.turns.append((stamp, "Вопрос", question[-400:]))
