"""Postprocess generated interview prose, never edit code or the user's source text."""
import re
from .questions import normalized

_BULLET = re.compile(r"^\s*[-•*]\s+")
_DANGLING = re.compile(r"\b(?:и|в|на|для|что|чтобы|через|или|по|при|из|с|но|от|к|без|как|например|который|также|потому что)$", re.I)


def _duplicate(key, previous):
    if key in previous:
        return True
    # Compare long bullets only. Protect negation, numbers and technical identifiers.
    words = set(key.split())
    anchors = re.compile(r"\b(?:не|нет|только|без|[a-z0-9_+#]+)\b")
    for other in previous:
        old = set(other.split())
        if min(len(words), len(old)) < 6 or set(anchors.findall(key)) != set(anchors.findall(other)):
            continue
        if len(words & old) / len(words | old) >= .84:
            return True
    return False


def polish(text, truncated=False):
    if not text.strip() or "```" in text:
        return text
    lines = text.rstrip().splitlines()
    result, bullets = [], []
    for i, line in enumerate(lines):
        value = line.strip()
        if value in ("---", "***"):
            continue
        bullet = _BULLET.match(line)
        if value.startswith("#"):
            bullets.clear()
        open_bold = value.count("**") % 2
        if i == len(lines)-1 and (truncated or _DANGLING.search(value) or
                                  (open_bold and not value.endswith((".", "!", "?")))):
            # Discard only the incomplete tail. Do not invent a missing conclusion.
            last = list(re.finditer(r'[.!?][»")*]*(?=\s|$)', line))
            if last:
                line = line[:last[-1].end()]
            elif result or bullet:
                break
        if line.count("**") % 2:
            line = line[:line.rfind("**")] + line[line.rfind("**")+2:]
        if line.count("\x60") % 2:
            pos = line.rfind("\x60")
            line = line[:pos] + line[pos+1:]
        if bullet:
            if open_bold and (i+1 == len(lines) or not lines[i+1].strip()) and not line.endswith((".", "!", "?")):
                continue
            key = normalized(line)
            if not key or _duplicate(key, bullets):
                continue
            bullets.append(key)
        result.append(line)
    while result and (not result[-1].strip() or result[-1].startswith("#")):
        result.pop()
    return "\n".join(result).rstrip()


class Prose:
    """Stream tokens as they arrive. Correct only the current answer when a section ends."""
    def __init__(self, notify):
        self.notify = notify
        self.visible = ""
        self.limited = False

    def write(self, text):
        self.visible += text
        self.notify("piece", text)

    def limit(self):
        self.limited = True

    def finish_section(self, start):
        original = self.visible[start:]
        clean = polish(original, self.limited)
        if self.limited and not re.search(r"[.!?][»*)]*$", clean) and not _BULLET.search(clean):
            clean = "Ответ не завершён. Уточните, какую часть разобрать подробнее."
        self.limited = False
        if clean != original:
            self.visible = self.visible[:start] + clean
            self.notify("revise", self.visible)
        return clean
