"""A small, text-only subset of Markdown for streaming locally generated hints."""
import re
from html import escape

from .tasks import plain_code

HEADINGS = {"подробный ответ": 20, "основной ответ": 18, "ключевые моменты": 18,
            "пример": 18, "важно": 18, "ограничения": 18}


def inline(text):
    # Escape model output before adding our own markup. Never load images or links.
    safe = escape(text)
    safe = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", safe)
    return re.sub(r"`([^`\n]+)`", r'<span style="font-family: Consolas; color:#d5dcff">\1</span>', safe)


def render(text, font_size=14):
    blocks = []
    code = plain_code(text)
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            code = not code
            continue
        if code:
            blocks.append('<p style="margin:0;white-space:pre;font-family:Consolas">' + escape(line) + '</p>')
            continue
        if not stripped:
            continue
        title = stripped.strip(" #*:").strip()
        size = HEADINGS.get(title.casefold(), 18 if stripped.startswith("#") else 0)
        if size:
            size += max(11, font_size) - 14
            margin = 0 if not blocks else (11 if blocks[-1].endswith("</b></p>") and "font-size:" in blocks[-1] else 24)
            blocks.append(f'<p style="margin:{margin}px 0 6px;font-size:{size}px"><b>{escape(title)}</b></p>')
        elif re.match(r"^[-•*]\s", stripped):
            blocks.append('<p style="margin:0 0 0 21px;line-height:112%">• ' + inline(stripped[2:].lstrip()) + '</p>')
        else:
            blocks.append('<p style="margin:0;line-height:112%">' + inline(stripped) + '</p>')
    return "".join(blocks)
