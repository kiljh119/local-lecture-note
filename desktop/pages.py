"""홈 · 오늘 복습 · 일정 · 검색 · 범위 질문/정리 · 시험지 · 설정 · 처음 설정 · 크롬 확장."""
import html
import time
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QPageLayout, QPageSize, QPdfWriter, QShortcut, QTextDocument
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QLineEdit, QMessageBox, QProgressBar, QPushButton, QRadioButton, QSizePolicy, QSpinBox,
                               QVBoxLayout, QWidget)

from . import backend as be
from . import theme
from .theme import T
from .widgets import Card, IconButton, Markdown, Scroll, Spinner, clear, hline, label, no_emoji, row, tool


def page(title, eyebrow=None, sub=None, max_width=860):
    s = Scroll(max_width=max_width)
    s.setObjectName("Page")
    if eyebrow:
        s.add(label(eyebrow.upper(), "Eyebrow"))
    s.add(label(title, "H1", wrap=True))
    if sub:
        s.add(label(sub, "Muted", wrap=True))
    s.body.addSpacing(6)
    return s


# ---------- 홈 ----------
class HomePage(Scroll):
    def __init__(self, win):
        super().__init__(max_width=720, margins=(40, 80, 40, 40))
        self.win = win
        self.add(label("LOCAL LECTURE NOTE", "Eyebrow"))
        h = label("강의를 듣고 나면,\n정리는 여기서.", "H1")
        h.setStyleSheet("font-size:34px; font-weight:600; letter-spacing:-1px;")
        self.add(h)
        self.add(label("녹음·영상 파일, 유튜브 링크, 고려대 LMS 강의를 넣으면 받아쓰기부터 요약·핵심 개념·퀴즈·플래시카드·마인드맵·"
                       "시험지까지 이 컴퓨터에서 만들어요. 강의가 밖으로 나가지 않아요.", "Muted", wrap=True))
        b1 = IconButton("강의 파일 올리기", "plus", "Primary")
        b1.clicked.connect(win.add_file)
        b2 = IconButton("링크로 추가", "link")
        b2.clicked.connect(win.add_link)
        self.add(row(b1, b2, "stretch"))
        self.body.addSpacing(18)
        grid = QHBoxLayout()
        for ic, t, d, fn in (("repeat", "오늘 복습", "헷갈린 개념과 틀린 문제부터", lambda: win.open_nav("review")),
                             ("calendar", "일정·과제", "LMS 마감을 한눈에", lambda: win.open_nav("schedule")),
                             ("link", "크롬 확장", "LMS·유튜브에서 바로 보내기", lambda: win.open_nav("extension"))):
            c = Card()
            c.setCursor(Qt.PointingHandCursor)
            ib = label()
            ib.setPixmap(theme.icon(ic, T["accent"]).pixmap(20, 20))
            c.add(ib)
            c.add(label(t, "H3"))
            c.add(label(d, "Muted", wrap=True))
            c.mousePressEvent = lambda e, f=fn: f()
            grid.addWidget(c)
        self.add(grid)
        self.body.addSpacing(10)
        self.add(label("단축키  Ctrl+O 파일 추가 · Ctrl+F 검색 · 스페이스 재생/카드 뒤집기", "Faint"))
        self.end()


# ---------- 오늘 복습 ----------
class ReviewPage(QWidget):
    nav_key = "review"

    def __init__(self, win):
        super().__init__()
        self.setObjectName("Page")
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(40, 28, 40, 30)
        v.addWidget(label("SPACED REPETITION", "Eyebrow"))
        v.addWidget(label("오늘 복습", "H1"))
        self.info = label("", "Muted")
        v.addWidget(self.info)
        from .widgets import FlipCard

        self.face = FlipCard()
        self.face.clicked.connect(self.flip)
        v.addWidget(self.face, 1)
        self.ctrl = QHBoxLayout()
        v.addLayout(self.ctrl)
        t = be.review_today()
        self.queue = t["due"] + t["new"]
        self.total = t["total"]
        self.i, self.back, self.undo = 0, False, None
        for k, r in (("1", "다시"), ("2", "어려웠어요"), ("3", "알아요"), ("4", "쉬웠어요")):
            QShortcut(QKeySequence(k), self, activated=lambda rr=r: self.back and self.rate(rr))
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.flip)
        self.draw()

    def flip(self):
        if self.i < len(self.queue):
            self.back = not self.back
            self.draw()

    def draw(self):
        clear(self.ctrl)
        if self.i >= len(self.queue):
            self.face.set("오늘 복습을 마쳤어요\n\n" + f"전체 카드 {self.total}장 · 다음 복습은 날짜가 되면 다시 올라와요")
            self.info.setText("")
            if self.undo:
                b = QPushButton("되돌리기")
                b.clicked.connect(self.do_undo)
                self.ctrl.addWidget(b)
            self.ctrl.addStretch(1)
            return
        c = self.queue[self.i]
        self.info.setText(f"{self.i + 1} / {len(self.queue)}  ·  {c['lecture']}" + ("  ·  헷갈려요" if c.get("mark") == "confused" else "")
                          + "   —   스페이스: 뒤집기 · 1~4: 평가")
        self.face.set(no_emoji(c["back"] if self.back else c["front"]), self.back)
        self.ctrl.addStretch(1)
        if self.back:
            for r in ("다시", "어려웠어요", "알아요", "쉬웠어요"):
                b = QPushButton(r)
                if r == "알아요":
                    b.setObjectName("Primary")
                b.clicked.connect(lambda _=False, rr=r: self.rate(rr))
                self.ctrl.addWidget(b)
        else:
            b = QPushButton("뒤집기")
            b.setObjectName("Primary")
            b.clicked.connect(self.flip)
            self.ctrl.addWidget(b)
        go = IconButton("강의에서 보기", "play", "Ghost")
        go.clicked.connect(lambda: self.win.open_lecture(c["lid"], tab="transcript", seek=c.get("time") or 0))
        stop = QPushButton("그만 보기")
        stop.clicked.connect(self.suspend)
        self.ctrl.addWidget(go)
        self.ctrl.addWidget(stop)
        if self.undo:
            u = QPushButton("되돌리기")
            u.clicked.connect(self.do_undo)
            self.ctrl.addWidget(u)
        self.ctrl.addStretch(1)

    def _style(self, back):
        return (f"QPushButton{{background:{T['surface2'] if back else T['surface']}; border:1px solid {T['line2']}; border-radius:12px;"
                f"font-size:{16 if back else 22}px; font-weight:{400 if back else 600}; padding:28px;}}")

    def rate(self, r):
        c = self.queue[self.i]
        res = be.review_rate(c["id"], r)
        self.undo = (c["id"], res.get("prev"), self.i)
        if r == "다시":
            self.queue.append(c)
        self.i += 1
        self.back = False
        self.draw()

    def suspend(self):
        be.review_rate(self.queue[self.i]["id"], suspend=True)
        self.undo = None
        self.i += 1
        self.back = False
        self.draw()

    def do_undo(self):
        cid, prev, i = self.undo
        be.review_rate(cid, undo=True, restore=prev)
        self.i, self.undo, self.back = i, None, False
        self.draw()


# ---------- 일정·과제 ----------
class _NoticeRow(QWidget):
    """공지 한 줄: 요약(굵게) + 종류·과목·날짜. 누르면 자세히."""

    def __init__(self, n, on_click):
        super().__init__()
        self.on_click = on_click
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("NoticeRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"#NoticeRow{{border-radius:8px;}} #NoticeRow:hover{{background:{T['hover']};}}")
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 6, 8, 6)
        left = QVBoxLayout()
        left.setSpacing(2)
        title = no_emoji(n.get("summary") or n.get("title", "")).strip()
        left.addWidget(label(title, "H3", wrap=True))
        when = time.strftime("%m/%d", time.localtime(n["date"])) if n.get("date") else ""
        kind = "메시지" if n.get("kind") == "message" else "공지"
        meta = [kind, _short_course(n.get("course", "")), when]
        if n.get("summary"):  # 요약이 따로 있을 때만 원래 제목을 덧붙여요 (같은 글 두 번 안 보이게)
            meta.append(no_emoji(n.get("title", "")).strip())
        if not n.get("done"):
            meta.append("AI 정리 기다리는 중")
        if n.get("events"):
            meta.append(f"일정 {len(n['events'])}개")
        m = label(" · ".join(x for x in meta if x), "Faint", wrap=True)
        left.addWidget(m)
        h.addLayout(left, 1)
        h.addWidget(label("›", "Faint"))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.on_click()


def _short_course(c):
    """'[261R (서울-학부)미적분학및연습I(CALCULUS WITH LAB I)-07분반]' → '미적분학및연습I'."""
    import re

    t = re.sub(r"^\[?\s*\d{3}[A-Z]?\s*\([^)]*\)\s*", "", str(c or "")).strip(" []")
    t = re.sub(r"\([^()]*[A-Za-z][^()]*\)", "", t)  # 영어 과목명 괄호
    t = re.sub(r"-\s*\w+분반$", "", t).strip(" -")
    return t or str(c or "")


class NoticeDialog(QDialog):
    """공지·메시지 자세히: AI 요약, 중요한 내용, 찾은 일정, 원문 전체, LMS 열기."""

    def __init__(self, parent, n):
        super().__init__(parent)
        self.setWindowTitle("공지 자세히" if n.get("kind") != "message" else "메시지 자세히")
        self.resize(680, 640)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = Scroll(margins=(26, 22, 26, 12), align="left")
        outer.addWidget(sc, 1)
        kind = "메시지" if n.get("kind") == "message" else "공지"
        when = time.strftime("%Y년 %m월 %d일 %H:%M", time.localtime(n["date"])) if n.get("date") else ""
        sc.add(label(f"{kind} · {_short_course(n.get('course', ''))}", "Eyebrow"))
        sc.add(label(no_emoji(n.get("title", "")).strip(), "H2", wrap=True, select=True))
        sc.add(label(" · ".join(x for x in (when, n.get("course", "")) if x), "Faint", wrap=True))
        if n.get("summary"):
            c = Card(flat=True)
            c.add(label("AI 요약", "Eyebrow"))
            c.add(label(no_emoji(n["summary"]), "H3", wrap=True, select=True))
            for p in n.get("points") or []:
                c.add(label("·  " + no_emoji(p), "Muted", wrap=True, select=True))
            sc.add(c)
        elif not n.get("done"):
            sc.add(label("AI가 아직 정리하지 않았어요. 조금 뒤에 다시 열어 보세요.", "Muted", wrap=True))
        if n.get("events"):
            sc.add(label("찾은 일정 (일정·과제 달력에 들어가 있어요)", "H3"))
            c = Card()
            for e in n["events"]:
                lt = time.localtime(e["due_ts"])
                d = f"{lt.tm_mon}/{lt.tm_mday} ({'월화수목금토일'[lt.tm_wday]})" + ("" if (lt.tm_hour, lt.tm_min) == (23, 59) else f" {lt.tm_hour:02d}:{lt.tm_min:02d}")
                c.add(row(label(d, "TagAccent"), label(no_emoji(e.get("title", "")), wrap=True), "stretch", spacing=10))
            sc.add(c)
        body = (n.get("body") or "").strip()
        title_only = len(body) <= len(n.get("title") or "") + 60
        sc.add(label("원문", "H3"))
        c = Card(flat=True)
        if title_only:
            why = ("LMS가 이 글을 막아 두었어요 (지난 학기 과목이거나 아직 열리지 않은 과목). LMS에서 직접 열어도 '접근 불가'로 나와서, 제목과 작성 정보만 가져올 수 있어요."
                   if n.get("locked") else
                   "전체게시물 목록에서 제목만 가져왔어요. 크롬 확장에서 '지금 가져오기'를 한 번 더 누르면 열 수 있는 글은 본문까지 가져와요.")
            c.add(label(no_emoji(body), wrap=True, select=True))
            c.add(label(why, "Faint", wrap=True))
        else:
            c.add(label(no_emoji(body), wrap=True, select=True))
        sc.add(c)
        sc.end()
        bar = QHBoxLayout()
        bar.setContentsMargins(26, 8, 26, 16)
        bar.addStretch(1)
        if n.get("url"):
            o = IconButton("LMS에서 열기", "link")
            o.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(n["url"])))
            bar.addWidget(o)
        cp = IconButton("원문 복사", "copy")
        cp.clicked.connect(lambda: (QApplication.clipboard().setText(f"{n.get('title', '')}\n\n{body}"), cp.setText("복사됨")))
        bar.addWidget(cp)
        close = IconButton("닫기", None, "Primary")
        close.clicked.connect(self.accept)
        bar.addWidget(close)
        outer.addLayout(bar)


class SchedulePage(Scroll):
    nav_key = "schedule"
    TYPE = {"assignment": "과제", "quiz": "퀴즈", "discussion_topic": "토론", "calendar_event": "일정", "wiki_page": "페이지",
            "notice": "공지에서 찾은 일정"}

    def __init__(self, win):
        super().__init__(max_width=860)
        self.win = win
        self.setObjectName("Page")
        self.draw()

    def draw(self):
        clear(self.body)
        s = be.schedule()
        self.add(label("LMS에서 가져옴", "Eyebrow"))
        self.add(label("일정·과제", "H1"))
        if s.get("synced_at"):
            self.add(label(f"마지막 동기화 {time.strftime('%m월 %d일 %H:%M', time.localtime(s['synced_at']))} · {s.get('school', '')} · 과목 {len(s.get('courses', []))}개", "Muted"))
        else:
            c = Card(flat=True)
            c.add(label("아직 가져온 과제가 없어요. 크롬 확장을 설치하고 고려대 LMS를 열면 자동으로 들어와요.", "Muted", wrap=True))
            b = IconButton("크롬 확장 연결", "link")
            b.clicked.connect(lambda: self.win.open_nav("extension"))
            c.add(row(b, "stretch"))
            self.add(c)
        # 달력: 칸마다 그날 마감·일정, 날짜를 누르면 아래에 그날 목록
        from .calendar_view import ScheduleCalendar

        cal_card = Card()
        cal = ScheduleCalendar(s.get("items", []) + s.get("old_items", []))
        cal_card.add(cal)
        self.add(cal_card)
        day_box = Card(flat=True)
        self.add(day_box)

        def show_day(d):
            from .widgets import clear as _clear

            _clear(day_box.lay)
            its = [it for it in s.get("items", []) + s.get("old_items", []) if it.get("due_ts") and time.localtime(it["due_ts"])[:3] == (d.year, d.month, d.day)]
            day_box.add(label(f"{d.month}월 {d.day}일 ({'월화수목금토일'[d.weekday()]}) · {len(its)}개", "H3"))
            if not its:
                day_box.add(label("이날은 마감·일정이 없어요.", "Muted"))
            for it in sorted(its, key=lambda x: x["due_ts"]):
                day_box.add(self._item_row(it))
        cal.picked.connect(show_day)
        show_day(__import__("datetime").date.today())
        now = time.time()
        lt = time.localtime()
        week_start = now - (lt.tm_wday * 86400 + lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec)
        groups = {"이번 주": [], "다음 주": [], "나중": [], "마감 없음": [], "지난 마감": []}
        for it in s.get("items", []):
            t = it.get("due_ts")
            g = "마감 없음" if not t else "지난 마감" if t < now else "이번 주" if t < week_start + 7 * 86400 else "다음 주" if t < week_start + 14 * 86400 else "나중"
            groups[g].append(it)
        for g, items in groups.items():
            if not items:
                continue
            items.sort(key=lambda x: x.get("due_ts") or 9e12)
            self.add(row(label(g, "H2"), label(str(len(items)), "Faint"), "stretch"))
            card = Card()
            for k, it in enumerate(items):
                if k:
                    card.add(hline())
                card.add(self._item_row(it))
            self.add(card)
        # LMS 받은 메시지·공지 한 줄 요약 (누르면 자세히)
        all_ns = [n for n in be.notices() if n.get("summary") or n.get("title")]
        ns = all_ns if getattr(self, "_ns_all", False) else all_ns[:30]
        pend, busy = be.notices_state()
        if not ns:  # 아직 없을 때도 어디서 오는지 알 수 있게
            self.add(row(label("공지·메시지 요약", "H2"), "stretch"))
            c = Card(flat=True)
            c.add(label("크롬 확장이 LMS 메시지함·전체게시물을 가져오면 AI가 한 줄로 요약하고, 글 속 날짜(시험·과제·휴강…)는 위 일정에 넣어요. "
                        "크롬 사이드 패널 → 일정 → '지금 가져오기'를 누르면 가져와요. 가져올 기간과 자동 가져오기는 사이드 패널 → 설정에서 정해요.", "Muted", wrap=True))
            self.add(c)
        if ns:
            sub = f"AI가 {pend}개 정리하는 중 · 끝나면 자동으로 바뀌어요" if pend and busy else "누르면 자세히 · 날짜는 위 일정에 들어가요"
            nmsg = sum(1 for n in all_ns if n.get("kind") == "message")
            self.add(row(label("공지·메시지 요약", "H2"), label(f"{len(all_ns)}개 (공지 {len(all_ns) - nmsg} · 메시지 {nmsg})", "Faint"),
                         label(sub, "Faint"), "stretch", spacing=10))
            card = Card()
            for k, n in enumerate(ns):
                if k:
                    card.add(hline())
                card.add(_NoticeRow(n, lambda _=None, n=n: NoticeDialog(self, n).exec()))
            self.add(card)
            if len(all_ns) > len(ns):
                more = IconButton(f"모두 보기 ({len(all_ns)}개)", "expand")
                more.clicked.connect(lambda: (setattr(self, "_ns_all", True), self.draw()))
                self.add(row(more, "stretch"))
        if pend and busy:  # 정리가 끝나면 다시 그려요
            QTimer.singleShot(4000, self._recheck)
        self.end()

    def _recheck(self):
        if not self.isVisible():
            return
        pend, busy = be.notices_state()
        if busy:
            QTimer.singleShot(4000, self._recheck)
        else:
            self.draw()

        self.end()

    def _item_row(self, it):
        """일정 한 줄: 제목·종류·과목·마감 + 남은 날짜 + LMS 열기 + 완료."""
        left = QVBoxLayout()
        left.setSpacing(1)
        left.addWidget(label(it["title"], "H3", wrap=True))
        lt = time.localtime(it["due_ts"]) if it.get("due_ts") else None
        due = f"{lt.tm_mon}/{lt.tm_mday} ({'월화수목금토일'[lt.tm_wday]}) {lt.tm_hour:02d}:{lt.tm_min:02d}" if lt else ""
        left.addWidget(label(f"{self.TYPE.get(it.get('type'), '항목')} · {_short_course(it.get('course', ''))}{' · ' + due if due else ''}", "Faint"))
        if it.get("note"):
            left.addWidget(label(it["note"], "Muted", wrap=True))
        right = [self._badge(it)]
        if it.get("url"):
            o = IconButton("LMS", "link", "Ghost")
            o.clicked.connect(lambda _=False, u=it["url"]: QDesktopServices.openUrl(QUrl(u)))
            right.append(o)
        d = QPushButton("완료 취소" if it.get("done") else "완료")
        d.clicked.connect(lambda _=False, i=it: (be.schedule_done(i["id"], not i.get("done")), self.draw()))
        right.append(d)
        h = QHBoxLayout()
        h.addLayout(left, 1)
        for w in right:
            h.addWidget(w)
        return h

    @staticmethod
    def _badge(it):
        if it.get("submitted"):
            return label("제출함", "TagOk")
        if not it.get("due_ts"):
            return label("")
        ms = it["due_ts"] - time.time()
        if ms < 0:
            return label("마감", "Tag")
        if time.localtime(it["due_ts"]).tm_yday == time.localtime().tm_yday:
            return label("오늘 " + time.strftime("%H:%M", time.localtime(it["due_ts"])), "TagWarn")
        return label(f"D-{int(ms // 86400) + 1}", "TagWarn" if ms < 3 * 86400 else "Tag")


# ---------- 검색 ----------
class SearchPage(Scroll):
    def __init__(self, win, q):
        super().__init__(max_width=860)
        self.setObjectName("Page")
        self.add(label("강의 내용 검색", "Eyebrow"))
        self.add(label(f"“{q}”", "H1"))
        res = be.search(q)
        if not res:
            self.add(label("강의 내용에서 찾지 못했어요.", "Muted"))
        groups = {}
        for r in res:
            groups.setdefault(r["lecture_id"], []).append(r)
        if res:
            self.add(label(f"강의 {len(groups)}개에서 {len(res)}곳 · 시간을 누르면 그 장면으로 가요", "Muted"))
        for lid, rs in groups.items():
            self.add(row(label(rs[0]["lecture"], "H2"), label(f"{rs[0].get('course') or ''} · {len(rs)}곳", "Faint"), "stretch"))
            c = Card()
            for k, r in enumerate(rs):
                if k:
                    c.add(hline())
                b = QPushButton(be.fmt(r["time"]))
                b.setObjectName("Ghost")
                b.setStyleSheet(f"color:{T['accent']};")
                b.clicked.connect(lambda _=False, rr=r: win.open_lecture(rr["lecture_id"], tab="transcript", seek=rr["time"]))
                txt = html.escape(r["text"]).replace(html.escape(q), f"<span style='background:{T['hl']};'>{html.escape(q)}</span>")
                t = label(txt, wrap=True)
                t.setTextFormat(Qt.RichText)
                h = QHBoxLayout()
                h.addWidget(b, 0, Qt.AlignTop)
                h.addWidget(t, 1)
                c.add(h)
            self.add(c)
        self.end()


# ---------- 범위 ----------
class RangeAskPage(QWidget):
    def __init__(self, win, ids):
        super().__init__()
        from .lecture import AskPane

        self.setObjectName("Page")
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(40, 28, 40, 0)
        v.addWidget(label("여러 강의", "Eyebrow"))
        v.addWidget(label("범위 질문하기", "H1"))
        v.addWidget(label("범위: " + ", ".join(m["title"] for m in win.lectures if m["id"] in ids), "Muted", wrap=True))
        v.addWidget(AskPane(self, ids, []), 1)


class RangeOverviewPage(Scroll):
    def __init__(self, win, ids):
        super().__init__(max_width=900)
        self.setObjectName("Page")
        self.win = win
        self.add(label("여러 강의", "Eyebrow"))
        self.add(label("범위 정리", "H1"))
        self.add(label("범위: " + ", ".join(m["title"] for m in win.lectures if m["id"] in ids), "Muted", wrap=True))
        self.sp = Spinner("범위 전체를 정리하는 중 (몇 분 걸려요)")
        self.add(self.sp)
        self.rest = QVBoxLayout()
        self.add(self.rest)
        self.end()
        be.run(be.course_overview, ids, on_done=self.done, on_error=lambda m: self.sp.set_text("실패: " + m))

    def done(self, r):
        from .lecture import LectureView
        from .mindmap import MindMap

        self.sp.hide()
        self.rest.addWidget(label("핵심 개념", "H2"))
        c = Card()
        for k, x in enumerate(r.get("concepts", [])):
            if k:
                c.add(hline())
            c.add(row(label(x.get("term", ""), "H3"), label(x.get("lecture", ""), "Faint"), "stretch"))
            c.add(label(no_emoji(x.get("definition", "")), wrap=True))
        self.rest.addWidget(c)
        self.rest.addWidget(label("범위 퀴즈", "H2"))
        fake = LectureView.__new__(LectureView)  # 퀴즈 카드 그리기만 빌려 써요
        fake.lid, fake._results, fake.player = None, {}, type("P", (), {"seek": lambda *_: None})()
        fake.ask_about = lambda *_: None
        fake.win = self.win
        for i, q in enumerate(r.get("quiz", [])):
            self.rest.addWidget(LectureView._question(fake, i, q, lambda: None))
        self.rest.addWidget(label("범위 마인드맵", "H2"))
        mm = MindMap(r.get("mindmap", ""))
        mm.setMinimumHeight(480)
        self.rest.addWidget(mm)


# ---------- 시험지 (A4 PDF) ----------
class ExamDialog(QDialog):
    def __init__(self, win, ids):
        super().__init__(win)
        self.win, self.ids = win, ids
        self.setWindowTitle("A4 시험지 만들기")
        self.resize(820, 860)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 18)
        v.addWidget(label("A4 시험지", "H2"))
        v.addWidget(label("범위: " + ", ".join(m["title"] for m in win.lectures if m["id"] in ids), "Muted", wrap=True))
        self.title = QLineEdit("모의고사")
        self.n = QSpinBox()
        self.n.setRange(5, 40)
        self.n.setValue(20)
        self.past = ""
        pb = IconButton("기출문제 올리기 (선택)", "file")
        pb.clicked.connect(self.pick_past)
        self.past_lbl = label("", "Faint")
        v.addLayout(row(label("제목"), self.title, label("문제 수"), self.n))
        v.addLayout(row(pb, self.past_lbl, "stretch"))
        self.go = IconButton("출제하기", "sparkle", "Primary")
        self.go.clicked.connect(self.make)
        v.addLayout(row(self.go, "stretch"))
        self.status = label("", "Muted")
        v.addWidget(self.status)
        self.opts = QHBoxLayout()
        v.addLayout(self.opts)
        self.view_box = QVBoxLayout()
        v.addLayout(self.view_box, 1)
        self.exam = None

    def pick_past(self):
        p, _ = QFileDialog.getOpenFileName(self, "기출문제", "", "문서 (*.pdf *.docx *.pptx *.txt)")
        if p:
            self.past = be.extract_text(p)
            self.past_lbl.setText(Path(p).name + " — 스타일과 난이도를 따라해요")

    def make(self):
        self.go.setEnabled(False)
        self.status.setText("문제를 만드는 중이에요 (강의 수에 따라 몇 분)…")
        be.run(be.make_exam, self.ids, self.n.value(), self.title.text().strip() or "모의고사", self.past,
               on_done=self.done, on_error=lambda m: (self.status.setText("실패: " + m), self.go.setEnabled(True)))

    def done(self, exam):
        self.exam = exam
        self.go.setEnabled(True)
        self.status.setText(f"{len(exam['questions'])}문항 완성 — 보기 방식을 골라 PDF로 저장하세요")
        clear(self.opts)
        self.mode = QComboBox()
        for k, n in (("q", "문제지"), ("qa", "문제 + 정답·해설"), ("a", "정답표")):
            self.mode.addItem(n, k)
        self.mode.currentIndexChanged.connect(self.preview)
        sv = IconButton("PDF로 저장", "download", "Primary")
        sv.clicked.connect(self.save)
        op = IconButton("PDF 앱으로 열기·인쇄", "print")
        op.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._pdf()))))
        for w in (self.mode, sv, op):
            self.opts.addWidget(w)
        self.opts.addStretch(1)
        self.preview()

    def _html(self, mode):
        e = self.exam
        N = "①②③④⑤⑥"
        ans = lambda q: (N[q["answer"]] + " " + q["choices"][q["answer"]] if q["type"] == "mc" else q["choices"][q["answer"]] if q["type"] == "ox" else q["answer"])  # noqa: E731
        h = [f"<h1 style='text-align:center;font-size:20pt;margin:0'>{html.escape(e['title'])}{' — 정답표' if mode == 'a' else ''}</h1>",
             f"<p style='text-align:center;color:#555;font-size:9pt'>범위: {html.escape(' · '.join(e['lectures']))}</p>",
             "<table width='100%' style='font-size:10pt'><tr><td>총 %d문항</td><td align='right'>학번 ________________  이름 ____________</td></tr></table><hr>" % len(e["questions"])]
        if mode == "a":
            h.append("<table width='100%' border='1' cellspacing='0' cellpadding='4' style='font-size:10pt;border-collapse:collapse'><tr><th>번호</th><th>정답</th><th>해설</th></tr>")
            for i, q in enumerate(e["questions"], 1):
                h.append(f"<tr><td align='center'>{i}</td><td>{html.escape(str(ans(q)))}</td><td>{html.escape(q.get('explanation', ''))}</td></tr>")
            h.append("</table>")
        else:
            for i, q in enumerate(e["questions"], 1):
                h.append(f"<p style='margin-top:12pt;font-size:11pt'><b>{i}.</b> {'(O/X) ' if q['type'] == 'ox' else ''}{html.escape(q['question'])}</p>")
                if q["type"] == "mc":
                    h.append("".join(f"<p style='margin:2pt 0 0 16pt;font-size:10.5pt'>{N[j]} {html.escape(c)}</p>" for j, c in enumerate(q["choices"])))
                elif q["type"] == "ox":
                    h.append("<p style='margin-left:16pt'>( O · X )</p>")
                else:
                    h.append("<p style='margin-left:16pt;color:#999'>답: ______________________________</p>")
                if mode == "qa":
                    h.append(f"<p style='margin-left:16pt;font-size:9.5pt;color:#4D50C8'><b>정답</b> {html.escape(str(ans(q)))} — {html.escape(q.get('explanation', ''))}</p>")
        return "<html><body style='font-family:Pretendard, Malgun Gothic'>" + "".join(h) + "</body></html>"

    def _pdf(self):
        from app import config

        out = Path(config.DATA_DIR) / "exams" / f"{self.exam['id']}-{self.mode.currentData()}.pdf"
        out.parent.mkdir(exist_ok=True)
        w = QPdfWriter(str(out))
        w.setPageSize(QPageSize(QPageSize.A4))
        w.setPageMargins(QMarginsF(16, 16, 16, 16), QPageLayout.Millimeter)
        w.setResolution(300)
        doc = QTextDocument()
        doc.setHtml(self._html(self.mode.currentData()))
        doc.setPageSize(QSizeF(w.width(), w.height()))
        doc.print_(w)
        return out

    def preview(self):
        from .lecture import pdf_view

        clear(self.view_box)
        self.view_box.addWidget(pdf_view(self._pdf(), 520))

    def save(self):
        src = self._pdf()
        out, _ = QFileDialog.getSaveFileName(self, "시험지 저장", f"{self.exam['title']}-{self.mode.currentText()}.pdf", "PDF (*.pdf)")
        if out:
            Path(out).write_bytes(src.read_bytes())


# ---------- 설정 ----------
class SettingsPage(Scroll):
    nav_key = "settings"
    PRESETS = [("builtin", "내장 엔진 (추천)", ""), ("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1"),
               ("ollama", "Ollama", "http://127.0.0.1:11434/v1"), ("custom", "직접 입력 (OpenAI 호환)", "")]

    def __init__(self, win):
        super().__init__(max_width=820)
        self.setObjectName("Page")
        self.win = win
        s = be.settings()
        rt = be.runtime_status()
        self.add(label("설정", "H1"))

        self.add(label("화면", "H2"))
        c = Card()
        tm = QComboBox()
        tm.addItem("다크", "dark")
        tm.addItem("라이트", "light")
        tm.setCurrentIndex(0 if theme.mode() == "dark" else 1)
        tm.currentIndexChanged.connect(lambda: theme.apply(QApplication.instance(), tm.currentData()))
        c.add(row(label("테마"), "stretch", tm))
        self.add(c)

        from .handstyle_panel import HandStylePanel

        self.add(label("손글씨 필기", "H2"))
        c = Card()
        c.add(HandStylePanel())
        c.add(label("이미 만든 필기는 강의의 '필기·자료' 탭에서 '지금 필기에 적용'을 누르면 새 스타일로 다시 그려져요 (AI 없이 몇 초).", "Faint", wrap=True))
        self.add(c)

        self.add(label("내장 AI 엔진", "H2"))
        c = Card()
        st = (("실행 중" if rt.get("llm_running") else "꺼짐") + f" · {(rt.get('model') or {}).get('name', '')} · llama.cpp {(rt.get('engine') or {}).get('version', '')}"
              if rt.get("ready") else "아직 준비하지 않았어요")
        c.add(row(label("상태"), "stretch", label(st, "Ok" if rt.get("llm_running") else "Muted")))
        su = IconButton("처음 설정 열기", "download")
        su.clicked.connect(win.open_setup)
        rs = IconButton("엔진 다시 시작", "refresh")
        self.rs_msg = label("", "Muted")
        rs.clicked.connect(lambda: (self.rs_msg.setText("다시 시작하는 중…"), be.run(be.restart_llm, on_done=lambda ok: self.rs_msg.setText("실행 중" if ok else "시작하지 못했어요"))))
        c.add(row(su, rs, self.rs_msg, "stretch"))
        self.add(c)

        self.add(label("LLM 연결", "H2"))
        c = Card()
        self.preset = QComboBox()
        for k, n, _ in self.PRESETS:
            self.preset.addItem(n, k)
        cur = "builtin" if s["llm_provider"] == "builtin" else next((k for k, _, u in self.PRESETS if u and s["llm_url"].replace("localhost", "127.0.0.1").startswith(u)), "custom")
        self.preset.setCurrentIndex(self.preset.findData(cur))
        self.url = QLineEdit(s["llm_url"])
        self.key = QLineEdit(s["llm_api_key"])
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("로컬 서버는 비워두세요")
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.addItem(s["llm_model"])
        load = IconButton("목록", "refresh")
        load.clicked.connect(self.load_models)
        self.think = QCheckBox("생각 모드 끄기 (Gemma 4·Qwen3를 빠르게, 권장)")
        self.think.setChecked(bool(s["llm_thinking_off"]))
        c.add(row(label("프로그램"), "stretch", self.preset))
        c.add(row(label("서버 주소"), self.url))
        c.add(row(label("API 키"), self.key))
        c.add(row(label("모델"), self.model, load))
        c.add(self.think)
        self.msg = label("", "Muted", wrap=True)
        sv = IconButton("저장", "check", "Primary")
        sv.clicked.connect(self.save)
        ts = IconButton("연결 테스트", "sparkle")
        ts.clicked.connect(self.test)
        c.add(row(sv, ts, "stretch"))
        c.add(self.msg)
        self.preset.currentIndexChanged.connect(self.on_preset)
        self.on_preset()
        self.add(c)

        self.add(label("받아쓰기 (Whisper)", "H2"))
        c = Card()
        self.wm = QComboBox()
        for k, n in (("large-v3-turbo", "large-v3-turbo · 가장 정확 (GPU 권장)"), ("medium", "medium · 정확"), ("small", "small · 빠름 (CPU)"), ("base", "base · 아주 빠름")):
            self.wm.addItem(n, k)
        self.wm.setCurrentIndex(max(0, self.wm.findData(s["whisper_model"])))
        self.wd = QComboBox()
        for k, n in (("auto", "자동"), ("cuda", "GPU"), ("cpu", "CPU")):
            self.wd.addItem(n, k)
        self.wd.setCurrentIndex(max(0, self.wd.findData(s["whisper_device"])))
        c.add(row(label("모델"), "stretch", self.wm))
        c.add(row(label("장치"), "stretch", self.wd))
        ws = IconButton("저장", "check")
        ws.clicked.connect(lambda: (be.save_settings(whisper_model=self.wm.currentData(), whisper_device=self.wd.currentData()), ws.setText("저장했어요")))
        c.add(row(ws, "stretch"))
        self.add(c)
        self.add(label(f"데이터 폴더: {rt.get('base', '')}", "Faint", select=True))
        self.end()

    def on_preset(self):
        k = self.preset.currentData()
        url = next(u for kk, _, u in self.PRESETS if kk == k)
        if url:
            self.url.setText(url)
        for w in (self.url, self.key, self.model):
            w.setEnabled(k != "builtin")

    def load_models(self):
        self.msg.setText("불러오는 중…")

        def done(ms):
            cur = self.model.currentText()
            self.model.clear()
            self.model.addItems(ms or [cur])
            i = self.model.findText(cur)
            self.model.setCurrentIndex(max(0, i))
            self.msg.setText(f"모델 {len(ms)}개를 찾았어요" if ms else "서버는 켜져 있지만 로드된 모델이 없어요")
        be.run(be.llm_models, self.url.text().strip(), self.key.text(), on_done=done, on_error=lambda m: self.msg.setText("연결할 수 없어요: " + m))

    def save(self):
        be.save_settings(llm_provider="builtin" if self.preset.currentData() == "builtin" else "external", llm_url=self.url.text().strip(),
                         llm_api_key=self.key.text(), llm_model=self.model.currentText(), llm_thinking_off=self.think.isChecked())
        self.msg.setText("저장했어요")

    def test(self):
        self.msg.setText("테스트 중…")
        be.run(be.llm_test, on_done=lambda r: self.msg.setText(f"{r['seconds']}초 · “{r['reply'][:80]}”" if r["ok"] else r["error"]),
               on_error=lambda m: self.msg.setText(m))


# ---------- 처음 설정 ----------
class SetupPage(Scroll):
    JOB = {"engine": "AI 엔진", "model": "정리용 AI 모델", "cuda": "GPU 가속 라이브러리", "whisper": "받아쓰기 모델"}

    def __init__(self, win):
        super().__init__(max_width=760)
        self.setObjectName("Page")
        self.win = win
        self.add(label("처음 한 번만 · 약 5~15분", "Eyebrow"))
        self.add(label("처음 설정", "H1"))
        self.add(label("강의를 정리하는 AI와 받아쓰기 모델을 이 컴퓨터에 준비해요. 한 번만 하면 인터넷 없이도 써요.", "Muted", wrap=True))
        self.sp = Spinner("컴퓨터 확인 중")
        self.add(self.sp)
        self.rest = QVBoxLayout()
        self.add(self.rest)
        self.end()
        be.run(be.hardware, on_done=self.build)

    def build(self, hw):
        self.sp.hide()
        h, rec = hw["hardware"], hw["recommend"]
        self.rec = rec
        r = self.rest
        r.addWidget(label("1 · 이 컴퓨터", "H2"))
        c = Card()
        c.add(row(label("그래픽카드"), "stretch", label(f"{h.get('gpu') or '찾지 못함'}" + (f" · VRAM {h['vram_gb']}GB" if h.get("vram_gb") else ""), "Muted")))
        c.add(row(label("메모리"), "stretch", label(f"{h.get('ram_gb')}GB", "Muted")))
        c.add(row(label("AI 엔진"), "stretch", label("llama.cpp " + ("Vulkan (GPU 가속 · NVIDIA·AMD·인텔)" if rec["engine"] == "vulkan" else "CPU"), "Muted")))
        c.add(row(label("받아쓰기"), "stretch", label("GPU (NVIDIA CUDA)" if h.get("nvidia") else f"CPU ({h.get('cpu_threads')}스레드)", "Muted")))
        t = rec.get("tier") or {}
        tag = {"쾌적": "TagOk", "권장": "TagAccent", "최소": "TagWarn", "부족": "TagWarn"}.get(t.get("name"), "Tag")
        c.add(hline())
        c.add(row(label(t.get("name", ""), tag), label(t.get("desc", ""), wrap=True), stretch_last=False))
        for w in rec.get("warnings", []):
            c.add(label("· " + w, "Faint", wrap=True))
        r.addWidget(c)
        r.addWidget(label("2 · 정리용 AI 모델", "H2"))
        c = Card()
        self.grp = QButtonGroup(self)
        ex = [m for m in hw["existing"] if any(k in m["name"].lower() for k in ("gemma", "qwen", "llama", "exaone", "mistral"))]
        first = True
        for m in ex:
            rb = QRadioButton(f"이미 있는 모델 쓰기 — {m['name']} ({m['size_gb']}GB, 내려받기 없음)")
            rb.setProperty("v", "ex:" + m["path"])
            rb.setChecked(first)
            first = False
            self.grp.addButton(rb)
            c.add(rb)
        for k, spec in hw["choices"].items():
            rb = QRadioButton(f"{spec['name']}{'  · 추천' if k == rec['model'] else ''} — {spec['hint']} ({spec['size_gb']}GB)")
            rb.setProperty("v", k)
            if first and k == rec["model"]:
                rb.setChecked(True)
            self.grp.addButton(rb)
            c.add(rb)
        r.addWidget(c)
        r.addWidget(label("3 · 받아쓰기", "H2"))
        c = Card()
        self.wm = QComboBox()
        for k, n in (("large-v3-turbo", "large-v3-turbo · 가장 정확 (1.6GB, NVIDIA 권장)"), ("medium", "medium · 정확 (1.5GB)"), ("small", "small · 빠름 (0.5GB, CPU용)")):
            self.wm.addItem(n, k)
        self.wm.setCurrentIndex(self.wm.findData(rec["whisper_model"]))
        c.add(row(label("Whisper 모델"), "stretch", self.wm))
        self.cuda = QCheckBox("NVIDIA GPU 가속 (받아쓰기 5~10배 빠르게, 약 1GB)")
        self.cuda.setChecked(h.get("nvidia", False))
        self.cuda.setVisible(h.get("nvidia", False))
        c.add(self.cuda)
        r.addWidget(c)
        self.go = IconButton("설치 시작", "download", "Primary")
        self.go.clicked.connect(self.start)
        self.msg = label("", "Muted")
        r.addLayout(row(self.go, self.msg, "stretch"))
        self.prog = QVBoxLayout()
        r.addLayout(self.prog)
        self.ext = QVBoxLayout()
        r.addLayout(self.ext)

    def start(self):
        v = self.grp.checkedButton().property("v")
        r = be.run_setup(engine=True, engine_kind=self.rec["engine"], model=True, model_choice="e4b" if v.startswith("ex:") else v,
                         existing_model=v[3:] if v.startswith("ex:") else None, cuda=self.cuda.isChecked(), whisper=True,
                         whisper_model=self.wm.currentData())
        if isinstance(r, dict) and r.get("started") is False:
            self.msg.setText(r.get("reason", "이미 준비하는 중이에요"))
        self.go.setEnabled(False)
        self.go.setText("다시 시도")
        # 진행 막대는 구성요소마다 한 번만 만들어요 (다시 눌러도 줄이 늘어나지 않게). 이미 받은 건 '완료'로 건너뛰어요
        self.bars = getattr(self, "bars", {})
        if not getattr(self, "t", None):
            self.t = QTimer(self)
            self.t.timeout.connect(self.poll)
        self.t.start(800)

    def poll(self):
        rt = be.runtime_status()
        jobs = rt.get("jobs", {})
        for k, j in jobs.items():
            if k not in self.bars:
                lab, bar = label("", "Muted"), QProgressBar()
                bar.setTextVisible(False)
                self.prog.addWidget(label(self.JOB.get(k, k), "H3"))
                self.prog.addWidget(bar)
                self.prog.addWidget(lab)
                self.bars[k] = (lab, bar)
            lab, bar = self.bars[k]
            pct = int(100 * j["done"] / j["total"]) if j["total"] else (100 if j["status"] == "완료" else 0)
            bar.setValue(pct)
            size = f" · {j['done'] / 1e9:.2f} / {j['total'] / 1e9:.2f}GB" if j["total"] > 1 else ""
            lab.setText(j["status"] + size + (f" — {j['error']}" if j.get("error") else ""))
        busy = any(j["status"] not in ("완료", "실패") for j in jobs.values())
        failed = any(j["status"] == "실패" for j in jobs.values())
        if busy or (rt.get("ready") and not rt.get("llm_running") and not failed):
            self.msg.setText("준비하는 중…" if busy else "AI 엔진을 켜는 중…")
            return
        self.t.stop()
        self.go.setEnabled(True)
        self.msg.setText("일부가 실패했어요. 인터넷을 확인하고 다시 눌러 주세요." if failed else "준비 끝!")
        if not failed and not getattr(self, "_ext_done", False):
            self._ext_done = True
            self.ext.addWidget(label("4 · 크롬 확장 (선택)", "H2"))
            b = IconButton("크롬 확장 연결 방법 보기", "link", "Primary")
            b.clicked.connect(lambda: self.win.open_nav("extension"))
            d = IconButton("시작하기", "check")
            d.clicked.connect(self.win.go_home)
            self.ext.addLayout(row(b, d, "stretch"))


# ---------- 크롬 확장 연결 ----------
class ExtensionPage(Scroll):
    nav_key = "extension"

    def __init__(self, win):
        super().__init__(max_width=820)
        self.setObjectName("Page")
        self.win = win
        self.draw()

    def draw(self):
        clear(self.body)
        st = be.ext_status()
        self.add(label("프로그램 ↔ 크롬", "Eyebrow"))
        self.add(label("크롬 확장 연결", "H1"))
        self.add(label("크롬 확장을 깔면 고려대 LMS·유튜브에서 강의를 바로 이 프로그램으로 보내고, 과제 마감을 크롬 사이드 패널에서 볼 수 있어요.", "Muted", wrap=True))
        c = Card()
        if st["connected"]:
            ago = int((time.time() - st["last"]) // 60)
            c.add(row(label("연결됨", "Ok"), label(f"확장 {st.get('version') or ''} · {'방금' if ago == 0 else f'{ago}분 전'} 확인", "Muted"), "stretch"))
        else:
            c.add(row(label("아직 연결된 확장이 없어요", "Muted"), "stretch"))
            c.add(label("확장을 설치하고 크롬을 켜 두면 몇 초 안에 '연결됨'으로 바뀌어요.", "Faint", wrap=True))
        c.add(row(label("확장 폴더"), label(st.get("dir") or "찾지 못함", "Muted", select=True), "stretch"))
        msg = label("", "Muted", wrap=True)
        op = IconButton("① 크롬 열고 주소 복사", "link", "Primary")

        def step1():
            r = be.open_chrome_extensions_step()
            msg.setText("크롬을 열고 'chrome://extensions'를 복사했어요 → 크롬 주소창에서 Ctrl+L, Ctrl+V, Enter"
                        if r.get("chrome") else "'chrome://extensions'를 복사했어요 (크롬을 찾지 못했어요 — 크롬을 직접 열어 주소창에 붙여넣으세요)")
        op.clicked.connect(step1)
        cp = IconButton("② 확장 폴더 경로 복사", "copy")

        def step2():
            r = be.copy_extension_path()
            msg.setText("폴더 경로를 복사했어요 → '압축해제된 확장 프로그램 로드' 창의 주소칸에 Ctrl+V, Enter, '폴더 선택'"
                        if r.get("ok") else r.get("error", ""))
        cp.clicked.connect(step2)
        fd = IconButton("폴더 열기", "folder")
        fd.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(st.get("dir") or "")))
        rf = IconButton("새로고침", "refresh")
        rf.clicked.connect(self.draw)
        c.add(row(op, cp, fd, rf, "stretch"))
        if st["connected"]:
            ud = IconButton("확장 업데이트 적용", "refresh")
            ud.setToolTip("새 버전을 설치한 뒤 눌러요. 크롬의 확장이 30초 안에 스스로 다시 불러와져요.")
            ud.clicked.connect(lambda: (be.ext_reload(), msg.setText("30초 안에 크롬의 확장이 새 버전으로 다시 불러와져요. 열려 있는 LMS·유튜브 탭은 새로고침하세요.")))
            c.add(row(ud, label("새 버전 설치 후 chrome://extensions에서 새로고침하는 대신", "Faint"), "stretch"))
        c.add(msg)
        self.add(c)
        self.add(label("설치하기 (처음 한 번, 1분)", "H2"))
        c = Card()
        for i, t in enumerate(["'① 크롬 열고 주소 복사'를 눌러요 → 크롬 주소창에 Ctrl+L, Ctrl+V, Enter 하면 확장 페이지가 열려요. "
                               "(크롬 보안 정책상 프로그램이 이 페이지를 직접 열 수 없어요)",
                               "크롬 오른쪽 위 '개발자 모드'를 켜요.",
                               "'② 확장 폴더 경로 복사'를 누르고, 크롬 왼쪽 위 '압축해제된 확장 프로그램 로드' → 폴더 선택 창 주소칸에 Ctrl+V → Enter → '폴더 선택'.",
                               "크롬 툴바 퍼즐 아이콘에서 '로컬 강의노트'를 고정하면, 아이콘을 눌러 사이드 패널을 열 수 있어요.",
                               "이미 열어 둔 LMS 탭이 있으면 한 번 새로고침해요."], 1):
            c.add(row(label(str(i), "TagAccent"), label(t, wrap=True), stretch_last=False))
        c.add(label("크롬은 보안 정책상 웹스토어 밖 확장을 프로그램이 대신 설치할 수 없어서 2·3번은 직접 눌러야 해요. "
                    "예전에 다른 폴더에서 로드한 확장이 있으면 먼저 삭제하세요.", "Faint", wrap=True))
        self.add(c)
        self.add(label("이렇게 같이 써요", "H2"))
        c = Card()
        for k, t in (("강의 보내기", "LMS 강의 페이지·유튜브 영상 오른쪽 아래 버튼 → 전사. 이 프로그램이 받아서 처리해요. 크롬 탭은 닫아도 돼요."),
                     ("결과 보기", "확장에서 '결과 보기'를 누르면 이 프로그램 창에서 그 강의가 열려요."),
                     ("일괄 받아쓰기", "사이드 패널 내 과목 → 과목 → 녹화 강의 체크 → 선택 강의 받아쓰기."),
                     ("과제·마감", "LMS를 열면 마감이 '일정·과제'로 들어오고, 3일·1일·3시간 전에 크롬 알림이 와요."),
                     ("단축키", "Alt+Shift+L — 지금 보는 강의 바로 전사"),
                     ("주의", "확장은 이 프로그램이 켜져 있어야 동작해요. 창을 닫아도 트레이에 남아 있어요. 완전히 끄려면 트레이 아이콘 → 종료.")):
            c.add(row(label(k, "H3"), label(t, "Muted", wrap=True), stretch_last=False))
        self.add(c)
        self.end()


class ExternalAskDialog(QDialog):
    """고른 강의 내용을 ChatGPT·Claude 등에 바로 옮겨서 묻기 (글은 클립보드에 복사돼요)."""

    def __init__(self, parent, ids):
        super().__init__(parent)
        from app import export

        self.ids, self.export = ids, export
        self.setWindowTitle("다른 AI에게 묻기")
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        v.addWidget(label(f"강의 {len(ids)}개의 내용을 정리해서 ChatGPT·Claude 같은 AI로 옮겨요.", "Muted", wrap=True))
        self.site = QComboBox()
        for k, (name, *_ ) in export.SITES.items():
            self.site.addItem(name, k)
        self.level = QComboBox()
        for k, t in export.LEVELS.items():
            self.level.addItem(t, k)
        self.q = QLineEdit()
        self.q.setPlaceholderText("물어볼 것 (비우면: 시험 대비 핵심 정리)")
        for name, w in (("AI", self.site), ("넣을 내용", self.level), ("질문", self.q)):
            v.addLayout(row(label(name, "Muted"), w, spacing=10))
        self.size = label("", "Faint")
        v.addWidget(self.size)
        self.level.currentIndexChanged.connect(self._measure)
        self._measure()
        go = IconButton("복사하고 열기", "link", "Primary")
        go.clicked.connect(self.go)
        cp = IconButton("복사만", "copy")
        cp.clicked.connect(lambda: (QApplication.clipboard().setText(self._text()), self.size.setText("복사했어요 — 원하는 AI 대화창에 Ctrl+V")))
        v.addLayout(row("stretch", cp, go))

    def _text(self):
        return self.export.build(self.ids, self.level.currentData(), self.q.text())

    def _measure(self):
        n = len(self._text())
        self.size.setText(f"약 {n:,}자" + (" — 길어서 AI에 따라 나눠 붙여야 할 수 있어요" if n > 30000 else ""))

    def go(self):
        text = self._text()
        QApplication.clipboard().setText(text)
        url, filled = self.export.open_url(self.site.currentData(), text)
        QDesktopServices.openUrl(QUrl(url))
        name = self.site.currentText()
        QMessageBox.information(self, "열었어요", f"{name}에 질문을 미리 채웠어요. 보내기만 누르세요." if filled else
                                f"내용을 복사했어요. {name} 대화창을 누르고 Ctrl+V → 보내기.")
        self.accept()
