"""Read a local document without invoking Word, running macros or following links."""
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

MAX_CHARS = 60000
MAX_FILE = 12 * 1024 * 1024


class ImportProblem(ValueError):
    pass


def _docx(path):
    with zipfile.ZipFile(path) as file:
        info = file.getinfo("word/document.xml")
        if info.file_size > MAX_FILE:
            raise ImportProblem("Документ слишком большой. Вставьте нужный фрагмент вручную.")
        xml = file.read(info)
    if b"<!DOCTYPE" in xml.upper():
        raise ImportProblem("Не удалось прочитать структуру DOCX. Вставьте текст вручную.")
    root = ElementTree.fromstring(xml)
    lines = []
    for paragraph in root.iterfind(".//{*}p"):
        content = []
        for node in paragraph.iter():
            name = node.tag.rsplit("}", 1)[-1]
            if name == "t":
                content.append(node.text or "")
            elif name in ("tab", "br", "cr"):
                content.append(" ")
        lines.append("".join(content))
    return "\n".join(lines)


def _pdf(path):
    from pypdf import PdfReader

    with path.open("rb") as stream:
        reader = PdfReader(stream)
        if reader.is_encrypted:
            raise ImportProblem("PDF защищён паролем. Вставьте текст вручную.")
        if len(reader.pages) > 40:
            raise ImportProblem("В PDF больше 40 страниц. Вставьте нужный фрагмент вручную.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)


def _txt(path):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if b"\x00" in raw:
        raise ImportProblem("Это не текстовый файл. Выберите TXT, DOCX или PDF.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251")


def read_document(path):
    path = Path(path)
    load = {".txt": _txt, ".docx": _docx, ".pdf": _pdf}.get(path.suffix.lower())
    if not load:
        raise ImportProblem("Выберите TXT, DOCX или PDF с текстовым слоем.")
    try:
        if path.stat().st_size > MAX_FILE:
            raise ImportProblem("Файл больше 12 МБ. Вставьте нужный фрагмент вручную.")
        text = load(path)
    except ImportProblem:
        raise
    except Exception as exc:
        raise ImportProblem("Файл не читается. Проверьте формат или вставьте текст вручную.") from exc
    text = "\n".join(re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip())
    if not text.strip():
        raise ImportProblem("Текст не найден. Для скана вставьте распознанный текст вручную.")
    if len(text) > MAX_CHARS:
        raise ImportProblem("В документе больше 60 000 символов. Вставьте нужную часть вручную.")
    return text
