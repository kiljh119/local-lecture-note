"""로컬 강의노트 실행기 (exe 진입점).

- 강의노트 서버(127.0.0.1:8765)와 내장 AI 엔진(llama-server)을 켜요
- 브라우저로 앱을 열고, 시스템 트레이에 아이콘을 둬요 (열기 · 처음 설정 · 크롬 확장 · 자동 실행 · 종료)
- 이미 실행 중이면 브라우저만 열고 끝나요
"""
import logging
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

PORT = 8765
URL = f"http://127.0.0.1:{PORT}"
HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LocalLectureNote"
HOME.mkdir(parents=True, exist_ok=True)
(HOME / "logs").mkdir(exist_ok=True)
logging.basicConfig(filename=HOME / "logs" / "app.log", level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("launcher")

# 창 없는(windowed) exe에서는 stdout이 없어서 uvicorn 로그가 실패하지 않게
if sys.stdout is None:
    sys.stdout = open(HOME / "logs" / "server.log", "a", encoding="utf-8", buffering=1)
if sys.stderr is None:
    sys.stderr = sys.stdout


def already_running():
    import requests

    try:
        return requests.get(URL + "/api/ping", timeout=1).ok
    except Exception:  # noqa: BLE001
        return False


def start_server():
    import uvicorn

    from app.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if already_running():
            return server
        time.sleep(0.1)
    return server


def start_llm():
    from app import config, runtime

    if config.get("llm_provider") == "builtin" and runtime.ready():
        log.info("내장 AI 엔진 시작: %s", runtime.start_llm())


# ---------- 윈도우 시작 시 자동 실행 ----------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "LocalLectureNote")
            return True
    except OSError:
        return False


def set_autostart(on):
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "LocalLectureNote", 0, winreg.REG_SZ, f'"{sys.executable}" --background')
        else:
            try:
                winreg.DeleteValue(k, "LocalLectureNote")
            except OSError:
                pass


def tray_icon_image():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=(79, 77, 196))
    # 펼친 노트
    d.line((16, 22, 32, 26, 48, 22), fill="white", width=3)
    d.line((16, 22, 16, 44), fill="white", width=3)
    d.line((48, 22, 48, 44), fill="white", width=3)
    d.line((16, 44, 32, 48, 48, 44), fill="white", width=3)
    d.line((32, 26, 32, 48), fill="white", width=3)
    return img


def run_tray(server):
    import pystray

    from app import runtime

    def open_app(*_):
        webbrowser.open(URL)

    def open_setup(*_):
        webbrowser.open(URL + "/#setup")

    def open_ext(*_):
        runtime.open_extension_install()

    def toggle_auto(icon, item):
        set_autostart(not autostart_enabled())

    def quit_app(icon, *_):
        icon.visible = False
        runtime.stop_llm()
        server.should_exit = True
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("강의노트 열기", open_app, default=True),
        pystray.MenuItem("처음 설정", open_setup),
        pystray.MenuItem("크롬 확장 설치", open_ext),
        pystray.MenuItem("윈도우 시작 시 자동 실행", toggle_auto, checked=lambda item: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("종료", quit_app),
    )
    icon = pystray.Icon("LocalLectureNote", tray_icon_image(), "로컬 강의노트", menu)
    icon.run()


def main():
    background = "--background" in sys.argv
    if already_running():
        if not background:
            webbrowser.open(URL)
        return
    log.info("시작 (frozen=%s)", getattr(sys, "frozen", False))
    server = start_server()
    threading.Thread(target=start_llm, daemon=True).start()
    if not background:
        webbrowser.open(URL)
    try:
        run_tray(server)
    except Exception:  # noqa: BLE001  트레이를 못 쓰는 환경이면 서버만 유지
        log.exception("트레이 아이콘 실패")
        while not server.should_exit:
            time.sleep(1)
    finally:
        from app import runtime

        runtime.stop_llm()
        log.info("종료")


if __name__ == "__main__":
    main()
