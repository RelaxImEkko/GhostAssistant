"""Recognize written instructions before the interview parser splits up their input."""
import re
from dataclasses import dataclass

from .questions import coding_task, normalized, sql_assignment

# Match the beginning of a request, not a verb quoted inside an interview question.
_LEAD = re.compile(
    r"^(?:(?:привет|пожалуйста|давай(?:те)?|теперь|тогда|а|и|мне|ты|вы|помоги(?:те)?|"
    r"прошу|не мог(?:ли|ла)? бы|(?:с)?мож(?:ешь|ете)(?: ли)?|можно(?: ли)?|"
    r"задача|просьба|please|(?:can|could|would) you) )+"
)
_ACTION = re.compile(
    r"^(?:(?:напиши|перепиши|допиши|реши|переведи|выведи|преобразуй|нарисуй|переделай|сделай|"
    r"посчитай|рассчитай|сократи|замени|сравни|дополни|оформи|удали|раздели|объедини|разбери|"
    r"построй|продолжи|подготовь|собери|исправь|добавь|составь|создай|покажи|найди|проверь|"
    r"поправь|почини|верни|сохрани|сверстай|вычисли|разработай|дай|подбери|придумай|"
    r"выполни|улучши|выбери|убери|вставь|выдели|предложи|сведи|разложи|распиши|"
    r"реализуй|сформулируй|[а-я]+ируй)(?:те)?|(?:нужен|нужн[аоы]|надо)(?! ли\b)|хочу чтобы|"
    r"написать|переписать|дописать|исправить|починить|поправить|найти|проверить|перевести|"
    r"дать|сделать|решить|добавить|показать|создать|составить|сократить|подготовить|сравнить|"
    r"придумать|вывести|посчитать|реализовать|сформулировать|[а-я]+ировать|"
    r"write|fix|debug|refactor|implement|solve|generate|create|translate|rewrite|draft|"
    r"convert|summarize|sort|add|give|make|format|calculate|review)\b"
)
_REFERENCE = re.compile(
    r"\b(?:предыдущ\w*|прошл\w*|тво\w*|этот|последн\w*) (?:ответ|текст|код|пример|вариант|письмо)\w*\b|"
    r"^(?:сократи|перефразируй|перепиши|добавь тесты|сделай короче|(?:переведи|перепиши) на \w+)$"
)
INSTRUCTIONS = (
    "Выполни просьбу пользователя. Сразу выдай готовый результат в требуемом формате и на указанном "
    "языке, по умолчанию по-русски. Не добавляй вводную фразу, определения и лишние разделы. "
    "Не придумывай факты и обстоятельства о пользователе. Не утверждай, что выполнил внешние действия. "
    "Проверь результат."
)
CODE_GUIDE = (
    " Сначала дай полную рабочую реализацию "
    "в блоке ``` с именем языка. Сохрани исходный язык, сигнатуры и внешние типы из условия. "
    "Проверь отступы, границы циклов и место возврата результата. Не оставляй пропуски. "
    "Для алгоритмической задачи без указанного языка используй Python 3, для запроса к БД — SQL. "
    "После кода кратко объясни решение и для алгоритма оцени время и память. "
    "Если просят только код, пояснения не добавляй."
)


@dataclass(frozen=True)
class DirectRequest:
    text: str
    previous: str = ""

    @property
    def prompt(self):
        if not self.previous:
            return self.text
        return f"Предыдущий ответ для обработки\n{self.previous}\n\nПросьба пользователя\n{self.text}"

    @property
    def instructions(self):
        if not coding_task(self.text):
            return INSTRUCTIONS
        guide = INSTRUCTIONS + CODE_GUIDE
        if sql_assignment(self.text) or re.search(r"\bsql\b", self.text, re.I):
            guide += (" Начни с блока ```sql и самого запроса. Сохрани имена таблиц и полей, даты, "
                      "условия, пороги и лимиты. Фильтруй строки до группировки, группы через HAVING. "
                      "Для выборки первых строк укажи сортировку. Если диалект не указан, используй PostgreSQL.")
        return guide


def direct_request(text, previous=""):
    lines = text.strip().splitlines()
    if not lines:
        return None
    # A standalone comparison is an interview question. Respect explicit output formats.
    lead = _LEAD.sub("", normalized(lines[0]))
    if (len(lines) == 1 and re.match(r"сравни(?:те|ть)?\b", lead)
            and not re.search(r"\b(?:таблиц\w*|формат\w*|только|кратко|коротко|списк\w*|json|csv|код\w*|\d+)\b", lead)
            and not _REFERENCE.search(lead)):
        return None
    # Check the instruction around a pasted block without modifying the block itself.
    edges = [lines[0], lines[-1]] if len(lines) > 1 else lines
    clauses = (part for line in edges for part in re.split(r"(?<=[.!?])\s+|,\s+(?!чтобы\b)(?=[а-яА-Я])", line))
    if not coding_task(text) and not any(_ACTION.match(_LEAD.sub("", normalized(part))) for part in clauses):
        return None
    if len(lines) == 1 and _REFERENCE.search(_LEAD.sub("", normalized(text))):
        return DirectRequest(text, previous[:max(0, 1700 - len(text))])
    return DirectRequest(text)
