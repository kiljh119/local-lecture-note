"""메인 창: 왼쪽 사이드바(추가·검색·메뉴·강의 목록·범위 도구) + 오른쪽 화면."""
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QGridLayout, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QSpinBox,
                               QStackedWidget, QSystemTrayIcon, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import backend as be
from . import theme
from .theme import T
from .widgets import IconButton, label, tool

MEDIA_FILTER = "강의 녹음·영상 (*.mp3 *.m4a *.wav *.aac *.ogg *.flac *.webm *.mp4 *.mov *.mkv *.avi);;모든 파일 (*.*)"


class AddDialog(QDialog):
    """파일 또는 링크로 강의 추가."""

    def __init__(self, parent, mode, path=None, courses=()):
        super().__init__(parent)
        self.setWindowTitle("강의 추가")
        self.setMinimumWidth(460)
        f = QFormLayout(self)
        f.setVerticalSpacing(10)
        f.setContentsMargins(22, 20, 22, 18)
        self.url = QLineEdit()
        if mode == "link":
            self.url.setPlaceholderText("유튜브 링크  또는  LMS 강의 페이지 주소")
            f.addRow("링크", self.url)
            f.addRow("", label("넣을 수 있는 주소\n"
                               "· 유튜브: youtube.com/watch?v=…, youtu.be/…\n"
                               "· LMS: 강의 영상이 나오는 페이지의 주소창 주소 그대로\n"
                               "   (예: mylms.korea.ac.kr/courses/12345/modules/items/67890)\n"
                               "   → 로그인된 크롬 확장이 대신 열어서 영상을 찾아요 (크롬이 켜져 있어야 해요)", "Faint", wrap=True))
        else:
            f.addRow("파일", label(path.split("\\")[-1].split("/")[-1], "Muted"))
        self.title = QLineEdit()
        self.title.setPlaceholderText("비우면 자동")
        self.course = QComboBox()
        self.course.setEditable(True)
        self.course.addItems([""] + list(courses))
        self.no = QSpinBox()
        self.no.setRange(0, 99)
        self.no.setSpecialValueText("—")
        self.lang = QComboBox()
        for k, v in (("", "자동 감지"), ("ko", "한국어"), ("en", "영어"), ("ja", "일본어"), ("zh", "중국어")):
            self.lang.addItem(v, k)
        f.addRow("제목", self.title)
        f.addRow("과목", self.course)
        f.addRow("몇 강", self.no)
        f.addRow("언어", self.lang)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("추가")
        bb.button(QDialogButtonBox.Ok).setObjectName("Primary")
        bb.button(QDialogButtonBox.Cancel).setText("취소")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self):
        return dict(title=self.title.text().strip(), course=self.course.currentText().strip(),
                    lecture_no=self.no.value() or None, language=self.lang.currentData())


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("로컬 강의노트")
        self.setWindowIcon(theme.app_icon())
        self.resize(1360, 880)
        self.setMinimumSize(980, 620)
        self.quitting = False
        self.current = None
        self.checked = set()
        self.lectures = []
        self._busy = False

        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._sidebar())
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        from .pages import HomePage

        self.show_page(HomePage(self))
        self._tray()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_list)
        self.timer.start(2500)
        self.refresh_list()
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: self.search.setFocus())
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.add_file)
        QTimer.singleShot(600, self._first_run_check)

    # ---------- 사이드바 ----------
    def _sidebar(self):
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(268)
        v = QVBoxLayout(side)
        v.setContentsMargins(12, 14, 12, 12)
        v.setSpacing(6)

        top = QHBoxLayout()
        self.brand_ic = QLabel()
        top.addWidget(self.brand_ic)
        top.addWidget(label("로컬 강의노트", "Brand"))
        top.addStretch(1)
        self.dot = QLabel("●")
        self.dot.setToolTip("AI 엔진 상태")
        top.addWidget(self.dot)
        self.theme_btn = tool("moon", "다크·라이트 전환", self.toggle_theme)
        top.addWidget(self.theme_btn)
        v.addLayout(top)
        v.addSpacing(6)

        add = QHBoxLayout()
        b1 = IconButton("파일", "plus", "Primary")
        b1.clicked.connect(self.add_file)
        b1.setToolTip("녹음·영상 파일 추가 (Ctrl+O)")
        b2 = IconButton("링크", "link")
        b2.clicked.connect(self.add_link)
        b2.setToolTip("유튜브·고려대 LMS 링크로 추가")
        add.addWidget(b1, 1)
        add.addWidget(b2, 1)
        v.addLayout(add)

        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("전 과목 강의 내용 검색   Ctrl+F")
        self.search.returnPressed.connect(self.do_search)
        v.addWidget(self.search)
        v.addSpacing(4)

        self.nav = {}
        for key, ic, text in (("review", "repeat", "오늘 복습"), ("schedule", "calendar", "일정·과제"),
                              ("extension", "link", "크롬 확장 연결"), ("settings", "settings", "설정")):
            b = IconButton(text, ic, "Nav")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.open_nav(k))
            v.addWidget(b)
            self.nav[key] = b
        self.nav_badges = {}

        v.addSpacing(8)
        v.addWidget(label("강의", "Eyebrow"))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(0)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(False)
        self.tree.itemClicked.connect(self._item_clicked)
        self.tree.itemChanged.connect(self._item_checked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context)
        v.addWidget(self.tree, 1)

        v.addWidget(label("체크한 강의로", "Eyebrow"))
        rg = QGridLayout()
        rg.setSpacing(4)
        for k, (ic, text, fn) in enumerate((("chat", "질문", self.range_ask), ("compass", "정리", self.range_overview),
                                            ("pen", "시험지", self.range_exam), ("link", "외부 AI", self.range_external))):
            b = IconButton(text, ic)
            b.clicked.connect(fn)
            rg.addWidget(b, k // 2, k % 2)
        v.addLayout(rg)

        def ref():
            self.brand_ic.setPixmap(theme.icon("book", T["accent"]).pixmap(18, 18))
            self.theme_btn.setIcon(theme.icon("sun" if theme.mode() == "dark" else "moon", T["text2"]))
        ref()
        theme.on_change(ref)
        return side

    def toggle_theme(self):
        theme.apply(QApplication.instance(), "light" if theme.mode() == "dark" else "dark")
        self.refresh_list(force=True)

    # ---------- 강의 목록 ----------
    def refresh_list(self, force=False):
        try:
            ls = be.lectures()
        except Exception:  # noqa: BLE001
            return
        sig = [(m["id"], m.get("title"), m.get("course"), m.get("status"), m.get("progress"), m.get("lecture_no")) for m in ls]
        changed = force or sig != getattr(self, "_sig", None)
        self.lectures = ls
        if changed:
            self._sig = sig
            self._build_tree(ls)
            page = self.stack.currentWidget()
            if hasattr(page, "on_list_changed"):
                page.on_list_changed(ls)
        self._busy = any(m["status"] not in ("완료", "실패") for m in ls)
        self.timer.setInterval(2000 if self._busy else 8000)
        if not hasattr(self, "_hc") or self._hc % 6 == 0:
            be.run(be.health, on_done=self._set_dot)
        self._hc = getattr(self, "_hc", 0) + 1

    def _set_dot(self, h):
        ok = h["llm"].get("ok") and h["llm"].get("loaded", True) is not False
        self.dot.setStyleSheet(f"color:{T['ok'] if ok else T['danger']}; font-size:9px;")
        self.dot.setToolTip("AI 엔진 연결됨" if ok else "AI 엔진에 연결되지 않았어요 — 설정에서 확인하세요")

    def _build_tree(self, ls):
        self.tree.blockSignals(True)
        self.tree.clear()
        groups = {}
        for m in ls:
            groups.setdefault(m.get("course") or "미분류", []).append(m)
        for course, items in groups.items():
            g = QTreeWidgetItem([course])
            g.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            g.setCheckState(0, Qt.Checked if all(x["id"] in self.checked for x in items) else Qt.Unchecked)
            g.setForeground(0, theme.QColor(T["text3"]))
            f = g.font(0)
            f.setPointSizeF(8.5)
            f.setWeight(theme.QFont.DemiBold)
            g.setFont(0, f)
            g.setData(0, Qt.UserRole, ("course", course))
            self.tree.addTopLevelItem(g)
            for m in items:
                st = m.get("status")
                done = st == "완료"
                sub = be.fmt(m["duration"]) if done and m.get("duration") else ("실패" if st == "실패" else (f"{st} {m['progress']}%" if m.get('progress') is not None else st))
                title = (f"{m['lecture_no']}강 · " if m.get("lecture_no") else "") + m["title"]
                it = QTreeWidgetItem([f"{title}\n{sub}"])
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Checked if m["id"] in self.checked else Qt.Unchecked)
                it.setData(0, Qt.UserRole, ("lecture", m["id"]))
                it.setToolTip(0, m["title"] + (f"\n오류: {m.get('error')}" if st == "실패" else ""))
                if st == "실패":
                    it.setForeground(0, theme.QColor(T["danger"]))
                elif not done:
                    it.setForeground(0, theme.QColor(T["text2"]))
                g.addChild(it)
                if m["id"] == self.current:
                    it.setSelected(True)
            g.setExpanded(True)
        self.tree.blockSignals(False)

    def _item_clicked(self, it, col):
        kind, val = it.data(0, Qt.UserRole)
        if kind == "lecture":
            self.open_lecture(val)

    def _item_checked(self, it, col):
        kind, val = it.data(0, Qt.UserRole)
        on = it.checkState(0) == Qt.Checked
        if kind == "lecture":
            (self.checked.add if on else self.checked.discard)(val)
        else:
            self.tree.blockSignals(True)
            for i in range(it.childCount()):
                c = it.child(i)
                c.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
                (self.checked.add if on else self.checked.discard)(c.data(0, Qt.UserRole)[1])
            self.tree.blockSignals(False)

    def _context(self, pos):
        it = self.tree.itemAt(pos)
        if not it or it.data(0, Qt.UserRole)[0] != "lecture":
            return
        lid = it.data(0, Qt.UserRole)[1]
        m = QMenu(self)
        m.addAction("열기", lambda: self.open_lecture(lid))
        m.addAction("학습자료 다시 만들기", lambda: be.regen(lid, "all"))
        m.addSeparator()
        m.addAction("삭제", lambda: self.delete_lecture(lid))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ---------- 화면 전환 ----------
    def show_page(self, w):
        old = self.stack.currentWidget()
        self.stack.addWidget(w)
        self.stack.setCurrentWidget(w)
        if old is not None and old is not w:
            self.stack.removeWidget(old)
            if hasattr(old, "cleanup"):
                old.cleanup()
            old.deleteLater()
        for k, b in self.nav.items():
            b.setChecked(getattr(w, "nav_key", None) == k)

    def open_lecture(self, lid, tab=None, seek=None):
        from .lecture import LectureView

        self.current = lid
        self.show_page(LectureView(self, lid, tab=tab, seek=seek))
        self._build_tree(self.lectures)

    def open_nav(self, key):
        from . import pages

        self.current = None
        page = {"review": pages.ReviewPage, "schedule": pages.SchedulePage, "extension": pages.ExtensionPage,
                "settings": pages.SettingsPage}[key](self)
        self.show_page(page)

    def go_home(self):
        from .pages import HomePage

        self.current = None
        self.show_page(HomePage(self))

    def do_search(self):
        from .pages import SearchPage

        q = self.search.text().strip()
        if q:
            self.current = None
            self.show_page(SearchPage(self, q))

    def checked_done(self):
        ids = [m["id"] for m in self.lectures if m["id"] in self.checked and m["status"] == "완료"]
        if not ids:
            QMessageBox.information(self, "범위 선택", "왼쪽 목록에서 처리가 끝난 강의를 체크하세요.\n과목 이름을 체크하면 그 과목 전체가 선택돼요.")
        return ids

    def range_ask(self):
        from .pages import RangeAskPage

        ids = self.checked_done()
        if ids:
            self.current = None
            self.show_page(RangeAskPage(self, ids))

    def range_overview(self):
        from .pages import RangeOverviewPage

        ids = self.checked_done()
        if ids:
            self.current = None
            self.show_page(RangeOverviewPage(self, ids))

    def range_external(self):
        from .pages import ExternalAskDialog

        ids = self.checked_done()
        if ids:
            ExternalAskDialog(self, ids).exec()

    def range_exam(self):
        from .pages import ExamDialog

        ids = self.checked_done()
        if ids:
            ExamDialog(self, ids).exec()

    # ---------- 추가·삭제 ----------
    def courses(self):
        return sorted({m.get("course") for m in self.lectures if m.get("course")})

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "강의 파일 선택", "", MEDIA_FILTER)
        if not path:
            return
        d = AddDialog(self, "file", path, self.courses())
        if d.exec():
            m = be.add_file(path, **d.values())
            if m.get("duplicate"):
                QMessageBox.information(self, "이미 있는 강의예요", f"이 파일은 이미 '{m.get('title')}'(으)로 추가돼 있어서 그 강의를 열어요.")
            self.refresh_list(force=True)
            self.open_lecture(m["id"])

    def add_link(self):
        d = AddDialog(self, "link", courses=self.courses())
        if d.exec():
            url = d.url.text().strip()
            if not url:
                return
            try:
                m = be.add_url(url, **d.values())
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "추가하지 못했어요", getattr(e, "detail", None) or str(e))
                return
            if m.get("duplicate"):
                QMessageBox.information(self, "이미 있는 강의", "이미 받아쓴 강의라서 그 강의를 열었어요.")
            self.refresh_list(force=True)
            self.open_lecture(m["id"])

    def delete_lecture(self, lid):
        m = next((x for x in self.lectures if x["id"] == lid), {})
        if QMessageBox.question(self, "강의 삭제", f"'{m.get('title', '')}'을(를) 삭제할까요?\n받아쓰기와 학습자료가 모두 지워져요.") == QMessageBox.Yes:
            be.delete(lid)
            if self.current == lid:
                self.go_home()
            self.refresh_list(force=True)

    # ---------- 트레이 ----------
    def _tray(self):
        self.tray = QSystemTrayIcon(theme.app_icon(), self)
        self.tray.setToolTip("로컬 강의노트")
        m = QMenu()
        m.addAction("강의노트 열기", self.bring_front)
        m.addAction("처음 설정", lambda: (self.bring_front(), self.open_setup()))
        m.addAction("크롬 확장 연결", lambda: (self.bring_front(), self.open_nav("extension")))
        self.auto_act = QAction("윈도우 시작 시 자동 실행", m, checkable=True)
        self.auto_act.setChecked(autostart_enabled())
        self.auto_act.toggled.connect(set_autostart)
        m.addAction(self.auto_act)
        m.addSeparator()
        m.addAction("종료", self.quit_app)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: self.bring_front() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()

    def open_setup(self):
        from .pages import SetupPage

        self.current = None
        self.show_page(SetupPage(self))

    def bring_front(self, path=None):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if path:
            self.handle_path(path)

    def handle_path(self, path):
        """크롬 확장이 보낸 '/?open=ID', '/#schedule' 같은 주소를 화면으로."""
        from urllib.parse import parse_qs, urlparse

        u = urlparse(path)
        q = parse_qs(u.query)
        if q.get("open"):
            self.open_lecture(q["open"][0])
        elif q.get("q"):
            self.search.setText(q["q"][0])
            self.do_search()
        elif u.fragment in ("review", "schedule", "extension", "settings"):
            self.open_nav(u.fragment)
        elif u.fragment == "setup":
            self.open_setup()

    def closeEvent(self, e):
        if self.quitting:
            e.accept()
            return
        e.ignore()
        self.hide()
        if not getattr(self, "_told", False):
            self.tray.showMessage("로컬 강의노트", "창을 닫아도 트레이에서 계속 실행돼요 (크롬 확장·받아쓰기 유지).\n완전히 끄려면 트레이 아이콘 → 종료.",
                                  QSystemTrayIcon.Information, 4000)
            self._told = True

    def quit_app(self):
        self.quitting = True
        be.stop_all()
        self.tray.hide()
        QApplication.instance().quit()

    def _first_run_check(self):
        def done(rt):
            if (rt.get("frozen") or rt.get("provider") == "builtin") and not rt.get("ready"):
                self.open_setup()
        be.run(be.runtime_status, on_done=done)


# ---------- 자동 실행 ----------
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
    import sys
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "LocalLectureNote", 0, winreg.REG_SZ, f'"{sys.executable}" --background')
        else:
            try:
                winreg.DeleteValue(k, "LocalLectureNote")
            except OSError:
                pass
