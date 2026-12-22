"""Fast, offline cues for Russian interview requests and follow-up questions."""
import re
from collections import deque
from dataclasses import dataclass

SERIES_GAP = 3.0
SPOKEN_LIMIT = 120
FOLLOW_UP_GAP = 8.0
FOLLOW_UP = re.compile(r"^(?:а|и|тогда|почему|зачем|например|в ч[её]м (?:его|е[её]|их|минус|плюс)|"
                       r"как (?:это|его|е[её]|их)|что (?:если|тогда)|можно (?:пример|подробнее))\b", re.I)
NEW_TOPIC = re.compile(r"^(?:(?:теперь|давайте) )?(?:(?:новый|другой|следующий) вопрос|"
                       r"другая тема|сменим тему|перейд[её]м к|переходим к)\b", re.I)
LINKED_QUESTION = re.compile(
    r",?\s+(?=(?:и|а)\s+(?:(?:в|на|для|с|от|к|из)\s+)?"
    r"(?:как|како\w*|каки\w*|какая|какую|почему|зачем|когда|где|сколько|что|ч[её]м|чего|кто|если)\b)", re.I)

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


def question_parts(text):
    """Keep conditions with their question, including when ASR returns one long turn."""
    parts, pending = [], []
    for sentence in re.split(r"(?<=[.!…])\s+|(?<=\?)\s*|\n+", text.strip()):
        if not sentence:
            continue
        # ASR often renders rapid questions as "... и чем ...?" with one question mark.
        clauses = LINKED_QUESTION.split(sentence)
        if len(clauses) > 1 and all(expects_answer(clause) for clause in clauses):
            clauses = [s[0].upper() + s[1:] + ("?" if i < len(clauses) - 1 else "")
                       for i, s in enumerate(clauses)]
        else:
            clauses = [sentence]
        for clause in clauses:
            pending.append(clause)
            if expects_answer(clause):
                parts.append(" ".join(pending))
                pending.clear()
    if not parts:
        return (text.strip(),)
    if pending:
        parts[-1] += " " + " ".join(pending)
    return tuple(parts)


@dataclass(frozen=True)
class QuestionGroup:
    parts: tuple[str, ...]
    context: str = ""

    @property
    def text(self):
        return "\n".join(self.parts)

    @property
    def prompt(self):
        lead = f"Условия и контекст разговора\n{self.context}\n\n" if self.context else ""
        if len(self.parts) == 1:
            return lead + ("Вопрос\n" if lead else "") + self.text
        numbered = "\n".join(f"{i}. {item}" for i, item in enumerate(self.parts, 1))
        return lead + f"Связанные вопросы собеседника ({len(self.parts)})\n{numbered}"


class Dialogue:
    """Separate the current question series from older background information."""
    def __init__(self):
        self.turns = deque(maxlen=4)
        self.spoken = deque(maxlen=SPOKEN_LIMIT)
        self.spoken_count = 0
        self.last = None
        self.series = None

    def clear(self):
        self.turns.clear()
        self.last = None
        self.series = None

    def replace_spoken(self, words, edited_at):
        # A microphone turn may have finished while the profile dialog was open.
        arrived = self.spoken_count - edited_at
        recent = list(self.spoken)[-arrived:] if arrived else []
        self.clear()
        self.spoken.clear()
        self.spoken.extend(words)
        self.spoken.extend(recent)

    def expire(self, now):
        while self.turns and now - self.turns[0][0] >= 80:
            self.turns.popleft()
        if self.last and now - self.last[1] >= 80:
            self.last = None
            self.series = None

    def background(self, include_questions):
        lines = []
        # Retain short answers even when the next prompt lacks a follow-up word.
        use_history = include_questions or any(speaker == "Кандидат" for _, speaker, _ in self.turns)
        for _, speaker, words in reversed(self.turns):
            if speaker == "Вопрос" and not use_history:
                break
            lines.append(f"{speaker} — {words}")
        return "\n".join(reversed(lines))[-850:]

    def hear(self, stamp, text, *, started=None, microphone=False):
        self.expire(stamp)
        text = text.strip()
        key = normalized(text)
        if not key:
            return None
        if microphone:
            # Even a one-word answer can resolve the next question. Never classify it.
            self.series = self.last = None
            self.spoken.append(text[:1200])
            self.spoken_count += 1
            self.turns.append((stamp, "Кандидат", text[-500:]))
            return None
        if NEW_TOPIC.match(key):
            self.clear()
        if not expects_answer(text):
            self.series = None
            if len(key.split()) >= 3:
                self.turns.append((stamp, "Собеседник", text[-400:]))
            return None
        if self.last and key == self.last[0] and stamp - self.last[1] < 6:
            return None
        # A long second question can start almost immediately after the first.
        # Use the gap between voice frames, not the delay between transcripts.
        follow_up = bool(FOLLOW_UP.match(key))
        parts = question_parts(text)
        gap = (stamp if started is None else started) - self.last[1] if self.last else float("inf")
        limit = FOLLOW_UP_GAP if follow_up else SERIES_GAP
        if self.series and gap <= limit and len(self.series.text) + len(text) < 1600:
            group = QuestionGroup(self.series.parts + parts, self.series.context)
        else:
            group = QuestionGroup(parts, self.background(follow_up))
        self.remember(stamp, text, group)
        return group

    def remember(self, stamp, question, group=None):
        self.last = (normalized(question), stamp)
        self.series = group
        if group is None and expects_answer(question):
            self.series = QuestionGroup(question_parts(question))
        self.turns.append((stamp, "Вопрос", question[-400:]))
