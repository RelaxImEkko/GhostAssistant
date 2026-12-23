"""Short-lived local model processes for the benchmark."""
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from .startup import INSTRUCT_FILE, paths

RUNTIME = paths()
HOME = RUNTIME.home
MODELS = HOME / "models"
WHISPER = HOME / "bin/whisper/Release/whisper-server.exe"
LLAMA = HOME / "bin/llama/llama-server.exe"
LOCAL = RUNTIME.local
AUDIO = RUNTIME.audio
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SESSION_KEY = secrets.token_urlsafe(32)
DEFAULT_MODEL = "instruct-2507"
TEXT_MODELS = {
    DEFAULT_MODEL: ("Qwen3 4B Instruct-2507", INSTRUCT_FILE),
    "qwen3": ("Qwen3 4B", "Qwen3-4B-Q4_K_M.gguf"),
    "qwen3.5": ("Qwen3.5 4B", "Qwen3.5-4B-Q4_K_M.gguf"),
}


def model_folders():
    yield MODELS
    for key in ("REPLIKA_PACKAGE_MODELS", "REPLIKA_MODEL_DIR"):
        if os.environ.get(key):
            yield Path(os.environ[key])


def available_models():
    """Only offer known, locally installed GGUF files. Prefer the bundled copy."""
    found = {}
    for base in model_folders():
        for folder in (base, base / "comparison"):
            for key, (_, filename) in TEXT_MODELS.items():
                if key in found:
                    continue
                path = folder / filename
                try:
                    if path.is_file() and path.stat().st_size:
                        found[key] = path
                except OSError:
                    continue
    return found


@contextmanager
def serving(exe, model, args, *, shutdown=None):
    """Run only on loopback. Keep temporary model logs out of the repository."""
    for path in (exe, model):
        if not path.is_file():
            raise FileNotFoundError(path)
    LOCAL.mkdir(exist_ok=True)
    # Interactive sessions must not persist engine diagnostics or transcripts.
    log_path = LOCAL / (exe.stem + ".log") if shutdown is None else Path(os.devnull)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    command = [exe, "-m", model, "--host", "127.0.0.1", "--port", str(port), *args]
    with log_path.open("wb") as log:
        started = time.perf_counter()
        proc = subprocess.Popen(command, cwd=exe.parent, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT,
                                creationflags=0 if sys.stdin and sys.stdin.isatty() else subprocess.CREATE_NO_WINDOW)
        try:
            while time.perf_counter() - started < 90:
                if shutdown is not None and shutdown.is_set():
                    raise InterruptedError()
                if proc.poll() is not None:
                    raise RuntimeError(f"{exe.name} exited ({proc.returncode}). See {log_path}")
                try:
                    with HTTP.open(url + "/health", timeout=1) as resp:
                        if resp.status == 200:
                            break
                except urllib.error.HTTPError as error:
                    # Several versions of whisper-server only expose /inference.
                    if error.code == 404 and exe == WHISPER:
                        break
                except OSError:
                    pass
                time.sleep(0.06)
            else:
                raise TimeoutError(f"{exe.name} not ready. See {log_path}")
            yield url, proc, round(time.perf_counter() - started, 3)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


def speech_engine(size, threads=6, audio_ctx=0, shutdown=None):
    if size not in ("base", "small"):
        raise ValueError(size)
    return serving(WHISPER, MODELS / f"ggml-{size}.bin",
                   ["-l", "ru", "-ng", "-t", str(threads), "-nt", "-nf",
                    "-bo", "1", "-bs", "1", "-ac", str(audio_ctx)], shutdown=shutdown)


def nvidia_device():
    devices = subprocess.check_output([LLAMA, "--list-devices"], stderr=subprocess.STDOUT,
                                      creationflags=subprocess.CREATE_NO_WINDOW, text=True,
                                      encoding="utf-8", errors="replace", timeout=15)
    device = next((line.split(":")[0].strip() for line in devices.splitlines()
                   if "NVIDIA" in line and line.strip().startswith("Vulkan")), None)
    if not device:
        raise RuntimeError(f"NVIDIA Vulkan device missing. {devices}")
    return device


def answer_engine(shutdown=None, model_id=DEFAULT_MODEL):
    if model_id not in TEXT_MODELS:
        raise ValueError(model_id)
    model = available_models().get(model_id)
    if model is None:
        raise FileNotFoundError(TEXT_MODELS[model_id][1])
    device = nvidia_device()
    return serving(LLAMA, model,
                   ["--device", device, "-ngl", "99", "-c", "2048", "-np", "1",
                    "-b", "256", "-ub", "128", "--no-ui", "--offline",
                    "--cache-ram", "0", "--reasoning", "off", "--api-key", SESSION_KEY],
                   shutdown=shutdown)
