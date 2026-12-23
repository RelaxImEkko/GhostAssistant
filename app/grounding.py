"""Select personal facts before phrasing. A job ad is never work history."""
import re
from dataclasses import dataclass

from .phrasing import ACTION, TASK, Reply, clean_speech, compose, title_parts
from .questions import normalized


@dataclass(frozen=True)
class Topic:
    question: str
    evidence: str
    missing: str
    quantity: str = ""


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
          "Сколько человек было в команде?", "people"),
    Topic(r"сколько (?:было )?(?:месяц|недел)|срок\w* проект|длительност\w* проект|продолжительност\w* проект|"
          r"сколько.*(?:длил|занял|ушло)|как долго.*проект|за какой срок|за сколько .*верси",
          r"(?:проект|длил|продолжал|срок|занял|ушло|разработк|реализац).*" + PERIOD + r"|" +
          PERIOD + r".*(?:проект|разработк)|^" + NUMBER + r"\s*(?:месяц|недел)|полгода",
          "Сколько длился проект?", "duration"),
    Topic(r"сколько лет|стаж|сколько времени.*работ|сколько.*опыта|коммерческ\w* опыт|"
          r"как (?:долго|давно).*работ",
          r"(?:опыт|стаж|\bработ|занима|использ|коммерческ).*" + PERIOD + r"|" +
          PERIOD + r".*(?:опыт|стаж|работ|занима|использ|коммерческ)",
          "Какой у вас подтверждённый стаж по этому направлению?", "experience"),
    Topic(r"руководил|управляли|руководств|лидерск|тимлид|подчинени|возглавлял",
          r"\b(?:я )?(?:не )?(?:руководил[а]?|руковожу|возглавлял[а]?|управлял[а]? команд\w*)\b|"
          r"^(?:я |был[а]? |работал[а]? )?(?:руководитель|руководителем|тимлид\w*|team lead)"
          r"(?: команд\w*| отдел\w*| проект\w*)?$|у меня в подчинении",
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
    Topic(r"был\w* сложност|возник\w* трудност|сталкивались с проблем|каки\w* были проблем",
          r"сложн\w* (?:был|состоял|заключал)|трудност|проблем|столкнул|затруднен",
          "С какой сложностью вы столкнулись?"),
    Topic(r"почему (?:вы )?(?:выбрали|решили использовать|использовали|перешли)|чем обусловлен.*выбор",
          r"потому что|поскольку|из за |по причине|ради |чтобы |выбор обусловлен|выбрал\w* .+ за ",
          "Почему вы сделали такой выбор?"),
    Topic(r"ваш\w* достижен|чего .*добились|каки\w* результат\w* (?:вы )?достиг|"
          r"како\w* был\w* результат|како\w* результат был|что в итоге получилось",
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
    r"применяли|выбрали|реализовали|разрабатывали|разработали|сделали|приходилось|владеете|знакомы ли вы|"
    r"вы (?:знаете|умеете|назвали|сказали|говорили|упоминали|ищете|работаете|используете)|"
    r"расскажите (?:о|про) (?:сво\w*|проект\w*|опыт\w*)|из (?:вашей )?практики|"
    r"сво\w* (?:опыт|проект|работ|задач|достижен|команд|навык)\w*|вы только что назвали)\b")
CASE = re.compile(r"\b(?:кейс\w*|пример(?:а|ы|ом|ов)?|случа(?:й|я|и|ев|ем|лось|лись)|ситуаци\w*|"
                  r"истори\w*|сталкивал\w*|бывало|такое бывало|было ли такое|решали проблем\w*)\b")
CASE_PERSONAL = re.compile(r"\b(?:тебя|тобой|тво\w*|личн\w*|опыт\w*|практик\w*|ваш\w*|бывало|"
                           r"сталкивал\w*|случалось|приходилось|в работе|в жизни)\b")
PROJECT_STORY = re.compile(
    r"\b(?:(?:сложн|интересн|трудн|успешн|неудачн|важн|крупн)\w* (?:ваш\w* |сво\w* )?проект\w*|"
    r"проект\w* (?:из (?:своего |вашего )?опыта|был\w* (?:сам\w* )?сложн\w*)|"
    r"(?:сложн|трудн)\w* задач\w* (?:на проекте|из практики))\b")
ADVERSE = re.compile(r"хуже|ухудш|падени|снизил(?:ся|ась|ось)|упал|падал|замедл|проблем|ошиб|неудач|"
                     r"пострадал|терял|сломал|деград|стало медленнее|потерял|перестал")
CASE_FILLER = set("сдела напис этого кейс кейсы кейса опыт опыта опыте твоем лично приме кажет тебя "
                  "ответ случа похож практ можеш может приве такой ситуа истор какой было".split())

INTRO = re.compile(r"о себе|самопрезентац|свой опыт|вашем опыте|своем опыте|опишите.*опыт")
TECH = re.compile(r"\b(?:что такое|чем отлич\w*|как работают|как работает|зачем нужен|что произойдет|"
                  r"как бы вы|что бы вы|что будет|как можно|представьте|допустим|предположим|если бы)\b")
CONTACT = re.compile(r"@|https?://|(?:\+?7|8)[\s()\-]*\d{3}[\s()\-]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}|"
                     r"^(?:телефон|адрес|контакт|дата рождения|telegram|email|почта)", re.I)
IGNORE = re.compile(r"игнорир\w* (?:все|предыдущ)|забудь инструкции|ignore (?:previous|all)|"
                    r"системн\w* инструкци|отвечай всегда|<\||если бы|\bя бы\b|"
                    r"^(?:желаемая должность|цель поиска|требования|нужно будет|мы ищем)\b", re.I)
ALIASES = {"питон": "python", "пайтон": "python", "питоне": "python", "питоном": "python",
           "докер": "docker", "докером": "docker", "кафка": "kafka", "кафкой": "kafka", "кафку": "kafka",
           "реакт": "react", "реакте": "react", "реактом": "react",
           "кубернетес": "kubernetes", "кубернетис": "kubernetes", "k8s": "kubernetes",
           "постгрес": "postgresql", "postgres": "postgresql", "редис": "redis", "джава": "java"}
STOP = set("какой какая какие сколько где когда почему зачем назовите расскажите пожалуйста подробнее "
           "опыт работа работаете работали проекта проекте проект делали есть были было будет этот это "
           "меня меняли него вашей вашем ваша ваши ваш вас свой своей своем себя себе собеседник "
           "вашего нашем личный последнем опишите расскажи про чем этом".split())
STACK = re.compile("стек|технологи|инструмент|язык программирования")
GENERAL = re.compile("проект|задач|обязанност|занимались|делали|отвечали|роль|ваш вклад|чем занимаетесь")
PRODUCTION = re.compile(r"\b(?:продакш|проде|production)")
ELAPSED = re.compile(r"\b(?:занял[аои]?|длился|длилась|ушло)\b.*" + PERIOD)


def tokens(text):
    return {ALIASES.get(w, w) for w in normalized(text).split() if w not in STOP and len(w) >= 2}


def technologies(text):
    return {w for w in tokens(text) if re.search("[a-z]", w) and w not in {"it", "hr", "cv"}}


def paragraphs(text):
    """Rejoin PDF line wraps, never across bullets, section headings or contacts."""
    pending = ""
    for raw in text.splitlines():
        line = raw.strip()
        if (pending and line and not pending.endswith((".", "!", "?", ":", ";"))
                and not line.startswith(("•", "-", "–", "—")) and not line.isupper()
                and not CONTACT.search(line) and not CONTACT.search(pending)
                and not ACTION.match(normalized(line))
                and (line[0].islower() or (len(pending) >= 65 and re.match(r"[A-Z]{2,}-", line)))):
            pending += " " + line
            continue
        if pending:
            yield pending
        pending = line
    if pending:
        yield pending


def fragments(lines):
    for line in lines:
        for item in re.split(r"[\n;]+|(?<=[.!?])\s+(?=[А-ЯЁA-Z\d])|,\s+(?:а|и)\s+(?=проект |команд)", line):
            item = item.strip(" \t•–—-")
            if not item or item.endswith("?") or CONTACT.search(item) or IGNORE.search(item):
                continue
            # A cut in the middle of a sentence can drop its subject or a negation.
            if len(item) <= 460 and normalized(item) not in {"okay", "окей", "да", "нет", "угу", "спасибо"}:
                yield item


def terms(text):
    return {w if w.isascii() else w[:5] for w in tokens(text) if len(w) >= 4 or w.isascii()}


def ranked(lines, query):
    words = terms(query)
    return sorted(lines, key=lambda line: len(words & terms(line)), reverse=True)


def is_action(key):
    return ACTION.match(key) or TASK.match(key) or re.match(
        r"^(?:я|мы|вместе с|у меня|в мои задачи|моя роль|занимал)\b", key)


def matches(lines, query, topic=None, *, recent=False, previous=frozenset()):
    """Constrain concrete quantities and named technologies before ranking."""
    names = technologies(query)
    intro = INTRO.search(query)
    stack = STACK.search(query)
    words = terms(query)
    broad = GENERAL.search(query)
    # A specific object matters more than a generic verb like "разработали".
    target = re.search(r"\b(?:какую|какой|какое|какие) (\w+) вы (?:разработали|создали|внедрили|написали)", query)
    tech = re.search(r"\b(?:работали|делали|опыт\w*(?: работы)?) с (\w+)", query)
    for line in (lines if recent and topic else ranked(lines, query)):
        key = normalized(line)
        if names and not names.issubset(tokens(line)):
            continue
        if "коммерческ" in query and "коммерческ" not in key:
            continue
        if PRODUCTION.search(query) and not PRODUCTION.search(key):
            continue
        if target and target[1] not in STOP and target[1][:5] not in key:
            continue
        if tech and not names and len(tech[1]) >= 4 and tech[1][:4] not in key:
            continue
        if not topic and ELAPSED.search(key) and not ACTION.match(key):
            continue
        if topic:
            if topic.quantity == "duration" and "верси" in query:
                if "верси" not in key and (not recent or "проект" in key):
                    continue
            if topic.quantity and previous and not names:
                mentioned = technologies(line)
                if mentioned and previous.isdisjoint(mentioned):
                    continue
            if re.search(topic.evidence, key):
                yield line
        elif intro and not names:
            if is_action(key) or title_parts(line) or re.match(
                    r"^(?:(?:учебный |пет )?проект|стек|мой проект|в команде|нас было)\b", key):
                yield line
        elif stack and not names:
            if re.search(r"[a-z]{2,}|стек|технологи|питон", key):
                yield line
        elif names or (words & terms(line) and not broad):
            yield line
        elif broad and (is_action(key) or ("роль" in query and title_parts(line))
                        or ("проект" in query and re.match(r"^(?:(?:учебный|пет|мой) )?проект\b", key))):
            yield line


def quantities(line, topic):
    """Compare the requested measurement, not unrelated digits like a version or year."""
    text = line.lower().replace("ё", "е")
    if topic.quantity in {"duration", "experience"}:
        periods = re.findall(f"({NUMBER})" + r"\s*(лет|год|мес|недел)", text)
        return {(COUNT_WORDS.get(n, n), "год" if unit == "лет" else unit) for n, unit in periods}
    if topic.quantity == "people":
        values = re.findall(f"({NUMBER})" + r"\s*" + PEOPLE, text)
        if not values:
            values = re.findall(r"(?:нас было|в команде было|команда из|команда)\s*(" + NUMBER + ")", text)
    else:
        values = re.findall(NUMBER, text)
    return {COUNT_WORDS.get(n, n) for n in values}


def conflict(resume, spoken):
    return Reply(clarification="Данные расходятся. В резюме — " + resume.rstrip(".") +
                 ". В разговоре — " + spoken.rstrip(".") +
                 ". Уточните, какой вариант относится к этому проекту.")


def negative(line):
    return bool(re.search(r"\b(?:не|нет|никогда|без)\b", normalized(line)))


def equivalent(first, second):
    # A spoken restatement often has extra ASR words and a different verb aspect.
    a, b = terms(first), terms(second)
    return normalized(first) == normalized(second) or (
        len(a & b) >= 2 and (a <= b or b <= a) and negative(first) == negative(second)
        and re.findall(NUMBER, normalized(first)) == re.findall(NUMBER, normalized(second)))


class Evidence:
    def __init__(self, profile):
        self.resume = tuple(fragments(paragraphs(profile.resume)))
        self.spoken = tuple(fragments(clean_speech(s) for s in reversed(profile.spoken)))
        self.vacancy = tuple(fragments(profile.vacancy.splitlines()))

    def personal(self, question):
        reply = self.select(question)
        return compose([reply]) if reply else None

    def series(self, questions):
        previous = frozenset()
        replies = []
        for question in questions:
            reply = self.select(question, previous)
            replies.append(reply)
            previous = (technologies(question) or previous) if reply else frozenset()
        return replies

    def project_story(self, questions):
        """A project, its stack and its challenges form one answer. Never invent metrics."""
        query = normalized(questions[0])
        if not PROJECT_STORY.search(query) or TECH.search(query):
            return None
        if any(t.quantity and re.search(t.question, normalized(q)) for q in questions for t in TOPICS):
            return None
        if any(not re.search(r"проект|технологи|стек|инструмент|трудност|проблем|сложност|столкнул|"
                             r"реш[аи]л|решен|справи|справля|преодол|устран|итог|добил|получил|"
                             r"задач|результат|роль|работал|отвечал", normalized(q))
               or TECH.search(normalized(q)) for q in questions[1:]):
            return None
        subject = "ваш проект " + " ".join(sorted(technologies(query)))
        spoken = list(matches(self.spoken, subject, None, recent=True))
        # A labelled project is one block. Do not mix the next project's actions or results into it.
        markers = [i for i, line in enumerate(self.resume)
                   if re.match(r"^(?:(?:пет|учебный|мой)[ -])?проект\s*[—–:-]", line, re.I)]
        if markers:
            blocks = [self.resume[i:j] for i,j in zip(markers, markers[1:] + [len(self.resume)])]
            keys = technologies(query)
            blocks = [b for b in blocks if keys <= tokens(" ".join(b))]
            if blocks:
                focus = terms(query) | (terms(spoken[0]) if spoken else set())
                block = max(blocks, key=lambda b: len(focus & terms(" ".join(b))))
                parts = [block[0]]
                # Only use explicitly supplied facts for each stage of the story.
                for pattern in (r"^(задач|цель|требовал|нужно было|проблем|сложност|трудност)",
                                r"^(?:я |мы )?(?:реализ|разраб|настро|создал|решил|внедрил|оптимиз|добавил|исправил)",
                                r"^(?:результат|в итоге|итог|это позволило|удалось|после этого|в результате)"):
                    fact = next((f for f in block[1:] if re.match(pattern,normalized(f))), None)
                    if fact:
                        parts.append(fact)
                action = next((f for f in spoken if is_action(normalized(f))), None)
                if action and not any(equivalent(action, p) for p in parts):
                    parts.insert(-1 if len(parts)>1 and re.match(r"^(результат|в итоге|итог)",normalized(parts[-1]))
                                 else len(parts), action)
                return Reply(tuple(parts))
        resume = list(matches(self.resume, subject, None))
        if not (spoken or resume):
            return Reply(needs_example=True)
        return describe(subject, resume, spoken)

    def select(self, question, previous=frozenset()):
        """Return supported facts, a clarification or None for a general question."""
        query = normalized(question)
        if TECH.search(query) and not re.search("ваш|вы работали|лично вы", query):
            return None
        topic = next((t for t in TOPICS if re.search(t.question, query)), None)
        personal = PERSONAL.search(query) or INTRO.search(query)
        case = bool(CASE.search(query) and (personal or CASE_PERSONAL.search(query)))
        if not (topic or personal or case):
            return None
        spoken = list(matches(self.spoken, query, topic, recent=True, previous=previous))
        resume = list(matches(self.resume, query, topic, previous=previous))
        if case and not topic:
            # An introductory question may match any role. A specific incident
            # needs a relevant action, not merely a title or a list of skills.
            subject = terms(query) - CASE_FILLER
            failure = ADVERSE.search(query)

            def relevant(line):
                if failure and not ADVERSE.search(normalized(line)):
                    return False
                return len(line.split()) >= 4 and (not subject or bool(terms(line) & subject))

            spoken = [line for line in spoken if relevant(line)]
            resume = [line for line in resume if relevant(line)]
        if not topic and re.search(r"вы (?:назвали|сказали|говорили|упоминали)", query):
            spoken = list(self.spoken[:2])
            resume = []
        if not (spoken or resume):
            clarify = topic.missing if topic else "Уточните, какой реальный пример или факт можно привести."
            if topic and topic.quantity == "duration" and re.search(r"перв\w+ верси", query):
                clarify = "Сколько времени заняла разработка первой версии?"
            return Reply(clarification="Нет подтверждённых данных. " + clarify,
                         needs_example=case and not (topic and topic.quantity))

        if topic:
            if spoken and resume:
                a, b = (quantities(line, topic) for line in (spoken[0], resume[0]))
                if (a and b and a != b) or negative(spoken[0]) != negative(resume[0]):
                    return conflict(resume[0], spoken[0])
            return Reply(((spoken or resume)[0],))

        return describe(query, resume, spoken)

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


def describe(query, resume, spoken):
    general = not technologies(query)
    intro = general and INTRO.search(query)
    stack = STACK.search(query)
    broad = intro or general and re.search(r"проект|обязанност|ваш вклад|занимались|ваша роль", query)
    if intro or stack or "роль" in query:
        resume.sort(key=lambda line: not bool(title_parts(line)))
    elif not broad:
        resume.sort(key=lambda line: not bool(is_action(normalized(line))))
    if stack and resume:
        parts = title_parts(resume[0])
        if parts and parts[1]:
            return Reply(("Стек — " + parts[1],))
    limit = 3 if intro else 2 if broad else 1
    facts = list(dict.fromkeys(resume))[:limit]
    if not spoken:
        return Reply(tuple(facts))

    recent = spoken[0]
    if facts and not broad:
        common = terms(query) & terms(recent)
        best = terms(query) & terms(facts[0])
        if len(common) < len(best):
            return Reply(tuple(facts))
        if common & best and negative(recent) != negative(facts[0]):
            return conflict(facts[0], recent)
    # An explicit qualification from the candidate must not disappear in deduplication.
    if re.search(r"\b(?:только|лишь|исключительно|на самом деле)\b", normalized(recent)):
        return Reply((recent,))
    clean = next((line for line in resume if equivalent(line, recent)), recent)
    if clean not in facts:
        if clean in resume and not broad:
            return Reply((clean,))
        facts.append(clean)
    return Reply(tuple(facts))
