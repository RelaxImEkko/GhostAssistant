"""Reuse the application's vector mark as the Windows executable icon."""
from pathlib import Path
import sys
from PySide6.QtWidgets import QApplication

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from app.ui import INK, icon

app = QApplication([])
(root / "build").mkdir(exist_ok=True)
if not icon("wave", INK).pixmap(64, 64).save(str(root / "build/Replika.ico"), "ICO"):
    raise RuntimeError("Could not write Windows icon")
