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
hiddenimports = ["app.runtime", "app.notes", "app.paper", "app.handstyle", "app.mathrender", "app.export", "app.notices", "desktop.handstyle_panel", "desktop.calendar_view", "app.review", "app.course", "app.rag",
                 "desktop", "desktop.mainwindow", "desktop.lecture", "desktop.pages", "desktop.mindmap", "desktop.widgets",
                 "desktop.backend", "desktop.theme", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtMultimedia",
                 "PySide6.QtMultimediaWidgets", "PySide6.QtSvg", "PySide6.QtNetwork"]
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("yt_dlp")

for pkg in ("faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "av", "pymupdf", "pptx", "docx", "huggingface_hub", "ziamath", "ziafont", "latex2mathml"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "desktop_main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "nvidia", "webview", "pythonnet", "clr_loader", "pystray",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick3D", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtLocation", "PySide6.QtBluetooth"],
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
