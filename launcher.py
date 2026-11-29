"""로컬 강의노트 실행기 (exe 진입점).

- 강의노트 서버(127.0.0.1:8765)와 내장 AI 엔진(llama-server)을 켜요
- 프로그램 창(Edge WebView2)으로 강의노트를 열어요. 창을 닫아도 트레이에 남아 크롬 확장이 계속 동작해요
- 트레이 메뉴: 강의노트 열기 · 처음 설정 · 크롬 확장 연결 · 자동 실행 · 종료
- 이미 실행 중이면 기존 창을 앞으로 가져오고 끝나요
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
            break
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
    for seg in [((16, 22), (32, 26), (48, 22)), ((16, 22), (16, 44)), ((48, 22), (48, 44)), ((16, 44), (32, 48), (48, 44)), ((32, 26), (32, 48))]:
        d.line(seg, fill="white", width=3)
    return img


# ---------- 프로그램 창 ----------
class Desktop:
    """프로그램 창을 서버에 연결해서, 크롬 확장이 '결과 보기'를 누르면 이 창에서 열리게 해요."""

    def __init__(self):
        self.window = None
        self.quitting = False

    def show(self, path=None):
        if not self.window:
            webbrowser.open(URL + (path or "/"))
            return False
        # TODO(0.6.1): 서버 스레드에서 창을 다루면 프로그램이 꺼지는 문제 확인 필요 (restore/on_top 제거, 검증 전)
        try:
            if path:
                self.window.load_url(URL + path)
            self.window.show()
        except Exception:  # noqa: BLE001
            log.exception("창 열기 실패")
            webbrowser.open(URL + (path or "/"))
        return True


desk = Desktop()


def make_tray(server):
    import pystray

    from app import runtime

    def quit_app(icon, *_):
        desk.quitting = True
        runtime.stop_llm()
        server.should_exit = True
        icon.stop()
        if desk.window:
            desk.window.destroy()

    menu = pystray.Menu(
        pystray.MenuItem("강의노트 열기", lambda *_: desk.show(), default=True),
        pystray.MenuItem("처음 설정", lambda *_: desk.show("/#setup")),
        pystray.MenuItem("크롬 확장 연결", lambda *_: desk.show("/#extension")),
        pystray.MenuItem("윈도우 시작 시 자동 실행", lambda *_: set_autostart(not autostart_enabled()),
                         checked=lambda item: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("종료", quit_app),
    )
    return pystray.Icon("LocalLectureNote", tray_icon_image(), "로컬 강의노트", menu)


def main():
    background = "--background" in sys.argv
    if already_running():
        if not background:  # 이미 켜져 있으면 그 창을 앞으로
            import requests

            try:
                if not requests.post(URL + "/api/app/show", json={}, timeout=2).json().get("handled"):
                    webbrowser.open(URL)
            except Exception:  # noqa: BLE001
                webbrowser.open(URL)
        return
    log.info("시작 (frozen=%s)", getattr(sys, "frozen", False))
    server = start_server()
    threading.Thread(target=start_llm, daemon=True).start()

    from app.main import app as fastapi_app

    fastapi_app.state.desktop = desk
    tray = make_tray(server)
    tray.run_detached()

    try:
        import webview

        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # LMS·유튜브·새 창 링크는 기본 브라우저로
        webview.settings["ALLOW_DOWNLOADS"] = True  # Anki·PDF·요약 내려받기
        desk.window = webview.create_window("로컬 강의노트", URL, width=1320, height=880, min_size=(900, 600),
                                            hidden=background, background_color="#FFFDF9", text_select=True)

        def on_closing():
            if desk.quitting:
                return True
            desk.window.hide()  # 닫기 = 트레이로 숨기기 (확장·받아쓰기는 계속)
            try:
                tray.notify("창을 닫아도 트레이에서 계속 실행돼요. 완전히 끄려면 트레이 아이콘 → 종료", "로컬 강의노트")
            except Exception:  # noqa: BLE001
                pass
            return False

        desk.window.events.closing += on_closing
        webview.start(private_mode=False, storage_path=str(HOME / "webview"), icon=None)
    except Exception:  # noqa: BLE001  WebView2가 없으면 브라우저로
        log.exception("프로그램 창을 열지 못해 브라우저로 열어요")
        desk.window = None
        if not background:
            webbrowser.open(URL)
        while not server.should_exit:
            time.sleep(1)
    finally:
        from app import runtime

        runtime.stop_llm()
        try:
            tray.stop()
        except Exception:  # noqa: BLE001
            pass
        log.info("종료")


if __name__ == "__main__":
    main()
