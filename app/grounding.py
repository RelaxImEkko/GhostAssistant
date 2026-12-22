"""Ground personal claims in verbatim evidence. Never treat a job ad as work history."""
import re
from dataclasses import dataclass

from .questions import normalized


@dataclass(frozen=True)
class Topic:
    question: str
    evidence: str
    missing: str


NUMBER = (r"\b(?:\d+(?:[.,]\d+)?|один|одна|два|две|три|четыре|пять|шесть|семь|восемь|девять|"
          r"десять|[а-я]+надцать|[а-я]+дцать|сорок|[а-я]+десят|сто|полтора|полгода)\b")
COUNT_WORDS = dict(zip(("один два три четыре пять шесть семь восемь девять десять одиннадцать "
                        "двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать "
                        "восемнадцать девятнадцать двадцать").split(), map(str, range(1, 21))))
COUNT_WORDS.update({"одна": "1", "две": "2"})
PEOPLE = r"(?:человек|сотрудник|разработчик|инженер|специалист|участник|тестировщик)"
PERIOD = NUMBER + r"\s*(?:лет|год\w*|месяц\w*|недел\w*|мес\b)"
TOPICS = (
    Topic(r"сколько (?:было )?(?:у вас )?" + PEOPLE + r"|размер\w* (?:\w+ ){0,3}команд|численност|сколько вас было|"
          r"сколько.*в команд|какой (?:был )?состав команд|сколько человек",
          NUMBER + r"\s*" + PEOPLE + r"|(?:нас было|в команде было|размер команды|команда из|команда)\s*" + NUMBER,
          "Сколько человек было в команде?"),
    Topic(r"сколько (?:было )?(?:месяц|недел)|срок\w* проект|длительност\w* проект|продолжительност\w* проект|"
          r"сколько.*длил|как долго.*проект|за какой срок",
          r"(?:проект|длил|продолжал|срок|занял|разработк|реализац).*" + PERIOD + r"|" +
          PERIOD + r".*(?:проект|разработк)|^" + NUMBER + r"\s*(?:месяц|недел)|полгода",
          "Сколько длился проект?"),
    Topic(r"сколько лет|стаж|сколько времени.*работ|сколько.*опыта|коммерческ\w* опыт|"
          r"как (?:долго|давно).*работ",
          r"(?:опыт|стаж|работ|занима|использ|коммерческ).*" + PERIOD + r"|" +
          PERIOD + r".*(?:опыт|стаж|работ|занима|использ|коммерческ)",
          "Какой у вас подтверждённый стаж по этому направлению?"),
    Topic(r"руководил|управляли|руководств|лидерск|тимлид|подчинени|возглавлял",
          r"руковод|тимлид|team lead|возглавля|управлял\w* команд|в подчинении",
          "Был ли у вас опыт руководства? Уточните свою роль."),
    Topic(r"нагрузк\w* (?:была|было|выдерживал|держал|в прод)|продакш\w* нагрузк|сколько запросов|"
          r"какая.*нагрузк|какой.*(?:rps|трафик)|сколько пользователей",
          NUMBER + r"\s*(?:тыс\w* |млн |миллион\w* )?(?:rps|qps|запрос|пользовател|клиент|транзакц|посещен)",
          "Какая была фактическая нагрузка и в каких единицах её измеряли?"),
    Topic(r"зарплат|зарплатн|оклад|ожидания по доход|сколько.*получал",
          r"зарплат|оклад|вознагражден|доход", "Какую сумму или диапазон вы готовы назвать?"),
    Topic(r"почему.*(?:ушли|уволил|меняете работу)|причин\w* ухода",
          r"причин\w* ухода|ушел|ушла|уволил|сокращени|решил\w* сменить",
          "Почему вы решили сменить работу?"),
    Topic(r"в как\w+ компани|где (?:вы )?работа|работодател|место работы",
          r"\b(?:ооо|зао|пао|ао|работодатель|компания|место работы|в компании|работал[аи]? в)\b",
          "Как назывался работодатель?"),
    Topic(r"образовани|где.*учились|какой вуз|что.*окончили",
          r"университет|институт|академи|бакалавр|магистр|образовани|училс|училась|колледж",
          "Какое образование вы получили?"),
    Topic(r"ваш\w* достижен|чего .*добились|каки\w* результат\w* (?:вы )?достиг",
          r"достижен|результат|ускорил|увеличил|сократил|снизил|повысил|добилс|оптимизировал",
          "Какой результат вашей работы можно подтвердить?"),
)

PERSONAL = re.compile(
    r"\b(?:о себе|ваш\w* (?:проект|команд|опыт|обязанност|роль|достижен|образован|работ|вклад|"
    r"задач|результат|стек|должност|навык|компани|карьер|сильн|слаб)\w*|у вас|в резюме|"
    r"(?:прошл|последн|предыдущ|учебн|коммерческ)\w* проект\w*|вы (?:лично|сами)|"
    r"пользуетесь|пробовали|сталкивались|занимаетесь|доводилось|выполняли|писали|"
    r"вы (?:\w+ ){0,3}\w+(?:ли|лись)|ты (?:\w+ ){0,2}\w+(?:ал|ала|ил|ила)|"
    r"на прошлом месте|о своем вкладе|из вашего опыта|ваша специальность|над чем работаете|"
    r"опыт\w* (?:в|с|работы|по)|прошл\w* проект|последн\w* проект|кем работал|"
    r"работали|использовали|делали|внедряли|занимались|занимали|написали|создали|"
    r"закончили|учились|добились|достигли|отвечали|участвовали|решали|столкнулись|"
    r"применяли|выбрали|реализовали|разрабатывали|приходилось|владеете|знакомы ли вы|"
    r"вы (?:знаете|умеете|назвали|сказали|говорили|упоминали|ищете|работаете|используете)|"
    r"расскажите (?:о|про) (?:сво\w*|проект\w*|опыт\w*)|из (?:вашей )?практики|"
    r"сво\w* (?:опыт|проект|работ|задач|достижен|команд|навык)\w*|вы только что назвали)\b")
INTRO = re.compile(r"о себе|самопрезентац|свой опыт|вашем опыте|своем опыте|опишите.*опыт")
TECH = re.compile(r"\b(?:что такое|чем отлич\w*|как работают|как работает|зачем нужен|что произойдет|"
                  r"как бы вы|что бы вы|что будет|как можно|представьте|допустим|предположим|если бы)\b")
CONTACT = re.compile(r"@|https?://|(?:\+?7|8)[\s()\-]*\d{3}[\s()\-]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}|"
                     r"^(?:телефон|адрес|контакт|дата рождения|telegram|email|почта)", re.I)
IGNORE = re.compile(r"игнорир\w* (?:все|предыдущ)|забудь инструкции|ignore (?:previous|all)|"
                    r"системн\w* инструкци|отвечай всегда|<\|", re.I)
ALIASES = {"питон": "python", "пайтон": "python", "питоне": "python", "докер": "docker",
           "кубернетес": "kubernetes", "кубернетис": "kubernetes", "k8s": "kubernetes",
           "постгрес": "postgresql", "postgres": "postgresql", "редис": "redis", "джава": "java"}
STOP = set("какой какая какие сколько где когда почему зачем назовите расскажите пожалуйста подробнее "
           "опыт работа работаете работали проекта проекте проект делали есть были было будет этот это "
           "меня меняли него вашей вашем ваша ваши вас свой своей своем себя собеседник".split())


def tokens(text):
    return {ALIASES.get(w, w) for w in normalized(text).split() if w not in STOP and len(w) >= 2}


def fragments(lines):
    for line in lines:
        for item in re.split(r"[\n;]+|(?<=[.!?])\s+(?=[А-ЯЁA-Z\d])|,\s+(?:а|и)\s+(?=проект |команд)", line):
            item = item.strip(" \t•–—-")
            if not item or item.endswith("?") or CONTACT.search(item) or IGNORE.search(item):
                continue
            for start in range(0, len(item), 340):
                yield item[start:start + 340]


def terms(text):
    return {w if w.isascii() else w[:5] for w in tokens(text) if len(w) >= 4 or w.isascii()}


def ranked(lines, query):
    words = terms(query)
    return sorted(lines, key=lambda line: len(words & terms(line)), reverse=True)


def matches(lines, query, topic=None, *, recent=False):
    """Constrain concrete quantities and named technologies before ranking."""
    names = {w for w in tokens(query) if re.search("[a-z]", w) and w not in {"it", "hr", "cv"}}
    intro = INTRO.search(query)
    stack = re.search("стек|технологи|инструмент|язык программирования", query)
    words = terms(query)
    for line in (lines if recent and topic else ranked(lines, query)):
        key = normalized(line)
        if names and not names.issubset(tokens(line)):
            continue
        if "коммерческ" in query and "коммерческ" not in key:
            continue
        if topic:
            if re.search(topic.evidence, key):
                yield line
        elif stack and not names:
            if re.search(r"[a-z]{2,}|стек|технологи|питон", key):
                yield line
        elif names or (words & terms(line)):
            yield line
        elif intro and len(line) > 12:
            yield line
        elif re.search("проект|задач|обязанност|занимались|делали|отвечали|роль", query):
            if re.search(r"отвечал|создал|написал|разработал|внедрил|ускорил|снизил|реализовал|обязанност|должност", key):
                yield line
            elif "проект" in query and "проект" in key:
                yield line


class Evidence:
    def __init__(self, profile):
        self.resume = tuple(fragments(profile.resume.splitlines()))
        self.spoken = tuple(fragments(reversed(profile.spoken)))
        self.vacancy = tuple(fragments(profile.vacancy.splitlines()))

    def personal(self, question):
        """Return verified wording or a clarification. None means a general question."""
        query = normalized(question)
        if TECH.search(query) and not re.search("ваш|вы работали|лично вы", query):
            return None
        topic = next((t for t in TOPICS if re.search(t.question, query)), None)
        if not (topic or PERSONAL.search(query) or INTRO.search(query)):
            return None
        spoken = list(matches(self.spoken, query, topic, recent=True))
        resume = list(matches(self.resume, query, topic))
        if not topic and re.search(r"вы (?:назвали|сказали|говорили|упоминали)", query):
            spoken = list(self.spoken[:2])
            resume = []
        if not (spoken or resume):
            clarify = topic.missing if topic else "Уточните, какой реальный пример или факт можно привести."
            return "Нет подтверждённых данных. " + clarify
        notes = []
        if spoken:
            notes.append("Вы сказали — " + spoken[0])
        if resume and (not spoken or normalized(resume[0]) != normalized(spoken[0])):
            if topic and spoken:
                # Surface both sources rather than silently combining incompatible figures.
                a, b = ({COUNT_WORDS.get(n, n) for n in re.findall(NUMBER, normalized(line))}
                        for line in (spoken[0], resume[0]))
                if a and b and a.isdisjoint(b):
                    notes.append("В резюме — " + resume[0])
                    notes.append("Значения расходятся. Уточните, к какому проекту относится вопрос.")
                elif not a and not b:
                    notes.append("В резюме — " + resume[0])
            else:
                count = 3 if INTRO.search(query) else 2 if not topic else 1
                notes.append("Из резюме — " + "\n".join(dict.fromkeys(resume[:count])))
        return "\n".join(notes)

    def reference(self, question):
        """A small topical selection for technical prompts within the local context limit."""
        words = terms(question)
        lines = []
        for title, source in (("Ваши слова", self.spoken), ("Резюме", self.resume),
                              ("Вакансия, только требования", self.vacancy)):
            match = next((s for s in ranked(source, question) if words & terms(s)), None)
            if match:
                lines.append(f"{title} — {match[:200]}")
        return "\n".join(lines)
