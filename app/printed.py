"""Conservative pixel checks for isolated comparisons and disputed digit strings."""
from functools import lru_cache

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QImage, QPainter


def normalized(mask):
    cropped = mask[mask.any(axis=1)]
    cropped = cropped[:, cropped.any(axis=0)]
    h, w = cropped.shape
    if min(h, w) < 3:
        return None
    y, x = np.indices((24, 18))
    return cropped[((y+.5)*h/24).astype(int), ((x+.5)*w/18).astype(int)], w/h


@lru_cache(maxsize=2)
def alphabet(numeric):
    references = []
    for family in ("Consolas", "Cascadia Mono", "Segoe UI"):
        for size in (18, 21, 28, 36):
            font = QFont(family)
            font.setPixelSize(size)
            for char in "0123456789" if numeric else "<>=":
                image = QImage(64, 64, QImage.Format_ARGB32)
                image.fill(Qt.white)
                painter = QPainter(image)
                painter.setFont(font)
                painter.drawText(5, 48, char)
                painter.end()
                shape = normalized(np.frombuffer(image.constBits(), np.uint8).reshape(64, 64, 4)[:, :, 1] < 128)
                if shape:
                    references.append((char, *shape))
    return references


def recover(data, width, height, x1, y1, x2, y2, numeric):
    pixels = np.frombuffer(data, np.uint8).reshape(height, width, 4)
    patch = pixels[max(0, int(y1)):int(y2), max(0, int(x1)):int(x2), 1]
    if not patch.size or int(patch.max()) - int(patch.min()) < 80:
        return ""
    mid = (int(patch.max()) + int(patch.min())) / 2
    mask = patch < mid if np.median(patch) > mid else patch > mid
    runs = np.where(np.diff(np.r_[False, mask.any(axis=0), False]))[0].reshape(-1, 2)
    if not 1 <= len(runs) <= (12 if numeric else 2):
        return ""
    result = ""
    for start, end in runs:
        shape = normalized(mask[:, start:end])
        if shape is None:
            return ""
        glyph, ratio = shape
        score, char = min((np.mean(glyph != target) + .25 * abs(ratio - aspect), symbol)
                          for symbol, target, aspect in alphabet(numeric))
        if score > (.19 if numeric else .15):
            return ""
        result += char
    return result if numeric or result in ("<", ">", "=", "<=", ">=", "==", "<>") else ""
