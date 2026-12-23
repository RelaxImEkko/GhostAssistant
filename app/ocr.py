"""Windows OCR helper. Only BGRA pixels in stdin and extracted text in stdout."""
import asyncio
import re
import statistics
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Word:
    text: str
    x: float
    width: float
    y: float = 0
    height: float = 0


def format_lines(rows):
    if not rows:
        return ""
    left = min(row[0].x for row in rows)
    widths = [w.width / len(w.text) for row in rows for w in row if len(w.text) >= 2]
    cell = max(1, statistics.median(widths) if widths else 10)
    lines = []
    for row in rows:
        offset = round((row[0].x - left) / cell)
        indent = min(offset, 32) if offset >= 2 else 0
        text = " ".join(w.text for w in row)
        text = re.sub(r"\s+([,;.:)\]])", r"\1", text)
        lines.append(" " * indent + text)
    return "\n".join(lines)


def rows_of(words):
    # Windows sometimes returns an operator or a number as a separate line.
    rows = []
    for word in sorted(words, key=lambda w: w.y):
        if not rows or word.y - rows[-1][0].y > max(word.height, rows[-1][0].height) * .68:
            rows.append([])
        rows[-1].append(word)
    return [sorted(row, key=lambda w: w.x) for row in rows]


def bilingual(english, russian, check_digits):
    # Keep English punctuation and variable names on lines of code. Use the
    # Russian reading for Cyrillic words at the same position in prose.
    words = list(english)
    for row in rows_of(russian):
        prose = any(re.search("[а-яё]{3}", w.text, re.I) for w in row)
        code = any(w.text.lower() in {"select", "from", "where", "return", "def", "function", "class", "import"}
                   for w in row)
        for w in row:
            number = w.text.isdecimal()
            if not number and (not prose or code or not re.search("[а-яё]", w.text, re.I)):
                continue
            overlaps = [e for e in words if abs(e.y - w.y) < max(e.height, w.height) * .65
                        and min(w.x + w.width, e.x + e.width) - max(e.x, w.x) > .5 * min(e.width, w.width)]
            if number:
                if len(overlaps) == 1 and overlaps[0].text != w.text:
                    digits = check_digits(w)
                    if digits:
                        words.remove(overlaps[0])
                        words.append(Word(digits, w.x, w.width, w.y, w.height))
                elif not overlaps:
                    words.append(w)
                continue
            if any(re.search(r"\d", e.text) for e in overlaps) and not re.search("[а-яё]{3}", w.text, re.I):
                continue
            if len(w.text) == 1 and w.text.lower() not in "авиокуся" and overlaps:
                continue
            for other in overlaps:
                words.remove(other)
            words.append(w)
    return words


async def extract(data, width, height, mode):
    from .printed import recover
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    writer = DataWriter()
    writer.write_bytes(data)
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, width, height)
    results = {}
    try:
        for tag in ("en-US", "ru") if mode == "auto" else (mode,):
            engine = OcrEngine.try_create_from_language(Language(tag))
            if engine is None:
                continue
            result = await engine.recognize_async(bitmap)
            words = []
            for line in result.lines:
                for item in line.words:
                    box = item.bounding_rect
                    words.append(Word(item.text, box.x, box.width, box.y + box.height / 2, box.height))
            results[tag] = words
    finally:
        bitmap.close()
        writer.close()
    if not results:
        raise RuntimeError("Missing Windows OCR language")
    def digits(w):
        return recover(data, width, height, w.x-1, w.y-w.height/2-2,
                       w.x+w.width+1, w.y+w.height/2+2, True)

    words = (bilingual(results["en-US"], results["ru"], digits) if all(results.values()) and len(results) == 2
             else next((words for words in results.values() if words), []))
    rows = rows_of(words)
    for row in rows:
        for i in reversed(range(1, len(row))):
            a, b = row[i-1:i+1]
            start, end = a.x+a.width, b.x
            size = max(a.height, b.height)
            if size < end-start < size*6:
                op = recover(data, width, height, start+1, a.y-size*.7, end-1, a.y+size*.7, False)
                if op:
                    row.insert(i, Word(op, start, end-start))
    return format_lines(rows)


def pipe(stream, handle, mode):
    """Windowed Python may omit sys.std* even when Qt supplies redirected pipes."""
    if stream is not None:
        return stream.buffer
    import ctypes
    import msvcrt
    import os
    get_handle = ctypes.windll.kernel32.GetStdHandle
    get_handle.restype = ctypes.c_void_p
    flags = os.O_BINARY | (os.O_RDONLY if mode == "rb" else os.O_WRONLY)
    return os.fdopen(msvcrt.open_osfhandle(get_handle(handle), flags), mode)


def main(args):
    if len(args) != 3 or args[2] not in ("auto", "en-US", "ru"):
        return 2
    width, height = map(int, args[:2])
    if not (0 < width <= 3000 and 0 < height <= 2400):
        return 2
    # Initialize Qt before importing WinRT, in this isolated worker only.
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication([])
    pixels = pipe(sys.stdin, -10, "rb").read(width * height * 4)
    if len(pixels) != width * height * 4:
        return 2
    output = pipe(sys.stdout, -11, "wb")
    output.write(asyncio.run(extract(pixels, width, height, args[2])).encode("utf-8"))
    output.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
