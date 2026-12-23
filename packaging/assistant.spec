# PyInstaller windowed payload. The outer EXE adds the local engines and models.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata, collect_dynamic_libs

root = Path(SPECPATH).parent
audio = root / ".local/audio"
datas = [(str(audio / name), "audio") for name in ("00.wav", "04.wav")]
datas += collect_data_files("onnx_asr")
datas += copy_metadata("onnx-asr")
a = Analysis([str(root / "packaging/entry.py")],
             pathex=[str(root)],
             binaries=collect_dynamic_libs("winrt"), datas=datas,
             hiddenimports=collect_submodules("winrt") + collect_submodules("sqlglot.dialects") + ["onnx_asr.models.gigaam"],
             excludes=["tkinter", "pytest", "matplotlib", "IPython", "pandas", "torch", "scipy"],
             hookspath=[str(root / "packaging/hooks")], runtime_hooks=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Replika",
          icon=str(root / "build/Replika.ico"), console=False, upx=False,
          debug=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Replika", strip=False, upx=False)
