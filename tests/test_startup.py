import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from app import engines
from app.startup import Runtime, ocr_command, missing_components


class StartupTests(unittest.TestCase):
    def test_windowed_server_runs_without_a_console_or_log_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            exe = root / "engine.exe"
            model = root / "fixture.bin"
            exe.touch()
            model.touch()
            with (patch.object(engines, "LOCAL", root), patch("sys.stdin", None),
                  patch.object(engines.HTTP, "open") as request, patch("subprocess.Popen") as launch):
                launch.return_value.poll.return_value = None
                request.return_value.__enter__.return_value.status = 200
                with engines.serving(exe, model, [], shutdown=threading.Event()):
                    self.assertEqual(launch.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)
                launch.return_value.terminate.assert_called_once()
            self.assertFalse(list(root.glob("*.log")))

    def test_build_uses_private_data_folder_and_packaged_samples(self):
        root = Path("C:/Program Files/Реплика")
        data = Path("C:/Users/Test/AppData/Local")
        runtime = Runtime.resolve(True, root, {"LOCALAPPDATA": str(data), "INTERVIEW_HOME": "E:/Models"})
        self.assertEqual(runtime.local, data / "Replika" / ".local")
        self.assertEqual(runtime.audio, root / "audio")
        self.assertEqual(runtime.home, Path("E:/Models"))
        self.assertNotEqual(runtime.local, root / ".local")

    def test_source_keeps_working_directories(self):
        root = Path("D:/project")
        runtime = Runtime.resolve(False, root, {})
        self.assertEqual(runtime.audio, root / ".local/audio")
        self.assertEqual(runtime.home, Path("D:/InterviewAssistant"))

    def test_standalone_ocr_reuses_executable_without_python(self):
        path = "D:/Тест приложения/Реплика.exe"
        with patch("sys.executable", path), patch("sys.frozen", True, create=True):
            program, args = ocr_command(720, 340, "auto")
        self.assertEqual(program, path)
        self.assertEqual(args, ["--ocr", "720", "340", "auto"])

    def test_source_ocr_uses_same_environment(self):
        with patch("sys.executable", "D:/Project/.venv/Scripts/pythonw.exe"):
            program, args = ocr_command(720, 340, "ru")
        self.assertEqual(Path(program).name, "python.exe")
        self.assertEqual(args, ["-X", "utf8", "-m", "app.ocr", "720", "340", "ru"])

    def test_check_files_before_launching_servers(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            missing = missing_components(root)
            self.assertIn("models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf", missing)
            self.assertIn("models/ggml-small.bin", missing)
            self.assertIn("bin/llama/llama-server.exe", missing)
            for name in missing:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x")
            self.assertFalse(missing_components(root))
            (root / "models/ggml-small.bin").write_bytes(b"")
            self.assertEqual(missing_components(root), ["models/ggml-small.bin"])
