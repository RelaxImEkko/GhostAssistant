import runpy
import tempfile
import unittest
from pathlib import Path


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.bundle = runpy.run_path(str(Path(__file__).resolve().parents[1] / "packaging/bundle.py"))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_assets_exclude_user_data_unused_engines_and_vision_models(self):
        files = self.bundle["asset_files"]
        for path in self.bundle["ASSETS"]:
            target = self.home / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(b"fixture")
        for extra in ("models/Qwen3VL-2B-Instruct-Q4_K_M.gguf", "models/mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf",
                      "bin/llama/unused.exe", "models/gigaam-v4/profile.json",
                      "bin/llama/debug.log", "bin/whisper/Release/meeting.wav"):
            (self.home / extra).touch()
        chosen = {name for name, _ in files(self.home)}
        self.assertIn("models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf", chosen)
        self.assertNotIn("models/Qwen3-4B-Q4_K_M.gguf", chosen)
        self.assertIn("models/ggml-small.bin", chosen)
        self.assertIn("bin/llama/ggml-vulkan.dll", chosen)
        self.assertEqual(chosen, set(self.bundle["ASSETS"]))

    def test_missing_models_fail_before_writing_a_release(self):
        with self.assertRaises(FileNotFoundError):
            list(self.bundle["asset_files"](self.home))

    def test_oversize_windows_binary_is_not_published(self):
        check = self.bundle["check_executable_size"]
        check(3_346_000_000)
        with self.assertRaises(ValueError):
            check(4_898_896_994)

    def test_bundle_uses_only_offline_samples_from_runtime(self):
        files = self.bundle["runtime_files"]
        for path in ("Replika.exe", "_internal/audio/00.wav", "_internal/audio/04.wav",
                     "_internal/Qt6Core.dll", ".local/profile.json", "_internal/audio/private.wav"):
            target = self.home / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            list(files(self.home))
