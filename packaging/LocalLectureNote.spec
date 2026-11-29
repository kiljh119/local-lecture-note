# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 빌드 설정 — 실행: packaging\build.bat
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "app" / "static"), "app/static"),
    (str(ROOT / "app" / "fonts"), "app/fonts"),
    (str(ROOT / "extension"), "extension"),
    (str(ROOT / "packaging" / "app.ico"), "."),
]
binaries = []
hiddenimports = ["app.runtime", "app.notes", "app.review", "app.course", "app.rag", "pystray._win32"]
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("yt_dlp")

for pkg in ("faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "av", "pymupdf", "pptx", "docx", "huggingface_hub",
            "webview", "clr_loader", "pythonnet"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "nvidia"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LocalLectureNote",
    console=False,
    icon=str(ROOT / "packaging" / "app.ico"),
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LocalLectureNote")
