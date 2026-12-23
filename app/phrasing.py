"""Turn selected Russian résumé facts into a short, speakable reply."""
import re
from dataclasses import dataclass

from .questions import normalized


@dataclass(frozen=True)
class Reply:
    facts: tuple[str, ...] = ()
    clarification: str = ""
    needs_example: bool = False


# Only restore an omitted subject for verbs that describe a personal action.
# In particular, "мы сделали" and "команда сделала" must retain their subject.
ACTION = re.compile(
    r"^(?:не )?(?:(?:разработал|разрабатывал|создал|создавал|писал|написал|делал|сделал|"
    r"проектировал|спроектировал|внедрил|внедрял|настроил|настраивал|автоматизировал|"
    r"ускорил|увеличил|снизил|повысил|сократил|оптимизировал|добавил|улучшил|"
    r"реализовал|доработал|перенес|перевел|запустил|выпустил|исправил|отвечал|"
    r"руководил|управлял|вел|проводил|помогал|участвовал|решал|поддерживал|"
    r"тестировал|проверял|использовал|применял|изучал|освоил|работал|окончил|"
    r"получил|решил|выбрал|собрал|подключил|интегрировал|занимал)[аи]?|занимался|учился|ушел|"
    r"занималась|училась|ушла|проектирую|работаю|занимаюсь|отвечаю|использую|"
    r"разрабатываю|знаю|умею|изучаю|пишу|веду)\b")
ROLE = re.compile(r"^(?:(?:junior|middle|senior|ведущий|старший|младший)\s+)?"
                  r"(?:[\w+#.]+-|[a-z+#.]+ )?(?:разработчик|инженер|программист|аналитик|"
                  r"тестировщик|дизайнер|менеджер|developer)(?:\s+(?:ПО|данных))?$", re.I)
PERIOD = r"(?:день|дня|дней|недел\w*|месяц\w*|год\w*|лет)"
VERSION = re.compile(r"^(?:разработка (?:1-й|первой) версии|(?:1-я|первая) версия) "
                     rf"заняла (.+? {PERIOD})$", re.I)
TASK = re.compile(r"^(?!.*\b(?:занял\w*|длил\w*|был\w*|велась|не|команд\w*|планируется)\b)"
                  r"(?:разработка|настройка|поддержка|автоматизация|оптимизация|"
                  r"интеграция|доработка|миграция|проектирование|тестирование|создание|внедрение) ")
ACTOR = re.compile(r"\b(?:я|мы|коллега|напарник|руководитель|заказчик|клиент|команда|разработчики)\b")


def title_parts(line):
    title, _, skills = line.rstrip(".").partition("·")
    if ROLE.fullmatch(title.strip()) and (not skills or "," in skills and not re.search(r"\d{4}|[–—]", skills)):
        return title.strip(), skills.strip()
    return None


def lower_first(text):
    return text[0].lower() + text[1:]


def clean_speech(text):
    return re.sub(r"^(?:(?:ну|эм|э+|окей|okay|вот)[, ]+)+", "", text, flags=re.I)


def stack_phrase(skills):
    items = skills.split(", ")
    if len(items) > 1 and not re.search(r"\b(?:и|или)\b|[()]", skills):
        skills = ", ".join(items[:-1]) + " и " + items[-1]
    return "В моём стеке " + skills


def phrase(fact):
    """Keep unknown formulations intact instead of guessing their meaning."""
    text = fact.strip().rstrip(".;, ")
    if not text:
        return ""
    key = normalized(text)
    if version := VERSION.fullmatch(text):
        return "На первую версию ушло " + version[1]
    if re.fullmatch(rf"[\w-]+ {PERIOD}", key):
        return "На это ушло " + lower_first(text)
    if key.startswith("в команде было "):
        return "У нас " + lower_first(text)
    if re.fullmatch(r"команда из \w+ (?:человек\w*|сотрудник\w*|разработчик\w*)", key):
        return "У нас в команде было " + text.split(maxsplit=2)[2]
    if re.match(r"^(?:учебный |пет-)?проект\s*[—–:-]", text, re.I):
        return "Мой " + lower_first(text)
    if re.match(r"^(?:мой )?(?:стек|технологии)\s*[—–:-]", text, re.I):
        return stack_phrase(re.split(r"\s*[—–:-]\s*", text, maxsplit=1)[1])
    if re.match(r"^(?:навыки|роль|должность)\s*[—–:-]", text, re.I):
        prefix = "Мои " if key.startswith("навыки") else "Моя "
        return prefix + re.sub(r"\s*[—–:-]\s*", " — ", lower_first(text), count=1)
    if parts := title_parts(text):
        role, skills = parts
        if role[0].isupper() and not role[:2].isupper():
            role = lower_first(role)
        return "Я " + role + (". " + stack_phrase(skills) if skills else "")
    if TASK.match(key):
        verb = "входило" if key.split()[0].endswith("ие") else "входила"
        return f"В мои задачи {verb} " + lower_first(text)
    if re.match(r"^вместе с \w+ (?:разработал|сделал|создал|написал)а?\b", key) and " я " not in key:
        return re.sub(r"^(Вместе с \w+) ", r"\1 я ", text, flags=re.I)
    if (action := ACTION.match(key)) and not ACTOR.search(key):
        actor = "Мы " if action[0].endswith("ли") else "Я "
        text = actor + lower_first(text)
    # Move the qualifier next to the subject without changing tense or ownership.
    text = re.sub(r"^Я (разработал[а]?|создал[а]?|написал[а]?) с нуля ", r"Я с нуля \1 ", text)
    return text[0].upper() + text[1:]


def compose(replies):
    """Merge a question series before rendering. Keep warnings outside the answer."""
    sentences, warnings, seen = [], [], set()
    for reply in replies:
        if reply.clarification and reply.clarification not in warnings:
            warnings.append(reply.clarification)
        for fact in reply.facts:
            text = phrase(fact)
            key = normalized(text)
            if not key or key in seen:
                continue
            seen.add(key)
            if sentences and len(sentences[-1]) + len(text) < 145:
                previous = sentences[-1]
                if previous.startswith("У нас в команде было ") and text.startswith("Проект длился "):
                    sentences[-1] += ", а сам " + lower_first(text)
                    continue
                if previous.startswith("Я ") and text.startswith("Я ") and ACTION.match(key[2:]):
                    if ACTION.match(normalized(previous)[2:]) and not re.search(r"[,.:]|\b(?:не|и|но)\b", previous):
                        sentences[-1] += " и " + text[2:]
                        continue
            if sentences and sentences[-1].startswith("Я ") and text.startswith("Я ") and ACTION.match(key[2:]):
                text = text[2].upper() + text[3:]
            sentences.append(text)
    answer = " ".join(s if s.endswith(("!", "…")) else s + "." for s in sentences)
    return "\n\n".join(filter(None, (answer, *warnings)))
