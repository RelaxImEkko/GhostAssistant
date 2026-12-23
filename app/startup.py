"""Resolve immutable program files separately from private per-user state."""
import os
import sys
from dataclasses import dataclass
from pathlib import Path

INSTRUCT_FILE = "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
REQUIRED = (
    "bin/llama/llama-server.exe", "bin/llama/llama-server-impl.dll",
    "bin/llama/ggml-vulkan.dll", "bin/whisper/Release/whisper-server.exe",
    "bin/whisper/Release/whisper.dll", "models/ggml-small.bin",
    "models/" + INSTRUCT_FILE,
)


@dataclass(frozen=True)
class Runtime:
    home: Path
    local: Path
    audio: Path

    @classmethod
    def resolve(cls, frozen, root, env):
        home = Path(env.get("INTERVIEW_HOME", "D:/InterviewAssistant"))
        if frozen:
            local = Path(env["LOCALAPPDATA"]) / "Replika" / ".local"
            return cls(home, local, root / "audio")
        return cls(home, root / ".local", root / ".local/audio")


def paths():
    return Runtime.resolve(getattr(sys, "frozen", False), Path(__file__).resolve().parents[1], os.environ)


def missing_components(folder):
    missing = []
    for name in REQUIRED:
        try:
            path = folder / name
            if path.is_file() and path.stat().st_size:
                continue
        except OSError:
            pass
        missing.append(name)
    return missing


def ocr_command(width, height, mode):
    args = [str(width), str(height), mode]
    if getattr(sys, "frozen", False):
        return sys.executable, ["--ocr", *args]
    return str(Path(sys.executable).with_name("python.exe")), ["-X", "utf8", "-m", "app.ocr", *args]


def packaged_main():
    if sys.argv[1:2] == ["--ocr"]:
        from .ocr import main as ocr_main
        return ocr_main(sys.argv[2:])

    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    app = QApplication(sys.argv)
    app.setApplicationName("Реплика")
    folder = paths().home
    while missing := missing_components(folder):
        message = ("Не найдены компоненты приложения. Запустите полный файл сборки для восстановления "
                   "или выберите папку с каталогами bin и models.\n\n" + "\n".join(missing))
        if QMessageBox.question(None, "Реплика  •  Выбрать папку?", message) != QMessageBox.Yes:
            return 1
        chosen = QFileDialog.getExistingDirectory(None, "Папка с движками и моделями")
        if not chosen:
            return 1
        folder = Path(chosen)
    os.environ["INTERVIEW_HOME"] = str(folder)
    try:
        paths().local.mkdir(exist_ok=True, parents=True)
    except OSError:
        QMessageBox.warning(None, "Реплика", "Не удалось создать папку настроек в LocalAppData.")
        return 1
    from .main import main
    return main()
