"""Build the single Windows distribution from a reviewed runtime and offline assets."""
import hashlib
import os
import re
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
ASSETS = (
    "models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "models/ggml-small.bin",
    *("models/gigaam-v4/" + f for f in (
        "config.json", "LICENSE.txt", "v4_rnnt_encoder.int8.onnx", "v4_rnnt_e2e_vocab.txt",
        "v4_rnnt_e2e_decoder.int8.onnx", "v4_rnnt_e2e_joint.int8.onnx")),
    *("bin/llama/" + f for f in (
        "llama-server.exe", "llama-server-impl.dll", "llama.dll", "llama-common.dll",
        "mtmd.dll", "ggml.dll", "ggml-base.dll", "ggml-vulkan.dll", "libomp.dll", "LICENSE-LLVM-OpenMP")),
    *("bin/whisper/Release/" + f for f in (
        "whisper-server.exe", "whisper.dll", "ggml.dll", "ggml-base.dll", "SDL2.dll")),
)


def asset_files(home):
    for name in ASSETS:
        path = home / name
        if not path.is_file() or not path.stat().st_size:
            raise FileNotFoundError(path)
        yield name, path
    for folder in ("bin/llama", "bin/whisper/Release"):
        for path in sorted((home / folder).glob("ggml-cpu-*.dll")):
            if re.fullmatch(r"ggml-cpu-[a-z0-9]+\.dll", path.name):
                yield path.relative_to(home).as_posix(), path


def check_executable_size(size):
    # A valid ZIP64 archive can still fail to start as a Windows executable.
    if size >= 2**32:
        raise ValueError("Executable exceeds the 4 GiB limit. Keep optional models outside the package.")


def runtime_files(folder):
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        name = path.relative_to(folder).as_posix()
        if (".local" in path.relative_to(folder).parts or path.name in {"profile.json", "keys.txt"}
                or path.suffix.lower() in {".log", ".env", ".pem", ".key"}
                or (path.suffix.lower() == ".wav" and name not in ("_internal/audio/00.wav", "_internal/audio/04.wav"))):
            raise ValueError(f"Unexpected private file: {name}")
        yield name, path


def inventory(kind, files):
    rows = []
    for name, path in files:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        rows.append(f"{kind}\t{name}\t{path.stat().st_size}\t{digest}\n")
    return "".join(rows)


def main():
    home = Path(os.environ.get("INTERVIEW_HOME", "D:/InterviewAssistant"))
    runtime = BUILD / "payload/Replika"
    for name in ("Replika.exe", "_internal/audio/00.wav", "_internal/audio/04.wav"):
        if not (runtime / name).is_file():
            raise FileNotFoundError(runtime / name)
    assets = list(asset_files(home))
    app = list(runtime_files(runtime))
    entries = {"resources": assets, "runtime": app}
    catalog = BUILD / "catalog.tsv"
    catalog.write_text("".join(inventory(key, files) for key, files in entries.items()),
                       encoding="utf-8", newline="\n")
    print(f"Packaging {len(app)} program files and {len(assets)} engine and model files", flush=True)
    stub = BUILD / "Launcher.exe"
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([csc, "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001",
                    "/r:System.IO.Compression.dll", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
                    "/win32icon:" + str(BUILD / "Replika.ico"), "/resource:" + str(catalog) + ",Catalog",
                    "/out:" + str(stub), ROOT / "packaging/Launcher.cs"], check=True)
    output = ROOT / "dist/Реплика.exe"
    output.parent.mkdir(exist_ok=True)
    temporary = output.with_suffix(".partial")
    with temporary.open("wb") as stream:
        stream.write(stub.read_bytes())
        with zipfile.ZipFile(stream, "w", allowZip64=True, compresslevel=2) as archive:
            for kind, files in entries.items():
                for name, path in files:
                    mode = zipfile.ZIP_STORED if path.stat().st_size > 64*1024*1024 else zipfile.ZIP_DEFLATED
                    archive.write(path, kind + "/" + name, compress_type=mode)
    check_executable_size(temporary.stat().st_size)
    with zipfile.ZipFile(temporary) as archive:
        assert len(archive.infolist()) == len(app) + len(assets)
    temporary.replace(output)
    print(f"{output}  {output.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
