"""일정·과제 달력: 한 달 칸마다 그날 마감·일정을 색 띠로 보여주고, 날짜를 누르면 그날 목록을 알려줘요."""
import datetime as dt

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import theme
from .theme import T
from .widgets import IconButton, label, tool

WEEK = ["일", "월", "화", "수", "목", "금", "토"]


def kind_color(it):
    """항목 종류별 색: 과제 보라, 퀴즈 주황, 시험 빨강, 공지 속 일정 초록, 끝낸 것 회색."""
    if it.get("done") or it.get("submitted"):
        return T["text3"]
    if it.get("type") == "notice":
        return T["danger"] if "시험" in (it.get("kind") or "") + it.get("title", "") else T["ok"]
    if it.get("type") == "quiz" or "시험" in it.get("title", ""):
        return T["warn"] if it.get("type") == "quiz" else T["danger"]
    return T["accent"]


class MonthGrid(QWidget):
    picked = Signal(object)  # datetime.date

    def __init__(self, items):
        super().__init__()
        self.items = items
        today = dt.date.today()
        self.year, self.month = today.year, today.month
        self.selected = today
        self.setMouseTracking(True)
        self.hover = None
        self.setMinimumHeight(700)
        self._index()

    def _index(self):
        self.by_day = {}
        for it in self.items:
            if it.get("due_ts"):
                d = dt.date.fromtimestamp(it["due_ts"])
                self.by_day.setdefault(d, []).append(it)
        for v in self.by_day.values():
            v.sort(key=lambda x: (bool(x.get("done") or x.get("submitted")), x["due_ts"]))

    def set_month(self, y, m):
        self.year, self.month = y, m
        self.update()

    def days(self):
        """6주 × 7일 (일요일 시작)."""
        first = dt.date(self.year, self.month, 1)
        start = first - dt.timedelta(days=(first.weekday() + 1) % 7)
        return [start + dt.timedelta(days=i) for i in range(42)]

    def _geom(self):
        head = 28
        cw = self.width() / 7
        ch = (self.height() - head) / 6
        return head, cw, ch

    def _cell_at(self, pos):
        head, cw, ch = self._geom()
        if pos.y() < head:
            return None
        c, r = int(pos.x() // cw), int((pos.y() - head) // ch)
        if 0 <= c < 7 and 0 <= r < 6:
            return self.days()[r * 7 + c]
        return None

    def mouseMoveEvent(self, e):
        d = self._cell_at(e.position())
        if d != self.hover:
            self.hover = d
            self.setCursor(Qt.PointingHandCursor if d else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        d = self._cell_at(e.position())
        if d:
            self.selected = d
            if d.month != self.month:
                self.set_month(d.year, d.month)
            self.update()
            self.picked.emit(d)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        head, cw, ch = self._geom()
        small = QFont(theme.FAMILY)
        small.setPixelSize(12)
        chip = QFont(theme.FAMILY)
        chip.setPixelSize(11)
        bold = QFont(theme.FAMILY)
        bold.setPixelSize(12)
        bold.setWeight(QFont.DemiBold)
        # 요일 머리
        p.setFont(small)
        for i, w in enumerate(WEEK):
            p.setPen(QColor(T["danger"] if i == 0 else T["accent"] if i == 6 else T["text3"]))
            p.drawText(QRectF(i * cw, 0, cw, head), Qt.AlignCenter, w)
        today = dt.date.today()
        fm = QFontMetrics(chip)
        now_ts = dt.datetime.now().timestamp()
        for k, d in enumerate(self.days()):
            r, c = divmod(k, 7)
            rect = QRectF(c * cw + 2, head + r * ch + 2, cw - 4, ch - 4)
            out = d.month != self.month
            # 칸 바탕
            if d == self.selected:
                p.setPen(QColor(T["accent"]))
                p.setBrush(QColor(T["accent_soft"]))
            elif d == self.hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T["hover"]))
            else:
                p.setPen(QColor(T["line"]))
                p.setBrush(QColor(T["surface"] if not out else T["bg"]))
            p.drawRoundedRect(rect, 7, 7)
            # 날짜 숫자 (오늘은 동그라미)
            num = QRectF(rect.left() + 6, rect.top() + 5, 22, 20)
            if d == today:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T["accent"]))
                p.drawEllipse(num)
                p.setPen(QColor(T["accent_ink"]))
            else:
                col = T["danger"] if c == 0 else T["accent"] if c == 6 else T["text"]
                p.setPen(QColor(T["text3"] if out else col))
            p.setFont(bold)
            p.drawText(num, Qt.AlignCenter, str(d.day))
            # 그날 항목: 색 띠 + 제목 (칸 높이에 맞게 몇 개, 넘치면 +N)
            its = self.by_day.get(d, [])
            line_h = 17
            room = max(0, int((rect.height() - 30) // (line_h + 2)))
            show = its if len(its) <= room else its[: max(0, room - 1)]
            y = rect.top() + 28
            p.setFont(chip)
            for it in show:
                past = it.get("due_ts", 0) < now_ts  # 지난 일정은 흐리게
                col = QColor(kind_color(it))
                if past:
                    col.setAlpha(130)
                bar = QRectF(rect.left() + 4, y, rect.width() - 8, line_h)
                bg = QColor(col)
                bg.setAlpha(20 if out or past else 40)
                p.setPen(Qt.NoPen)
                p.setBrush(bg)
                p.drawRoundedRect(bar, 4, 4)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(bar.left(), bar.top() + 2, 3, line_h - 4), 1.5, 1.5)
                p.setPen(QColor(T["text3"] if out or past or it.get("done") or it.get("submitted") else T["text"]))
                text = fm.elidedText(it.get("title", ""), Qt.ElideRight, int(bar.width() - 10))
                p.drawText(bar.adjusted(7, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
                y += line_h + 2
            if len(its) > len(show):
                p.setPen(QColor(T["text2"]))
                p.drawText(QRectF(rect.left() + 6, y, rect.width() - 10, line_h), Qt.AlignVCenter | Qt.AlignLeft,
                           f"+{len(its) - len(show)}개 더")
        p.end()


class ScheduleCalendar(QWidget):
    """달 이동 줄 + 달력 + 색 설명."""

    picked = Signal(object)

    def __init__(self, items):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.grid = MonthGrid(items)
        self.title = label("", "H2")
        prev = tool("left", "이전 달", lambda: self.shift(-1))
        nxt = tool("right", "다음 달", lambda: self.shift(1))
        today = IconButton("오늘", "calendar")
        today.clicked.connect(self.go_today)
        h = QHBoxLayout()
        h.addWidget(self.title)
        h.addWidget(prev)
        h.addWidget(nxt)
        h.addStretch(1)
        for name, col in (("과제", T["accent"]), ("퀴즈", T["warn"]), ("시험", T["danger"]), ("공지 속 일정", T["ok"]), ("끝냄", T["text3"])):
            dot = label("●", "Faint")
            dot.setStyleSheet(f"color:{col};")
            h.addWidget(dot)
            h.addWidget(label(name, "Faint"))
        h.addSpacing(8)
        h.addWidget(today)
        v.addLayout(h)
        # 이 달에 아무것도 없으면: 가장 가까운 일정이 있는 달로 가는 버튼
        self.empty = QHBoxLayout()
        self.empty_lbl = label("", "Muted")
        self.empty_btn = IconButton("", "right")
        self.empty_btn.clicked.connect(self._jump)
        self.empty.addWidget(self.empty_lbl)
        self.empty.addWidget(self.empty_btn)
        self.empty.addStretch(1)
        v.addLayout(self.empty)
        v.addWidget(self.grid)
        self.grid.picked.connect(self.picked.emit)
        self.grid.picked.connect(lambda _: self._title())
        self._title()

    def _title(self):
        self.title.setText(f"{self.grid.year}년 {self.grid.month}월")
        self._near = None
        if self.month_count() == 0 and self.grid.by_day:
            cur = dt.date(self.grid.year, self.grid.month, 15)
            self._near = min(self.grid.by_day, key=lambda d: abs((d - cur).days))
        on = self._near is not None
        self.empty_lbl.setVisible(on)
        self.empty_btn.setVisible(on)
        if on:
            n = sum(len(v) for d, v in self.grid.by_day.items() if (d.year, d.month) == (self._near.year, self._near.month))
            self.empty_lbl.setText("이 달에는 마감·일정이 없어요.")
            self.empty_btn.setText(f"{self._near.year}년 {self._near.month}월 보기 ({n}개)")
        elif not self.grid.by_day:
            self.empty_lbl.setText("아직 달력에 넣을 일정이 없어요. 크롬 확장이 LMS 과제·공지를 가져오면 여기에 표시돼요.")
            self.empty_lbl.setVisible(True)

    def _jump(self):
        d = self._near
        if d:
            self.grid.selected = d
            self.grid.set_month(d.year, d.month)
            self._title()
            self.picked.emit(d)

    def shift(self, n):
        y, m = self.grid.year, self.grid.month + n
        y, m = (y - 1, 12) if m < 1 else (y + 1, 1) if m > 12 else (y, m)
        self.grid.set_month(y, m)
        self._title()

    def go_today(self):
        t = dt.date.today()
        self.grid.selected = t
        self.grid.set_month(t.year, t.month)
        self._title()
        self.picked.emit(t)

    def month_count(self):
        return sum(len(v) for d, v in self.grid.by_day.items() if d.year == self.grid.year and d.month == self.grid.month)
