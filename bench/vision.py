"""Run a separate model on three generated diagrams. Never capture the desktop."""
import base64
import re
import time
from threading import Event

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication

from app.answers import stream_answer
from app.engines import LLAMA, MODELS, SESSION_KEY, serving, answer_engine
from bench.memory import Memory
from bench.screen import solutions

CASES = (
    ({"P": (110, 180), "D": (350, 180), "A": (590, 180)}, ("P->D", "D->A")),
    ({"K": (350, 60), "G": (120, 310), "Y": (580, 310)}, ("K->Y", "K->G")),
    ({"B": (100, 70), "C": (600, 70), "R": (600, 290), "S": (100, 290)},
     ("B->C", "C->R", "R->S", "S->B")),
)


def diagram(nodes, edges):
    image = QImage(700, 360, QImage.Format_RGB32)
    image.fill(Qt.white)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.setFont(QFont("Segoe UI", 21, QFont.Bold))
    for edge in edges:
        a, b = [QPointF(*nodes[k]) for k in edge.split("->")]
        delta = b-a
        u = delta / (delta.x()**2 + delta.y()**2)**.5
        v = QPointF(-u.y(), u.x())
        tip = b - u*42
        p.setPen(QPen(Qt.black, 4))
        p.drawLine(a + u*42, tip)
        p.setBrush(Qt.black)
        p.drawPolygon(QPolygonF([tip, tip-u*19+v*9, tip-u*19-v*9]))
    for key, (x, y) in nodes.items():
        p.setBrush(Qt.white)
        p.setPen(QPen(Qt.black, 3))
        box = QRectF(x-40, y-40, 80, 80)
        p.drawEllipse(box)
        p.drawText(box, Qt.AlignCenter, key)
    p.end()
    out = QBuffer()
    out.open(QIODevice.WriteOnly)
    image.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(bytes(out.data())).decode()


def check_vision():
    app = QApplication.instance() or QApplication([])
    model = MODELS / "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
    projector = MODELS / "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"
    args = ["--mmproj", projector, "-ngl", "99", "-c", "2048", "-np", "1",
            "-ub", "128", "-b", "256", "--offline", "--no-ui", "--api-key", SESSION_KEY]
    with serving(LLAMA, model, args, shutdown=Event()) as (url, proc, elapsed):
        print("Vision startup", elapsed, flush=True)
        with Memory(proc) as memory:
            for nodes, expected in CASES:
                content = [{"type": "image_url", "image_url": {"url": diagram(nodes, expected)}},
                           {"type": "text", "text": "Read the directed graph. For each arrow output source->target. "
                                                     "Use exactly one edge per line, no other text."}]
                start = time.perf_counter()
                result = "".join(s for _,s in stream_answer(url, content, "Read diagrams accurately.", 100))
                seen = set(re.findall(r"[A-Z]->[A-Z]", result.upper().replace(" ", "").replace("→", "->")))
                print(expected, repr(result), "exact", seen == set(expected), round(time.perf_counter()-start, 2), flush=True)
        print("Peak MiB RAM/GPU", memory.peak_ram, memory.peak_gpu, flush=True)


if __name__ == "__main__":
    try:
        check_vision()
    finally:
        with answer_engine(Event()) as (url, proc, elapsed):
            print("Text model restart", elapsed, flush=True)
            with Memory(proc) as memory:
                solutions(url)
            print("Peak MiB RAM/GPU", memory.peak_ram, memory.peak_gpu, flush=True)
