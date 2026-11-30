"""강의 화면: 제목·상태 · 플레이어 · 탭(요약/받아쓰기/개념/퀴즈/카드/마인드맵/질문/강의자료)."""
import json
import random
import re
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QKeySequence, QPainter, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QSlider,
                               QScrollArea, QSizePolicy, QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from . import backend as be
from . import theme
from .theme import T
from .widgets import Card, IconButton, Markdown, Scroll, Spinner, clear, hline, label, no_emoji, row, tool

NUM = "①②③④⑤⑥"
TYPE_LABEL = {"mc": "객관식", "ox": "O/X", "blank": "빈칸", "short": "단답형"}
TABS = [("summary", "요약"), ("transcript", "받아쓰기"), ("concepts", "개념"), ("quiz", "퀴즈"), ("cards", "플래시카드"),
        ("mindmap", "마인드맵"), ("ask", "질문하기"), ("materials", "필기·자료")]


def save_text(parent, name, text, flt="텍스트 (*.txt)"):
    path, _ = QFileDialog.getSaveFileName(parent, "저장", name, flt)
    if path:
        Path(path).write_text(text, encoding="utf-8")


def card_question(c):
    """카드 내용으로 AI에게 물을 질문 (버튼 신호가 넘기는 False가 섞이지 않게 카드 자체를 받아요)."""
    front, back = no_emoji(c.get("front", "")).strip(), no_emoji(c.get("back", "")).strip()
    if c.get("term"):
        return (f"'{front}' 개념을 쉽게 설명해줘. 강의에서는 이렇게 정리됐어: {back}\n"
                f"강의에서 어떤 맥락으로 나왔는지, 예시와 함께 알려줘.")
    return f"플래시카드 질문: {front}\n답: {back}\n왜 이게 답인지 강의 내용을 바탕으로 쉽게 설명해줘."


def clamp2(w, full=None):
    """QLabel을 두 줄까지만 보여주기 (위에 맞춰 자르고, 전체 글은 툴팁으로)."""
    w.setAlignment(Qt.AlignTop | Qt.AlignLeft)
    w.setMaximumHeight(w.fontMetrics().lineSpacing() * 2 + 4)
    if full:
        w.setToolTip(full)
    return w


def time_btn(sec, cb, text=None):
    b = QPushButton(text or be.fmt(sec))
    b.setObjectName("Ghost")
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet(f"color:{T['accent']}; padding:2px 4px; font-variant-numeric: tabular-nums;")
    b.clicked.connect(lambda: cb(sec))
    return b


class TranscriptDelegate(QStyledItemDelegate):
    """받아쓰기 한 줄: 왼쪽 시간 칸(포인트 색, 고정폭) + 오른쪽 줄바꿈된 대사 (+ 번역)."""

    TW, PADX, PADY, GAP = 64, 12, 9, 3

    def _fonts(self):
        f = QFont(theme.FAMILY)
        f.setPixelSize(14)
        t = QFont(theme.FAMILY)
        t.setPixelSize(12)
        t.setWeight(QFont.Medium)
        t.setFeature(QFont.Tag("tnum"), 1) if hasattr(QFont, "Tag") else None
        sub = QFont(theme.FAMILY)
        sub.setPixelSize(13)
        return f, t, sub

    def _text_w(self, view):
        return max(120, min(820, view.viewport().width() - self.TW - self.PADX * 2 - 6))  # 너무 긴 줄은 읽기 힘들어요

    def _heights(self, idx, w):
        f, _, sf = self._fonts()
        flags = Qt.TextWordWrap
        h = QFontMetrics(f).boundingRect(QRect(0, 0, w, 100000), flags, idx.data(Qt.DisplayRole) or "").height()
        sub = idx.data(Qt.UserRole + 2)
        sh = QFontMetrics(sf).boundingRect(QRect(0, 0, w, 100000), flags, sub).height() if sub else 0
        return h, sh

    def sizeHint(self, opt, idx):
        if idx.data(Qt.UserRole + 3) == "head":
            return QSize(opt.rect.width(), 44)
        h, sh = self._heights(idx, self._text_w(self.parent()))
        return QSize(opt.rect.width(), h + (sh + self.GAP if sh else 0) + self.PADY * 2)

    def _paint_head(self, p, opt, idx):
        """섹션 제목 줄: ▾/▸ 제목 (굵게) · 오른쪽에 시간과 줄 수."""
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect.adjusted(0, 6, -6, -2)
        if opt.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T["hover"]))
            p.drawRoundedRect(r, 6, 6)
        f = QFont(theme.FAMILY)
        f.setPixelSize(15)
        f.setWeight(QFont.DemiBold)
        small = QFont(theme.FAMILY)
        small.setPixelSize(12)
        folded = bool(idx.data(Qt.UserRole + 4))
        p.setFont(small)
        p.setPen(QColor(T["text3"]))
        right = f"{idx.data(Qt.UserRole + 1)}   {idx.data(Qt.UserRole + 2) or ''}"
        rw = QFontMetrics(small).horizontalAdvance(right) + 12
        p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter, right)
        p.setPen(QColor(T["text2"]))
        p.drawText(QRect(r.left() + self.PADX, r.top(), 16, r.height()), Qt.AlignVCenter, "▸" if folded else "▾")
        p.setFont(f)
        p.setPen(QColor(T["text"]))
        title = QFontMetrics(f).elidedText(idx.data(Qt.DisplayRole) or "", Qt.ElideRight, r.width() - self.PADX - 26 - rw)
        p.drawText(QRect(r.left() + self.PADX + 22, r.top(), r.width(), r.height()), Qt.AlignVCenter, title)
        p.setPen(QColor(T["line"]))
        p.drawLine(r.left() + self.PADX, r.bottom(), r.right() - 6, r.bottom())
        p.restore()

    def paint(self, p, opt, idx):
        if idx.data(Qt.UserRole + 3) == "head":
            return self._paint_head(p, opt, idx)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect.adjusted(0, 1, -6, -1)
        cur = bool(opt.state & QStyle.State_Selected)
        if cur or opt.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T["accent_soft"] if cur else T["hover"]))
            p.drawRoundedRect(r, 6, 6)
        if cur:
            p.setBrush(QColor(T["accent"]))
            p.drawRoundedRect(QRect(r.left(), r.top() + 6, 3, r.height() - 12), 1.5, 1.5)
        f, tf, sf = self._fonts()
        w = self._text_w(self.parent())
        # 시간 칸
        p.setFont(tf)
        p.setPen(QColor(T["accent"] if cur else T["text3"]))
        fm = QFontMetrics(f)
        p.drawText(QRect(r.left() + self.PADX, r.top() + self.PADY, self.TW, fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   idx.data(Qt.UserRole + 1) or "")
        # 대사
        h, sh = self._heights(idx, w)
        x = r.left() + self.PADX + self.TW
        p.setFont(f)
        p.setPen(QColor(T["text"]))
        p.drawText(QRect(x, r.top() + self.PADY, w, h), Qt.TextWordWrap, idx.data(Qt.DisplayRole) or "")
        sub = idx.data(Qt.UserRole + 2)
        if sub:
            p.setFont(sf)
            p.setPen(QColor(T["text2"]))
            p.drawText(QRect(x, r.top() + self.PADY + h + self.GAP, w, sh), Qt.TextWordWrap, sub)
        p.restore()


class _DotBar(QWidget):
    """카드 진행: 점 하나가 카드 하나 (지금 = 포인트색, 외움 = 초록, 헷갈림 = 빨강)."""

    def __init__(self):
        super().__init__()
        self.states = []
        self.setFixedHeight(8)

    def set(self, states):
        self.states = states
        self.update()

    def paintEvent(self, e):
        if not self.states:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.states)
        gap = min(10.0, self.width() / max(1, n))
        r = max(1.5, min(3.0, gap / 3))
        for i, s in enumerate(self.states):
            col = {"cur": T["accent"], "known": T["ok"], "confused": T["danger"]}.get(s, T["line2"])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            x = r + i * gap
            if s == "cur":
                p.drawRoundedRect(QRect(int(x - r), 1, int(r * 4), int(r * 2)), r, r)
            else:
                p.drawEllipse(QPoint(int(x), 4), int(r), int(r))
        p.end()


class _CardFace(QFrame):
    """카드 한 장. 앞: 개념 이름 가운데 크게 / 뒤: 이름 작게 → 뜻 크게 → 다른 이름·일반 정의·강의에서 한 말."""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(260)
        self.setObjectName("CardFace")
        self.setStyleSheet(f"#CardFace{{background:{T['surface2']}; border:1px solid {T['line2']}; border-radius:14px;}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        lay.addWidget(self.scroll)

    def _page(self):
        holder = QWidget()
        v = QVBoxLayout(holder)
        v.setContentsMargins(30, 26, 30, 22)
        v.setSpacing(10)
        self.scroll.setWidget(holder)
        return v

    def show_front(self, text):
        v = self._page()
        v.addStretch(1)
        t = QLabel(text)
        t.setWordWrap(True)
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet(f"color:{T['text']}; font-size:30px; font-weight:700; background:transparent;")
        v.addWidget(t)
        v.addStretch(1)
        h = label("눌러서 뜻 보기", "Faint")
        h.setAlignment(Qt.AlignCenter)
        v.addWidget(h)

    def show_back(self, term, text, info, seek, quotes=(), more=False, on_more=None, on_ask=None):
        v = self._page()
        short = not info and not quotes
        if short:
            v.addStretch(1)  # 짧은 답은 가운데로
        if term:
            v.addWidget(label(term, "Faint", wrap=True))
        t = label(text, wrap=True)
        size = 22 if len(text) <= 60 else 19 if len(text) <= 140 else 17
        t.setStyleSheet(f"color:{T['text']}; font-size:{size}px; font-weight:600; line-height:150%; background:transparent;")
        v.addWidget(t)
        if info:
            v.addSpacing(8)
        for name, val, at in info:
            h = QHBoxLayout()
            h.setSpacing(14)
            k = label(name, "Faint")
            k.setFixedWidth(90)
            h.addWidget(k, 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(2)
            if val:
                col.addWidget(label(no_emoji(val), "Muted", wrap=True))
            if at is not None:
                col.addLayout(row(time_btn(at, seek, "▶ " + be.fmt(at)), "stretch"))
            h.addLayout(col, 1)
            v.addLayout(h)
        if quotes:  # 강의에서 한 말: 처음엔 하나(두 줄), '더 보기'로 전부
            h = QHBoxLayout()
            h.setSpacing(14)
            k = label("강의에서 한 말", "Faint")
            k.setFixedWidth(90)
            h.addWidget(k, 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(6)
            for t, txt in (quotes if more else quotes[:1]):
                q = label(f"“{txt if more or len(txt) <= 90 else txt[:88] + '…'}”", "Muted", wrap=True)
                if not more:
                    clamp2(q, txt)
                col.addWidget(q)
                tb = time_btn(t, seek, "▶ " + be.fmt(t))
                tb.setStyleSheet(f"color:{T['ok']}; padding:2px 4px; font-weight:600;")
                extra = []
                if not more and on_more and (len(quotes) > 1 or len(txt) > 40):
                    mb = QPushButton("더 보기")
                    mb.setObjectName("Ghost")
                    mb.setCursor(Qt.PointingHandCursor)
                    mb.setStyleSheet(f"color:{T['text']}; font-weight:600; padding:2px 6px;")
                    mb.clicked.connect(on_more)
                    extra.append(mb)
                col.addLayout(row(tb, *extra, "stretch", spacing=6))
            h.addLayout(col, 1)
            v.addLayout(h)
        if on_ask:
            v.addSpacing(6)
            a = QPushButton("AI에게 묻기 ↗")
            a.setObjectName("Ghost")
            a.setCursor(Qt.PointingHandCursor)
            a.setStyleSheet(f"color:{T['text']}; font-weight:600; padding:2px 0; text-align:left;")
            a.clicked.connect(on_ask)
            v.addLayout(row(a, "stretch"))
        v.addStretch(1)
        self.scroll.verticalScrollBar().setValue(0)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()


class Player(QWidget):
    """영상·오디오 플레이어 (서버가 LMS 영상도 중계해줘요)."""

    def __init__(self, lid):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.video = QVideoWidget()
        self.video.setMinimumHeight(220)
        self.video.setMaximumHeight(320)
        self.video.setVisible(False)
        self.video.setStyleSheet("background:#000; border-radius:8px;")
        v.addWidget(self.video)
        self.lid = lid
        self.p = QMediaPlayer(self)
        self.out = QAudioOutput(self)
        self.p.setAudioOutput(self.out)
        self.p.setVideoOutput(self.video)
        self._src = QUrl(f"{be.URL}/api/lectures/{lid}/media")
        self.p.setSource(self._src)
        self.p.hasVideoChanged.connect(lambda has: self.video.setVisible(has and self.show_video.isChecked()))

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.play = IconButton("", "play")
        self.play.setFixedWidth(36)
        self.play.clicked.connect(self.toggle)
        self.time = label("00:00 / 00:00", "Muted")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.sliderMoved.connect(lambda ms: self.p.setPosition(ms))
        self.speed = QComboBox()
        for s in ("1×", "1.25×", "1.5×", "1.75×", "2×"):
            self.speed.addItem(s, float(s[:-1]))
        self.speed.currentIndexChanged.connect(lambda: self.p.setPlaybackRate(self.speed.currentData()))
        self.show_video = IconButton("영상", "layers", "Toggle")
        self.show_video.setCheckable(True)
        self.show_video.setChecked(True)
        self.show_video.toggled.connect(lambda on: self.video.setVisible(on and self.p.hasVideo()))
        for w in (self.play, self.time):
            bar.addWidget(w)
        bar.addWidget(self.slider, 1)
        bar.addWidget(self.speed)
        bar.addWidget(self.show_video)
        # 소리만 받아둔 예전 유튜브 강의 → 영상 가져오기
        self.get_video = IconButton("영상 가져오기", "download")
        self.get_video.setToolTip("유튜브에서 영상(720p 이하)을 받아 소리와 합쳐요")
        self.get_video.clicked.connect(self.fetch_video)
        self.get_video.setVisible(False)
        bar.addWidget(self.get_video)
        v.addLayout(bar)
        be.run(be.video_state, lid, on_done=lambda st: self.get_video.setVisible(st == "can"))
        self.p.positionChanged.connect(self._pos)
        self.p.durationChanged.connect(lambda d: self.slider.setRange(0, d))
        self.p.playbackStateChanged.connect(lambda s: self.play.set_icon("pause" if s == QMediaPlayer.PlayingState else "play"))
        self.p.errorOccurred.connect(lambda *_: self.time.setText("이 강의는 재생할 수 있는 영상·음성이 없어요"))

    def _pos(self, ms):
        if not self.slider.isSliderDown():
            self.slider.setValue(ms)
        self.time.setText(f"{be.fmt(ms / 1000)} / {be.fmt(self.p.duration() / 1000)}")

    def toggle(self):
        (self.p.pause if self.p.playbackState() == QMediaPlayer.PlayingState else self.p.play)()

    def seek(self, sec):
        self.p.setPosition(int(sec * 1000))
        self.p.play()

    def stop(self):
        self.p.stop()
        self.p.setSource(QUrl())

    def fetch_video(self):
        pos = self.p.position()
        self.stop()  # 파일을 놓아줘야 합칠 수 있어요
        self.get_video.setEnabled(False)
        self.get_video.setText("영상 받는 중…")

        def done(_):
            self.get_video.setVisible(False)
            self.p.setSource(self._src)
            self.p.setPosition(pos)

        def fail(e):
            self.get_video.setEnabled(True)
            self.get_video.setText("영상 가져오기")
            self.p.setSource(self._src)
            QMessageBox.warning(self, "영상을 받지 못했어요", str(getattr(e, "detail", e)))

        QTimer.singleShot(300, lambda: be.run(be.fetch_video, self.lid, on_done=done, on_error=fail))


class LectureView(QWidget):
    def __init__(self, win, lid, tab=None, seek=None):
        super().__init__()
        self.setObjectName("Page")
        self.win, self.lid = win, lid
        self.tab = tab or "summary"
        self.d = be.lecture(lid)
        self.chat = []
        self.quiz_set = None
        v = QVBoxLayout(self)
        v.setContentsMargins(36, 26, 36, 0)
        v.setSpacing(10)

        # 머리
        self.head = QHBoxLayout()
        tv = QVBoxLayout()
        tv.setSpacing(2)
        self.title = label("", "H1", wrap=True)
        self.meta = label("", "Meta")
        tv.addWidget(self.title)
        tv.addWidget(self.meta)
        self.head.addLayout(tv, 1)
        e = IconButton("편집", "edit")
        e.clicked.connect(self.edit)
        dl = IconButton("", "trash")
        dl.setToolTip("강의 삭제")
        dl.clicked.connect(lambda: self.win.delete_lecture(self.lid))
        xa = IconButton("ChatGPT·Claude에 묻기", "link")
        xa.setToolTip("이 강의 내용을 복사해서 ChatGPT·Claude 같은 AI로 옮겨 물어봐요")

        def ext_ask():
            from .pages import ExternalAskDialog

            ExternalAskDialog(self, [self.lid]).exec()
        xa.clicked.connect(ext_ask)
        self.head.addWidget(xa, 0, Qt.AlignTop)
        self.head.addWidget(e, 0, Qt.AlignTop)
        self.head.addWidget(dl, 0, Qt.AlignTop)
        v.addLayout(self.head)
        self.banner = QFrame()
        self.banner_lay = QHBoxLayout(self.banner)
        self.banner_lay.setContentsMargins(14, 10, 10, 10)
        v.addWidget(self.banner)

        self.player = Player(lid)
        v.addWidget(self.player)

        tabs = QHBoxLayout()
        tabs.setSpacing(0)
        self.tab_btns = QButtonGroup(self)
        for k, name in TABS:
            b = QPushButton(name)
            b.setObjectName("Tab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, key=k: self.show_tab(key))
            self.tab_btns.addButton(b)
            b.setProperty("key", k)
            tabs.addWidget(b)
        tabs.addStretch(1)
        v.addLayout(tabs)
        v.addWidget(hline())
        self.pane = QStackedWidget()
        v.addWidget(self.pane, 1)

        self.render_head()
        self.show_tab(self.tab)
        if seek is not None:
            QTimer.singleShot(400, lambda: self.player.seek(seek))
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self._space)

    def cleanup(self):
        self.player.stop()

    def _space(self):
        if self.tab == "cards" and hasattr(self, "_flip"):
            self._flip()
        elif not isinstance(QApplication.focusWidget(), QLineEdit):
            self.player.toggle()

    # ---------- 머리·상태 ----------
    def render_head(self):
        m = self.d["meta"]
        self.title.setText(m["title"])
        bits = [m.get("course") or "미분류"]
        if m.get("lecture_no"):
            bits.append(f"{m['lecture_no']}강")
        if m.get("duration"):
            bits.append(be.fmt(m["duration"]))
        if m.get("language"):
            bits.append(f"언어 {m['language']}")
        self.meta.setText("  ·  ".join(bits))
        clear(self.banner_lay)
        st = m.get("status")
        if st == "실패":
            self.banner.setObjectName("BannerErr")
            msg = label(f"처리하지 못했어요 — {m.get('error') or ''}", "Error", wrap=True)
            self.banner_lay.addWidget(msg, 1)
            b = IconButton("다시 만들기", "refresh")
            b.clicked.connect(self.retry)
            self.banner_lay.addWidget(b, 0, Qt.AlignTop)
            self.banner.show()
        elif st != "완료":
            self.banner.setObjectName("Banner")
            self.banner_lay.addWidget(Spinner(f"{st}  {m.get('progress') or 0}%" if m.get("progress") else st), 1)
            self.banner.show()
        else:
            self.banner.hide()
        self.banner.setStyleSheet("")  # objectName 반영

    def retry(self):
        m = self.d["meta"]
        if not self.d.get("transcript"):  # 받아쓰기 전에 실패 → 처음부터
            src = (m.get("source") or "").replace("LMS: ", "")
            url = m.get("page_url") or (src if src.startswith("http") or "kucom" in src else "")
            if "kucom" in url and not url.startswith("http"):
                url = "https://" + url
            if url:
                try:
                    new = be.add_url(url, title=m["title"], course=m.get("course", ""), force=True)
                    be.delete(self.lid)
                    self.win.refresh_list(force=True)
                    self.win.open_lecture(new["id"])
                    return
                except Exception as e:  # noqa: BLE001
                    QMessageBox.warning(self, "다시 만들지 못했어요", str(getattr(e, "detail", e)))
                    return
        be.regen(self.lid, "all")
        self.reload()

    def edit(self):
        m = self.d["meta"]
        t, ok = QInputDialog.getText(self, "강의 정보", "제목", text=m["title"])
        if not ok:
            return
        c, ok = QInputDialog.getItem(self, "강의 정보", "과목", [m.get("course") or ""] + self.win.courses(), 0, True)
        if not ok:
            return
        n, ok = QInputDialog.getInt(self, "강의 정보", "몇 강 (0 = 없음)", m.get("lecture_no") or 0, 0, 99)
        if ok:
            be.update_meta(self.lid, title=t.strip() or m["title"], course=c.strip(), lecture_no=n or None)
            self.win.refresh_list(force=True)
            self.reload()

    def on_list_changed(self, ls):
        m = next((x for x in ls if x["id"] == self.lid), None)
        if m and (m.get("status") != self.d["meta"].get("status") or m.get("progress") != self.d["meta"].get("progress")):
            self.reload(keep_pane=m.get("status") not in ("완료", "실패"))

    def reload(self, keep_pane=False):
        self.d = be.lecture(self.lid)
        self.render_head()
        if not keep_pane:
            self.show_tab(self.tab)

    # ---------- 탭 ----------
    def show_tab(self, key):
        self.tab = key
        for b in self.tab_btns.buttons():
            b.setChecked(b.property("key") == key)
        old = self.pane.currentWidget()
        w = getattr(self, f"pane_{key}")()
        self.pane.addWidget(w)
        self.pane.setCurrentWidget(w)
        if old:
            self.pane.removeWidget(old)
            old.deleteLater()

    def _wait(self, s, what, label_text):
        busy = self.d["meta"]["status"] not in ("완료", "실패")
        c = Card(flat=True)
        if busy:
            c.add(Spinner("만드는 중"))
        else:
            c.add(label("아직 없어요.", "Muted"))
            b = IconButton(label_text, "sparkle", "Primary")
            b.clicked.connect(lambda: (be.regen(self.lid, what), self.reload()))
            c.add(row(b, "stretch"))
        s.add(c)

    def _toolbar(self, *items):
        return row(*items, "stretch")

    # 요약
    def pane_summary(self):
        s = Scroll(max_width=860, margins=(0, 18, 12, 30), align="left")
        summ = (self.d.get("summary") or {}).get("markdown")
        if summ:
            rb = IconButton("다시 만들기", "refresh")
            rb.clicked.connect(lambda: (be.regen(self.lid, "summary"), self.reload()))
            cp = IconButton("복사", "copy")
            cp.clicked.connect(lambda: (QApplication.clipboard().setText(no_emoji(summ)), cp.setText("복사됨")))
            ex = IconButton("내보내기", "download")
            ex.clicked.connect(lambda: save_text(self, f"{self.d['meta']['title']}-요약.md", no_emoji(summ), "마크다운 (*.md)"))
            s.add(self._toolbar(rb, cp, ex))
            c = Card()
            c.lay.setContentsMargins(22, 18, 22, 18)
            c.add(Markdown(summ))
            s.add(c)
        else:
            self._wait(s, "summary", "요약 만들기")
        secs = self.d.get("sections") or []
        if secs:
            s.add(label("섹션별 요약", "H2"))
            for sec in secs:
                c = Card()
                c.add(row(time_btn(sec["start"], self.player.seek), label(sec["title"], "H3", wrap=True), "stretch", spacing=4))
                c.add(label(no_emoji(sec["summary"]), wrap=True, select=True))
                for p in sec.get("points", []):
                    c.add(label("·  " + no_emoji(p), "Muted", wrap=True))
                s.add(c)
        s.end()
        return s

    # 받아쓰기
    def pane_transcript(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 14, 0, 0)
        tr = self.d.get("transcript")
        if not tr:
            s = Scroll(margins=(0, 0, 0, 0), align="left")
            self._wait(s, "all", "다시 만들기")
            s.end()
            v.addWidget(s)
            return w
        ko = self.d.get("transcript_ko")
        foreign = self.d["meta"].get("language") not in (None, "ko")
        mode = getattr(self, "_trmode", "both" if ko else "orig")
        bar = [IconButton("TXT", "download"), IconButton("JSON", "download")]
        bar[0].clicked.connect(lambda: save_text(self, f"{self.d['meta']['title']}.txt", "\n".join(f"{be.fmt(x['start'])} {x['text']}" for x in tr)))
        bar[1].clicked.connect(lambda: save_text(self, f"{self.d['meta']['title']}.json", json.dumps(
            {"title": self.d["meta"]["title"], "items": [{"time": be.fmt(x["start"]), **x} for x in tr]}, ensure_ascii=False, indent=1), "JSON (*.json)"))
        if foreign:
            if ko:
                for k, n in (("orig", "원문"), ("both", "같이"), ("ko", "번역")):
                    b = QPushButton(n)
                    b.setObjectName("Toggle")
                    b.setCheckable(True)
                    b.setChecked(mode == k)
                    b.clicked.connect(lambda _=False, kk=k: (setattr(self, "_trmode", kk), self.show_tab("transcript")))
                    bar.append(b)
            else:
                t = IconButton("한국어로 번역", "globe", "Primary")
                t.clicked.connect(lambda: (be.regen(self.lid, "translate"), self.reload()))
                bar.append(t)
        v.addLayout(self._toolbar(*bar))
        lst = QListWidget()
        lst.setObjectName("Transcript")
        lst.setStyleSheet("QListWidget#Transcript::item, QListWidget#Transcript::item:hover, QListWidget#Transcript::item:selected"
                          " { background: transparent; padding: 0; }")
        lst.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        lst.setResizeMode(QListWidget.Adjust)
        lst.setUniformItemSizes(False)
        lst.setMouseTracking(True)
        lst.setItemDelegate(TranscriptDelegate(lst))
        # 줄 → 화면 행. 번역은 문장 단위라(문장 첫 줄에 번역, 뒷줄은 cont), 같이·번역 보기에선 한 문장을 한 행으로 묶어요
        rows = []  # (시작 시간, 본문, 아래 작은 글)
        use_ko = ko and len(ko) == len(tr) and mode in ("both", "ko")
        i = 0
        while i < len(tr):
            j = i + 1
            if use_ko:
                while j < len(tr) and ko[j].get("cont"):
                    j += 1
            orig = " ".join(x["text"].strip() for x in tr[i:j])
            k = ko[i]["text"] if use_ko and not ko[i].get("untranslated") and ko[i].get("text") and ko[i]["text"] != tr[i]["text"] else None
            if mode == "ko":
                rows.append((tr[i]["start"], k or orig, ""))
            elif mode == "both":
                rows.append((tr[i]["start"], orig, k or ""))
            else:  # 원문: 문장 중간에서 끊긴 줄을 한 문장으로 묶어서
                rows.append((tr[i]["start"], tr[i]["text"], ""))
            i = j
        if mode == "orig" or not use_ko:
            from app.study import sentence_groups

            rows = [(tr[g[0]]["start"], " ".join(tr[k]["text"].strip() for k in g), "") for g in sentence_groups(tr)]
        # 섹션 제목 아래로 묶기 (제목을 누르면 접기·펼치기) + 섹션 바로가기 + 찾기
        secs = sorted(self.d.get("sections") or [], key=lambda x: x["start"])
        heads = []  # (헤더 행 번호, 섹션)
        data_rows = []  # (시작 시간, 행 번호)
        si = 0
        for st0, main, sub in rows:
            while si < len(secs) and (secs[si]["start"] <= st0 + 1 or not data_rows and si == 0):
                h = QListWidgetItem(secs[si]["title"])
                h.setData(Qt.UserRole, secs[si]["start"])
                h.setData(Qt.UserRole + 1, be.fmt(secs[si]["start"]))
                h.setData(Qt.UserRole + 3, "head")
                lst.addItem(h)
                heads.append((lst.count() - 1, secs[si]))
                si += 1
            it = QListWidgetItem(main)
            it.setData(Qt.UserRole, st0)
            it.setData(Qt.UserRole + 1, be.fmt(st0))
            it.setData(Qt.UserRole + 2, sub)
            it.setToolTip("누르면 이 부분부터 재생해요")
            lst.addItem(it)
            data_rows.append((st0, lst.count() - 1))
        # 섹션마다 줄 수 (헤더 오른쪽에 표시)
        for k, (r, sec) in enumerate(heads):
            end = heads[k + 1][0] if k + 1 < len(heads) else lst.count()
            lst.item(r).setData(Qt.UserRole + 2, f"{end - r - 1}줄")
        collapsed = self.__dict__.setdefault("_trfold", set())

        def apply_fold():
            q = search.text().strip().lower()
            for k, (r, sec) in enumerate(heads):
                end = heads[k + 1][0] if k + 1 < len(heads) else lst.count()
                lst.item(r).setData(Qt.UserRole + 4, sec["start"] in collapsed)
                any_hit = False
                for j in range(r + 1, end):
                    it = lst.item(j)
                    hit = not q or q in (it.text() + " " + (it.data(Qt.UserRole + 2) or "")).lower()
                    any_hit |= hit
                    lst.setRowHidden(j, (sec["start"] in collapsed and not q) or not hit)
                lst.setRowHidden(r, bool(q) and not any_hit)
            if not heads and q:
                for j in range(lst.count()):
                    it = lst.item(j)
                    lst.setRowHidden(j, q not in (it.text() + " " + (it.data(Qt.UserRole + 2) or "")).lower())

        def clicked(it):
            if it.data(Qt.UserRole + 3) == "head":
                collapsed.symmetric_difference_update({it.data(Qt.UserRole)})
                apply_fold()
            else:
                self.player.seek(it.data(Qt.UserRole))
        lst.itemClicked.connect(clicked)
        search = QLineEdit()
        search.setPlaceholderText("받아쓰기에서 찾기")
        search.setClearButtonEnabled(True)
        search.textChanged.connect(apply_fold)
        jump = QComboBox()
        for r, sec in heads:
            jump.addItem(f"{be.fmt(sec['start'])}  {sec['title']}", r)
        jump.activated.connect(lambda _: (collapsed.discard(lst.item(jump.currentData()).data(Qt.UserRole)), apply_fold(),
                                          lst.scrollToItem(lst.item(jump.currentData()), QListWidget.PositionAtTop)))
        fold_all = tool("collapse", "모두 접기", lambda: (collapsed.update(s["start"] for _, s in heads), apply_fold()))
        open_all = tool("expand", "모두 펼치기", lambda: (collapsed.clear(), apply_fold()))
        v.addLayout(row(jump if heads else label(""), search, *( [open_all, fold_all] if heads else []), spacing=6))
        apply_fold()
        starts = [r[0] for r in data_rows]

        def follow(ms):
            t = ms / 1000
            k = max(0, sum(1 for s0 in starts if s0 <= t) - 1)
            if not data_rows:
                return
            i = data_rows[k][1]
            if lst.currentRow() != i:
                lst.setCurrentRow(i)
                if not lst.isRowHidden(i):
                    lst.scrollToItem(lst.item(i), QListWidget.PositionAtCenter)
        self.player.p.positionChanged.connect(follow)

        def unhook():
            try:
                self.player.p.positionChanged.disconnect(follow)
            except (RuntimeError, TypeError):
                pass  # 플레이어가 먼저 사라진 경우
        lst.destroyed.connect(unhook)
        v.addWidget(lst, 1)
        return w

    # 개념
    def pane_concepts(self):
        s = Scroll(max_width=860, margins=(0, 18, 12, 30), align="left")
        cs = self.d.get("concepts")
        if not cs:
            self._wait(s, "concepts", "개념 정리하기")
            s.end()
            return s
        from app.study import concept_quotes

        marks = (self.d.get("marks") or {}).get("concepts", {})
        deep = self.d.get("deeper") or {}
        segs = self.d.get("transcript") or []
        known = sum(1 for c in cs if marks.get(c["term"]) == "known")
        confused = sum(1 for c in cs if marks.get(c["term"]) == "confused")
        only = getattr(self, "_conly", False)
        opened = self.__dict__.setdefault("_copen", set())
        # 위: 외운 개념 진행 · 헷갈리는 것만 · 카드로 외우기
        bar = QProgressBar()
        bar.setRange(0, len(cs))
        bar.setValue(known)
        bar.setTextVisible(False)
        bar.setFixedSize(120, 4)
        bar.setStyleSheet(f"QProgressBar{{background:{T['line2']};border:none;border-radius:2px}}"
                          f"QProgressBar::chunk{{background:{T['ok']};border-radius:2px}}")
        oc = QPushButton(f"헷갈리는 것만 {confused}")
        oc.setObjectName("Toggle")
        oc.setCheckable(True)
        oc.setChecked(only)
        oc.toggled.connect(lambda on: (setattr(self, "_conly", on), self.show_tab("concepts")))
        cards_btn = IconButton("카드로 외우기", "layers")
        cards_btn.clicked.connect(lambda: self.show_tab("cards"))
        rb = IconButton("", "refresh")
        rb.setToolTip("개념 다시 정리")
        rb.clicked.connect(lambda: (be.regen(self.lid, "concepts"), self.reload()))
        s.add(row(label(f"외운 개념 {known} / {len(cs)}", "Muted"), bar, "stretch", oc, cards_btn, rb))
        for c in sorted(cs, key=lambda x: -x.get("importance", 2)):
            mk = marks.get(c["term"])
            if only and mk != "confused":
                continue
            s.add(self._concept_card(c, mk, c["term"] in opened, concept_quotes(segs, c), deep.get(c["term"]), opened))
        s.end()
        return s

    def _concept_card(self, c, mk, is_open, quotes, deep, opened):
        """접으면 두 줄 미리보기 + 나온 시간, 펼치면 일반 정의·다른 이름·강의에서 한 말·관련 개념."""
        card = Card()
        card.lay.setSpacing(10 if is_open else 6)  # 펼치면 항목 사이를 넉넉하게
        hd = QHBoxLayout()
        hd.setSpacing(8)
        hd.addWidget(label(c["term"], "H3", wrap=True), 1)
        if c.get("emphasized"):  # 강사가 특히 강조한 개념
            em = label("강사 강조", "TagWarn")
            em.setToolTip("강의에서 '중요하다·꼭 알아야 한다'고 강조한 개념이에요")
            hd.addWidget(em, 0, Qt.AlignTop)
        dots = label("".join("●" if i < c.get("importance", 2) else "○" for i in range(3)), "Faint")
        dots.setStyleSheet(f"color:{T['accent']}; letter-spacing:2px;")
        dots.setToolTip(f"중요도 {c.get('importance', 2)}/3")
        hd.addWidget(dots, 0, Qt.AlignTop)
        chev = tool("collapse" if is_open else "expand", "접기" if is_open else "펼치기")

        def toggle(_=False, t=c["term"]):
            opened.symmetric_difference_update({t})
            self.show_tab("concepts")
        chev.clicked.connect(toggle)
        hd.addWidget(chev, 0, Qt.AlignTop)
        card.add(hd)
        body = label(no_emoji(c["definition"]), wrap=True, select=is_open)
        if not is_open:  # 두 줄까지만
            clamp2(body)
            body.setCursor(Qt.PointingHandCursor)
            body.mousePressEvent = lambda e: toggle()
        card.add(body)
        times = [t for t, _ in quotes] or ([c["time"]] if c.get("time") else [])

        def marks_row():
            btns = []
            for val, name, ic in (("confused", "헷갈려요", "help"), ("known", "외웠어요", "check")):
                b = IconButton(name, ic, "Ghost")
                b.setCheckable(True)
                b.setChecked(mk == val)
                b.setStyleSheet(f"color:{T['danger'] if val == 'confused' else T['ok']};" if mk == val else "")
                b.clicked.connect(lambda on, t=c["term"], vv=val: (be.mark(self.lid, "concepts", t, vv if on else None), self.reload()))
                btns.append(b)
            return btns

        if not is_open:
            chips = [time_btn(t, self.player.seek, "▶ " + be.fmt(t)) for t in times[:2]]
            for ch in chips:
                ch.setStyleSheet(f"color:{T['ok']}; padding:2px 4px; font-weight:600;")
            more = [label(f"+{len(times) - 2}", "Faint")] if len(times) > 2 else []
            card.add(row(*chips, *more, "stretch", *marks_row(), spacing=2))
            return card
        # 펼침 (회색 이름표 + 글이 한 문단으로, 강의에서 한 말은 두 줄까지, 관계는 포함·먼저 알 것·비교)
        import html as _h

        def tagged(name, text):
            w = label("", wrap=True, select=True)
            w.setTextFormat(Qt.RichText)
            w.setText(f"<span style='color:{T['text3']}'>{name}</span>&nbsp; <span style='color:{T['text']}'>{_h.escape(text)}</span>")
            w.setStyleSheet("line-height:150%;")
            return w
        if c.get("general"):
            card.add(tagged("일반 정의", no_emoji(c["general"])))
        if c.get("aliases"):
            card.add(tagged("다른 이름", ", ".join(c["aliases"])))
        if c.get("compare"):
            card.add(tagged("비교하는 개념", ", ".join(c["compare"])))
        if quotes:
            card.add(label("강의에서 한 말", "Faint"))
            for t, txt in quotes[:3]:
                tb = time_btn(t, self.player.seek, "▶ " + be.fmt(t))
                tb.setStyleSheet(f"color:{T['ok']}; padding:2px 4px; font-weight:600;")
                q = clamp2(label(txt if len(txt) <= 110 else txt[:108] + "…", wrap=True), txt)  # 두 줄까지
                h = QHBoxLayout()
                h.setSpacing(8)
                h.addWidget(tb, 0, Qt.AlignTop)
                h.addWidget(q, 1)
                card.add(h)
        rel = [("포함", x) for x in c.get("includes") or []] + [("먼저 알 것", x) for x in c.get("prereq") or []]
        if not rel and c.get("related"):
            rel = [("관련", x) for x in c["related"]]
        if rel:
            w = label("", wrap=True)
            w.setTextFormat(Qt.RichText)
            w.setText(" · ".join(f"<span style='color:{T['text3']}'>{k}</span> <span style='color:{T['text']}'>{_h.escape(x)}</span>" for k, x in rel))
            card.add(w)
        if deep:
            for k, val in deep.items():
                if k != "time" and val:
                    card.add(tagged(k, no_emoji(val)))

        def link(text, fn):
            b = QPushButton(text + " ↗")
            b.setObjectName("Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"color:{T['text']}; padding:2px 0; font-weight:500; text-align:left;")
            b.clicked.connect(fn)
            return b
        mm = link("마인드맵에서 보기", lambda: self.show_tab("mindmap"))
        ask = link("AI에게 물어보기", lambda _=False, t=c["term"]: self.ask_about(f"'{t}'를 쉽게 설명해줘. 강의에서 어떤 맥락으로 나왔어?"))
        dp = link("더 깊게 파고들기", lambda: None)

        def go_deep(_=False, t=c["term"], b=dp):
            b.setEnabled(False)
            b.setText("강의에서 찾는 중…")
            be.run(be.deeper, self.lid, t, on_done=lambda *_: self.reload(), on_error=lambda m: (QMessageBox.warning(self, "실패", m), self.reload()))
        dp.clicked.disconnect()
        dp.clicked.connect(go_deep)
        card.add(row(mm, ask, dp, "stretch", spacing=18))
        card.add(row("stretch", *marks_row(), spacing=2))
        return card

    def ask_about(self, text):
        self._prefill = text
        self.show_tab("ask")

    # 퀴즈
    def pane_quiz(self):
        s = Scroll(max_width=820, margins=(0, 18, 12, 30), align="left")
        sets = self.d.get("quiz") or []
        diff = QComboBox()
        diff.addItems(["쉬움", "보통", "어려움"])
        diff.setCurrentIndex(1)
        new = IconButton("새로 만들기", "plus", "Primary")
        new.clicked.connect(lambda: (be.new_quiz(self.lid, diff.currentText()), setattr(self, "quiz_set", None), self.reload()))
        if not sets:
            busy = self.d["meta"]["status"] not in ("완료", "실패")
            s.add(Spinner("만드는 중") if busy else self._toolbar(label("퀴즈가 없어요.", "Muted"), diff, new))
            s.end()
            return s
        idx = len(sets) - 1 if self.quiz_set is None else min(self.quiz_set, len(sets) - 1)
        sel = QComboBox()
        for i, x in enumerate(sets):
            sel.addItem(("" if i == len(sets) - 1 else "지난 퀴즈 · ") + f"{x['name']} ({len(x['questions'])}문제)", i)
        sel.setCurrentIndex(idx)
        sel.currentIndexChanged.connect(lambda i: (setattr(self, "quiz_set", i), self.show_tab("quiz")))
        s.add(self._toolbar(sel, diff, new))
        qs = sets[idx]["questions"]
        only = getattr(self, "_retake", None)
        if only:
            qs = [q for q in qs if q["question"] in only]
        qst = self.__dict__.setdefault("_qstate", {})
        qkey = (idx, tuple(q["question"] for q in qs))
        if qst.get("key") != qkey:
            qst.update(key=qkey, i=0, results={})
        self._results = qst["results"]
        score = label("", "Muted")
        retake = IconButton("", "repeat")
        retake.hide()
        restart = IconButton("처음부터 다시", "refresh")
        restart.clicked.connect(lambda: (setattr(self, "_retake", None), self.show_tab("quiz")))
        retake.clicked.connect(lambda: (setattr(self, "_retake", [k for k, v in self._results.items() if v != "right"]), self.show_tab("quiz")))
        s.add(self._toolbar(score, retake, restart))

        def update_score():
            vals = list(self._results.values())
            right = vals.count("right")
            g = vals.count("guessed")
            score.setText(f"{len(vals)}문제 중 {right}개 확실히 맞음" + (f" · 찍어서 맞음 {g}" if g else ""))
            n = sum(1 for v in vals if v != "right")
            retake.setVisible(n > 0)
            retake.setText(f"틀리거나 찍은 {n}문제 다시 풀기")

        if not qs:
            s.add(label("다시 풀 문제가 없어요.", "Muted"))
            s.end()
            return s
        # 한 문제씩: ← → 이동, 1~4로 고르기
        i = min(qst["i"], len(qs) - 1)
        prog = QProgressBar()
        prog.setRange(0, len(qs))
        prog.setValue(i + 1)
        prog.setTextVisible(False)
        prog.setFixedHeight(4)
        prog.setStyleSheet(f"QProgressBar{{background:{T['line2']};border:none;border-radius:2px}}"
                           f"QProgressBar::chunk{{background:{T['accent']};border-radius:2px}}")
        s.add(row(label(f"{i + 1} / {len(qs)} · {sets[idx].get('difficulty', '보통')}", "Muted"), "stretch"))
        s.add(prog)

        def go(d):
            qst["i"] = max(0, min(len(qs) - 1, qst["i"] + d))
            self.show_tab("quiz")
        self._qpick = None
        s.add(self._question(i, qs[i], update_score))
        prev = IconButton("이전", "left")
        prev.setEnabled(i > 0)
        prev.clicked.connect(lambda: go(-1))
        nxt = IconButton("다음 문제" if i < len(qs) - 1 else "마지막 문제예요", "right", "Primary" if i < len(qs) - 1 else None)
        nxt.setEnabled(i < len(qs) - 1)
        nxt.clicked.connect(lambda: go(1))
        s.add(row(prev, "stretch", label("← → 이동 · 1~4 고르기", "Faint"), "stretch", nxt))
        for key, fn in ((Qt.Key_Left, lambda: go(-1)), (Qt.Key_Right, lambda: go(1))):
            QShortcut(QKeySequence(key), s, activated=fn)
        for n in range(1, 5):
            QShortcut(QKeySequence(getattr(Qt, f"Key_{n}")), s, activated=lambda j=n - 1: self._qpick and self._qpick(j))
        update_score()
        s.end()
        return s

    def _question(self, i, q, on_result):
        c = Card()
        if q.get("concept"):  # 이 문제가 묻는 개념
            c.add(label(q["concept"], "Faint"))
        c.add(row(label(TYPE_LABEL.get(q["type"], "문제"), "TagAccent"), label(f"{i + 1}. {q['question']}", "H3", wrap=True), stretch_last=False))
        exp = QWidget()
        ev = QVBoxLayout(exp)
        ev.setContentsMargins(0, 6, 0, 0)
        exp.hide()
        state = {"correct": None, "conf": None}
        ans_text = (q["choices"][q["answer"]] if q["type"] in ("mc", "ox") else q["answer"])

        def save():
            v = "right" if state["correct"] and state["conf"] != "guess" else ("guessed" if state["correct"] else "wrong")
            self._results[q["question"]] = v
            be.mark(q.get("lecture_id") or self.lid, "quiz", q["question"], v)
            on_result()

        def reveal(correct, mine=""):
            state["correct"] = correct
            res = label(("맞았어요" if correct else "틀렸어요") + (f" — 내 답: {mine}" if mine else ""), "Ok" if correct else "Error")
            ev.addWidget(res)
            if not correct and q["type"] in ("short", "blank"):
                ok = QPushButton("내 답도 맞아요")
                ok.clicked.connect(lambda: (state.update(correct=True), res.setText("맞음으로 처리했어요"), ok.hide(), save()))
                ev.addWidget(ok)
            ev.addWidget(label(f"정답: {ans_text}", "H3", wrap=True))
            ev.addWidget(label(no_emoji(q.get("explanation", "")), "Muted", wrap=True))
            conf = [QPushButton(t) for t in ("확실해요", "애매해요", "찍었어요")]
            grp = QButtonGroup(exp)
            for b, key in zip(conf, ("sure", "unsure", "guess")):
                b.setObjectName("Toggle")
                b.setCheckable(True)
                grp.addButton(b)
                b.clicked.connect(lambda _=False, k=key: (state.update(conf=k), save()))
            extra = []
            if q.get("time"):
                extra.append(time_btn(q["time"], self.player.seek, f"강의 근거 {be.fmt(q['time'])}"))
            ask = IconButton("AI에게 물어보기", "chat")
            ask.clicked.connect(lambda: self.ask_about(f"이 문제를 설명해줘: \"{q['question']}\""))
            ev.addLayout(row(label("얼마나 확실했나요?", "Faint"), *conf, *extra, ask, "stretch"))
            exp.show()
            save()

        if q["type"] in ("mc", "ox"):
            box = QHBoxLayout() if q["type"] == "ox" else QVBoxLayout()
            btns = []
            for j, ch in enumerate(q["choices"]):
                b = QPushButton(ch if q["type"] == "ox" else f"{NUM[j] if j < len(NUM) else j + 1}  {ch}")
                b.setObjectName("Choice")
                b.setCursor(Qt.PointingHandCursor)
                if q["type"] == "ox":
                    b.setMinimumHeight(44)
                    b.setStyleSheet("font-size:18px; font-weight:600; text-align:center;")
                btns.append(b)
                box.addWidget(b)

                def pick(_=False, jj=j):
                    if state["correct"] is not None:
                        return
                    for k, bb in enumerate(btns):
                        bb.setProperty("state", "right" if k == q["answer"] else ("wrong" if k == jj else ""))
                        bb.style().unpolish(bb)
                        bb.style().polish(bb)
                    reveal(jj == q["answer"])
                b.clicked.connect(pick)
            self._qpick = lambda j: (0 <= j < len(btns)) and btns[j].click()
            c.add(box)
        else:
            inp = QLineEdit()
            inp.setPlaceholderText("빈칸에 들어갈 말" if q["type"] == "blank" else "답을 적어보세요")
            go = QPushButton("채점")
            norm = lambda x: re.sub(r"[\s.,·'\"()]", "", str(x)).lower()  # noqa: E731

            def grade():
                if state["correct"] is not None:
                    return
                val = inp.text().strip()
                ok = bool(val) and (norm(ans_text) in norm(val) or norm(val) in norm(ans_text))
                reveal(ok, val or "(비움)")
            go.clicked.connect(grade)
            inp.returnPressed.connect(grade)
            c.add(row(inp, go))
        c.add(exp)
        return c

    # 플래시카드
    def pane_cards(self):
        """앞은 개념 이름, 뒤는 뜻(크게) + 다른 이름·일반 정의·강의에서 한 말. 큰 헷갈려요/외웠어요 버튼, 점 진행 표시."""
        from app.study import concept_quotes

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 16, 0, 16)
        v.setSpacing(10)
        segs = self.d.get("transcript") or []
        src = getattr(self, "_csrc", "concept")
        concepts = self.d.get("concepts") or []
        if src == "concept" and concepts:
            cards = [{"front": c["term"], "back": c["definition"], "term": c["term"], "c": c} for c in concepts]
        else:
            src = "flash"
            cards = [{"front": c["front"], "back": c["back"], "time": c.get("time")} for c in (self.d.get("flashcards") or [])]
        # 외움·헷갈림 표시: 개념 카드는 개념 이름으로, 플래시카드는 앞면 글로 따로 저장해요
        mkind = "concepts" if src == "concept" else "cards"
        marks = (self.d.get("marks") or {}).setdefault(mkind, {}) if isinstance(self.d.get("marks"), dict) else {}
        for c in cards:
            c["key"] = c.get("term") or c["front"]
        only_conf = getattr(self, "_conly_cards", False)
        if only_conf:
            cards = [c for c in cards if marks.get(c["key"]) == "confused"]
        st = self.__dict__.setdefault("_cardst", {})
        if st.get("key") != (src, only_conf, len(cards)):
            st.update(key=(src, only_conf, len(cards)), i=0, back=False, order=list(range(len(cards))))
        # 위 도구줄
        pos = label("", "Muted")
        sel = QComboBox()
        sel.addItem("개념 카드", "concept")
        sel.addItem("플래시카드", "flash")
        sel.setCurrentIndex(0 if src == "concept" else 1)
        sel.currentIndexChanged.connect(lambda: (setattr(self, "_csrc", sel.currentData()), self.show_tab("cards")))
        oc = QPushButton("헷갈린 것만")
        oc.setObjectName("Toggle")
        oc.setCheckable(True)
        oc.setChecked(only_conf)
        oc.toggled.connect(lambda on: (setattr(self, "_conly_cards", on), self.show_tab("cards")))
        shuf = tool("shuffle", "섞기")
        again = tool("refresh", "처음부터")
        ex = tool("download", "Anki·Quizlet으로 내보내기",
                  lambda: save_text(self, f"{self.d['meta']['title']}-cards.txt", "#separator:tab\n#html:true\n" + "\n".join(
                      f"{c['front']}\t{c['back']}".replace("\n", "<br>") for c in cards)))
        v.addLayout(row(pos, "stretch", sel, oc, shuf, again, ex, spacing=4))
        if not cards:
            v.addWidget(label("헷갈린 카드가 없어요." if only_conf else "카드가 없어요.", "Muted"))
            v.addStretch(1)
            return w
        # 왼쪽: 카드(적당한 크기) + 버튼 / 오른쪽: 진행 상황 + 전체 카드 목록 (누르면 그 카드로)
        body = QHBoxLayout()
        body.setSpacing(18)
        v.addLayout(body, 1)
        left = QVBoxLayout()
        left.setSpacing(10)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(760)
        body.addStretch(1)
        body.addWidget(lw, 4, Qt.AlignVCenter)
        dotbar = _DotBar()
        left.addWidget(dotbar)
        face = _CardFace()
        face.setFixedHeight(330)
        left.addWidget(face)
        conf_b = QPushButton()
        know_b = QPushButton()
        for b, col in ((conf_b, T["danger"]), (know_b, T["ok"])):
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(52)
        conf_b.setStyleSheet(f"QPushButton{{font-size:15px;font-weight:600;border-radius:10px;}}")
        know_b.setStyleSheet(f"QPushButton{{font-size:15px;font-weight:600;border-radius:10px;background:{T['ok']};color:white;border:none;}}"
                             f"QPushButton:hover{{background:{T['ok']};}}")
        left.addLayout(row(conf_b, know_b, spacing=10))
        prev, nxt = tool("left", "이전"), tool("right", "다음")
        hint = label("Space 뒤집기   ← → 넘기기   1 헷갈려요   2 외웠어요", "Faint")
        left.addLayout(row(prev, "stretch", hint, "stretch", nxt))
        # 오른쪽 패널
        side = QFrame()
        side.setObjectName("CardSide")
        side.setStyleSheet(f"#CardSide{{background:{T['surface']}; border:1px solid {T['line']}; border-radius:12px;}}")
        side.setMinimumWidth(240)
        side.setMaximumWidth(340)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(16, 14, 16, 14)
        sv.setSpacing(8)
        sv.addWidget(label("진행 상황", "H3"))
        stat = label("", "Muted", wrap=True)
        sv.addWidget(stat)
        pbar = QProgressBar()
        pbar.setTextVisible(False)
        pbar.setFixedHeight(6)
        pbar.setRange(0, max(1, len(cards)))
        sv.addWidget(pbar)
        sv.addSpacing(6)
        sv.addWidget(label("전체 카드", "H3"))
        lst = QListWidget()
        lst.setFrameShape(QFrame.NoFrame)
        lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lst.setTextElideMode(Qt.ElideRight)
        lst.setStyleSheet(f"QListWidget{{background:transparent; outline:none;}}"
                          f"QListWidget::item{{padding:6px 8px; border-radius:7px; color:{T['text']};}}"
                          f"QListWidget::item:selected{{background:{T['accent_soft']}; color:{T['text']};}}"
                          f"QListWidget::item:hover{{background:{T['hover']};}}")
        sv.addWidget(lst, 1)
        side.setFixedHeight(480)
        body.addWidget(side, 2, Qt.AlignVCenter)
        body.addStretch(1)

        def fill_list():
            lst.blockSignals(True)
            lst.clear()
            for j, kk in enumerate(st["order"]):
                c2 = cards[kk]
                m = marks.get(c2["key"])
                dot = "✓" if m == "known" else "?" if m == "confused" else "·"
                it = QListWidgetItem(f"{dot}  {no_emoji(c2['front'])}")
                it.setForeground(QColor(T["ok"] if m == "known" else T["danger"] if m == "confused" else T["text"]))
                it.setToolTip(no_emoji(c2["front"]))
                lst.addItem(it)
            lst.setCurrentRow(st["i"])
            lst.blockSignals(False)

        def jump(r):
            if 0 <= r < len(cards) and r != st["i"]:
                st.update(i=r, back=False, more=False)
                draw()
        lst.currentRowChanged.connect(jump)

        def draw():
            k = st["order"][st["i"]]
            c = cards[k]
            pos.setText(f"{st['i'] + 1} / {len(cards)}")
            if st["back"]:
                info = []
                cc = c.get("c") or {}
                if cc.get("aliases"):
                    info.append(("다른 이름", " · ".join(cc["aliases"]), None))
                if cc.get("general"):
                    info.append(("일반 정의", cc["general"], None))
                q = concept_quotes(segs, cc, 4) if cc else []
                if not q and c.get("time"):
                    info.append(("강의 위치", "", c["time"]))

                def more():
                    st["more"] = True
                    draw()
                face.show_back(no_emoji(c["front"]), no_emoji(c["back"]), info, self.player.seek,
                               quotes=q, more=st.get("more", False), on_more=more,
                               on_ask=lambda _=False, c=c: self.ask_about(card_question(c)))
            else:
                face.show_front(no_emoji(c["front"]))
            states = []
            for j, kk in enumerate(st["order"]):
                states.append("cur" if j == st["i"] else marks.get(cards[kk]["key"]))
            dotbar.set(states)
            nk = sum(1 for c2 in cards if marks.get(c2["key"]) == "known")
            ncf = sum(1 for c2 in cards if marks.get(c2["key"]) == "confused")
            conf_b.setText(f"?  헷갈려요  {ncf}")
            know_b.setText(f"✓  외웠어요  {nk}")
            left_n = len(cards) - nk
            stat.setText(f"외웠어요 {nk} · 헷갈려요 {ncf} · 남은 카드 {left_n}")
            pbar.setValue(nk)
            fill_list()

        def flip():
            st["back"] = not st["back"]
            draw()

        def move(d):
            st["i"] = (st["i"] + d) % len(cards)
            st["back"] = False
            st["more"] = False
            draw()

        def rate(val):
            c = cards[st["order"][st["i"]]]
            cur = marks.get(c["key"])
            new = None if cur == val else val
            be.mark(self.lid, mkind, c["key"], new)
            if new:
                marks[c["key"]] = new
            else:
                marks.pop(c["key"], None)
            move(1)

        def shuffle():
            random.shuffle(st["order"])
            st.update(i=0, back=False)
            draw()

        def restart():
            st.update(i=0, back=False, order=list(range(len(cards))))
            draw()
        self._flip = flip
        face.clicked.connect(flip)
        shuf.clicked.connect(shuffle)
        again.clicked.connect(restart)
        conf_b.clicked.connect(lambda: rate("confused"))
        know_b.clicked.connect(lambda: rate("known"))
        prev.clicked.connect(lambda: move(-1))
        nxt.clicked.connect(lambda: move(1))
        for key, fn in ((Qt.Key_Left, lambda: move(-1)), (Qt.Key_Right, lambda: move(1)),
                        (Qt.Key_1, lambda: rate("confused")), (Qt.Key_2, lambda: rate("known"))):
            QShortcut(QKeySequence(key), w, activated=fn)
        draw()
        return w

    @staticmethod
    def _wrap(t, n):
        out = []
        for para in t.split("\n"):
            while len(para) > n:
                cut = para.rfind(" ", 0, n)
                cut = cut if cut > n // 2 else n
                out.append(para[:cut])
                para = para[cut:].lstrip()
            out.append(para)
        return "\n".join(out)

    # 마인드맵
    def pane_mindmap(self):
        from .mindmap import MindMap

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 14, 0, 16)
        md = (self.d.get("mindmap") or {}).get("markdown")
        if not md:
            s = Scroll(margins=(0, 0, 0, 0), align="left")
            self._wait(s, "mindmap", "마인드맵 만들기")
            s.end()
            v.addWidget(s)
            return w
        mm = MindMap(md)
        rb = IconButton("다시 만들기", "refresh")
        rb.clicked.connect(lambda: (be.regen(self.lid, "mindmap"), self.reload()))
        v.addLayout(self._toolbar(rb, tool("zoomin", "확대", lambda: mm.zoom(1.2)), tool("zoomout", "축소", lambda: mm.zoom(1 / 1.2)),
                                  tool("fit", "전체 보기", mm.fit), tool("expand", "모두 펼치기", lambda: mm.set_all(False)),
                                  tool("collapse", "모두 접기", lambda: mm.set_all(True)), label("카드 제목을 누르면 접기·펼치기, 휠로 확대, 끌어서 이동", "Faint")))
        frame = QFrame()
        frame.setObjectName("Card")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(1, 1, 1, 1)
        fl.addWidget(mm)
        v.addWidget(frame, 1)
        return w

    # 질문하기
    def pane_ask(self):
        return AskPane(self, [self.lid], self.chat, getattr(self, "_prefill", ""), self.player.seek)

    # 강의자료·필기
    def pane_materials(self):
        s = Scroll(max_width=900, margins=(0, 18, 12, 30), align="left")
        intro = Card(flat=True)
        intro.add(label("강의자료(PDF·PPT·Word)를 올리면 질문하기 검색과 요약에 같이 쓰여요.\n"
                        "PDF·PPT는 '손글씨 필기 만들기'로 슬라이드마다 교수님 설명을 찾아 여백에 손글씨 메모·형광펜·밑줄을 그려줘요.", "Muted", wrap=True))
        up = IconButton("자료 올리기", "plus", "Primary")

        def upload():
            p, _ = QFileDialog.getOpenFileName(self, "강의자료 선택", "", "강의자료 (*.pdf *.pptx *.ppt *.docx *.txt *.md)")
            if p:
                try:
                    be.add_material(self.lid, p)
                except Exception as e:  # noqa: BLE001
                    QMessageBox.warning(self, "올리지 못했어요", str(e))
                self.reload()
        up.clicked.connect(upload)
        intro.add(row(up, "stretch"))
        s.add(intro)
        # 필기 스타일 (글씨체·크기·종이·줄·펜) — 바꾸면 '지금 필기에 적용'으로 AI 없이 다시 그려요
        from .handstyle_panel import HandStylePanel

        sc = Card()
        has_notes = bool(self.d.get("papernotes") or self.d.get("handnotes"))
        ap = IconButton("지금 필기에 적용", "refresh", "Primary")
        ap.setVisible(False)
        msg = label("", "Muted")

        def apply_style():
            ap.setEnabled(False)
            msg.setText("다시 그리는 중…")

            def fin(n):
                self.reload()

            be.run(be.redraw_notes, self.lid, on_done=fin,
                   on_error=lambda e: (msg.setText(f"다시 그리지 못했어요: {e}"), ap.setEnabled(True)))
        ap.clicked.connect(apply_style)
        sc.add(row(label("필기 스타일", "H3"), label("공책·슬라이드 필기에 같이 쓰여요", "Faint"), "stretch", msg, ap))
        panel = HandStylePanel(compact=True)
        panel.changed.connect(lambda: ap.setVisible(has_notes))
        sc.add(panel)
        s.add(sc)
        # 자료가 없어도: 받아쓰기만으로 줄 공책에 손글씨 필기
        pc = Card()
        pn = self.d.get("papernotes")
        pb = IconButton("공책 필기 다시 만들기" if pn else "공책에 필기하기", "pen", None if pn else "Primary")
        pb.setEnabled(bool(self.d.get("transcript")))
        pb.clicked.connect(lambda: (be.papernotes(self.lid), self.reload()))
        pc.add(row(label("종이 공책 필기", "H3"), label("자료 없이 · 받아쓰기로", "Faint"), "stretch", pb))
        if not pn:
            pc.add(label("강의자료가 없어도 돼요. 구간마다 교수님 설명을 줄 공책에 손글씨로 정리해요 — 제목, 메모, 형광펜, 빨간 펜 '중요!'.",
                         "Muted", wrap=True))
        else:
            self._pdf_actions(pc, be.material_path(self.lid, pn["out"]))
        s.add(pc)
        hn = self.d.get("handnotes")
        for m in self.d.get("materials") or []:
            c = Card()
            can = bool(re.search(r"\.(pdf|pptx?)$", m["file"], re.I))
            mine = hn if hn and hn.get("file") == m["file"] else None
            btns = []
            if can:
                b = IconButton("필기 다시 만들기" if mine else "손글씨 필기 만들기", "pen", None if mine else "Primary")
                b.clicked.connect(lambda _=False, f=m["file"]: (be.handnotes(self.lid, f), self.reload()))
                btns.append(b)
            c.add(row(label(m["file"], "H3"), label(f"{len(m['pages'])}쪽", "Faint"), "stretch", *btns))
            if mine:
                self._pdf_actions(c, be.material_path(self.lid, mine["out"]))
            s.add(c)
        s.end()
        return s

    def _pdf_actions(self, card, path):
        op = IconButton("PDF 앱으로 열기", "file")
        op.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
        sv = IconButton("다른 이름으로 저장", "download")

        def save_pdf():
            out, _ = QFileDialog.getSaveFileName(self, "필기 노트 저장", path.name, "PDF (*.pdf)")
            if out:
                Path(out).write_bytes(path.read_bytes())
        sv.clicked.connect(save_pdf)
        card.add(row(op, sv, "stretch"))
        card.add(pdf_view(path, 560))


def pdf_view(path, height=520):
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtPdfWidgets import QPdfView

    view = QPdfView()
    doc = QPdfDocument(view)
    doc.load(str(path))
    view.setDocument(doc)
    view.setPageMode(QPdfView.PageMode.MultiPage)
    view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
    view.setMinimumHeight(height)
    view.setStyleSheet(f"background:{T['surface2']}; border-radius:8px;")
    return view


class AskPane(QWidget):
    """질문하기 (한 강의 또는 여러 강의 범위)."""

    def __init__(self, owner, ids, hist, prefill="", seek=None):
        super().__init__()
        self.owner, self.ids, self.hist, self.seek_cb = owner, ids, hist, seek
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 14, 0, 16)
        self.scroll = Scroll(max_width=820, margins=(0, 0, 0, 0), align="left")
        v.addWidget(self.scroll, 1)
        self.inp = QLineEdit(prefill)
        self.inp.setPlaceholderText("강의 내용에 대해 물어보세요 — 답에 근거 시간이 붙어요")
        send = IconButton("보내기", "chat", "Primary")
        send.clicked.connect(self.send)
        self.inp.returnPressed.connect(self.send)
        v.addLayout(row(self.inp, send))
        self.draw()

    def draw(self):
        clear(self.scroll.body)
        if not self.hist:
            self.scroll.add(label("예: \"이번 강의에서 제일 중요한 개념 3개가 뭐야?\"", "Muted"))
        for m in self.hist:
            c = Card(flat=m["role"] == "user")
            if m["role"] == "user":
                c.add(label(m["content"], wrap=True, select=True))
            elif m.get("pending"):
                c.add(Spinner("강의에서 찾는 중"))
            else:
                c.add(Markdown(m["content"]))
                if m.get("sources"):
                    srcs = []
                    for sdoc in m["sources"]:
                        b = QPushButton(f"[{sdoc['n']}] {sdoc['label']}")
                        b.setObjectName("Ghost")
                        b.setToolTip(sdoc.get("text", ""))
                        b.setStyleSheet(f"color:{T['accent']}; font-size:12px;")
                        if sdoc.get("kind") == "transcript":
                            b.clicked.connect(lambda _=False, sd=sdoc: self.jump(sd))
                        srcs.append(b)
                    c.add(row(*srcs, "stretch", spacing=2))
            self.scroll.add(c)
        self.scroll.end()
        QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    def jump(self, sd):
        if self.seek_cb and sd.get("lecture_id") in self.ids and len(self.ids) == 1:
            self.seek_cb(sd["time"])
        else:
            self.owner.win.open_lecture(sd["lecture_id"], tab="transcript", seek=sd["time"])

    def send(self):
        q = self.inp.text().strip()
        if not q or (self.hist and self.hist[-1].get("pending")):
            return
        self.inp.clear()
        history = [{"role": h["role"], "content": h["content"]} for h in self.hist if not h.get("pending")]
        self.hist.append({"role": "user", "content": q})
        self.hist.append({"role": "assistant", "content": "", "pending": True})
        self.draw()

        def done(r):
            self.hist[-1] = {"role": "assistant", "content": r["answer"], "sources": r["sources"]}
            self.draw()

        def err(msg):
            self.hist[-1] = {"role": "assistant", "content": "답하지 못했어요: " + msg}
            self.draw()
        be.run(be.ask, self.ids, q, history, on_done=done, on_error=err)
