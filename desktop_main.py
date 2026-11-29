"""로컬 강의노트 — 네이티브 프로그램 진입점 (exe).

- 하나만 실행: 이미 켜져 있으면 그 창을 앞으로 가져오고 끝나요
- 같은 프로세스 안에서 HTTP 서버(크롬 확장·영상 재생용)와 내장 AI 엔진을 켜요
- 크롬 확장의 '결과 보기'는 /api/app/show → 이 창에서 열려요
"""
import logging
import os
import sys
import threading
from pathlib import Path

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LocalLectureNote"
(HOME / "logs").mkdir(parents=True, exist_ok=True)
logging.basicConfig(filename=HOME / "logs" / "app.log", level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
log = logging.getLogger("desktop")
if sys.stdout is None:  # 창 프로그램(exe)은 콘솔이 없어요
    sys.stdout = open(HOME / "logs" / "server.log", "a", encoding="utf-8", buffering=1)
if sys.stderr is None:
    sys.stderr = sys.stdout

from PySide6.QtCore import QObject, Qt, Signal  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

KEY = "LocalLectureNote.single"


def send_to_running(msg):
    s = QLocalSocket()
    s.connectToServer(KEY)
    if s.waitForConnected(400):
        s.write(msg.encode("utf-8"))
        s.flush()
        s.waitForBytesWritten(400)
        s.disconnectFromServer()
        return True
    return False


class Bridge(QObject):
    """다른 스레드(서버)에서 온 '창 열기' 요청을 화면 스레드로 넘겨요."""

    show_req = Signal(str)

    def __init__(self, win):
        super().__init__()
        self.window = win
        self.show_req.connect(lambda p: win.bring_front(p or None), Qt.QueuedConnection)

    def show(self, path=None):  # app.main /api/app/show 에서 불러요
        self.show_req.emit(path or "")
        return True


def main():
    background = "--background" in sys.argv
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("로컬 강의노트")
    app.setQuitOnLastWindowClosed(False)
    if send_to_running("" if background else "show"):
        return 0

    from desktop import backend as be
    from desktop import theme

    theme.FAMILY = theme.load_fonts()
    theme.apply(app)
    app.setWindowIcon(theme.app_icon())

    fastapi_app = be.start_server()
    threading.Thread(target=lambda: log.info("내장 AI 엔진: %s", be.start_llm()), daemon=True).start()

    from desktop.mainwindow import MainWindow

    win = MainWindow()
    fastapi_app.state.desktop = Bridge(win)

    server = QLocalServer()
    QLocalServer.removeServer(KEY)
    server.listen(KEY)

    def on_conn():
        c = server.nextPendingConnection()
        c.waitForReadyRead(300)
        msg = bytes(c.readAll()).decode("utf-8", "ignore")
        if msg:
            win.bring_front(None if msg == "show" else msg)
    server.newConnection.connect(on_conn)

    if not background:
        win.show()
    log.info("시작 (frozen=%s)", getattr(sys, "frozen", False))
    code = app.exec()
    be.stop_all()
    return code


if __name__ == "__main__":
    sys.exit(main())
