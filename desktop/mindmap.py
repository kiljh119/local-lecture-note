"""마인드맵: 가운데 주제 + 양옆으로 균형 있게 놓인 '가지 카드'. 카드 안에 하위 항목이 목록으로 들어가 한눈에 읽혀요.
카드 머리를 누르면 접기·펼치기, 휠로 확대, 끌어서 이동."""
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QGraphicsScene, QGraphicsView

from . import theme
from .theme import T

BRANCH = ["#7C7FF2", "#4CB782", "#E5A84B", "#E06C9F", "#4AA3DF", "#A57BE8", "#D9824A"]
CARD_W = 300
GAP_X = 96   # 가운데 주제 ↔ 카드
GAP_Y = 18   # 카드 사이


def parse(md):
    """'# 제목' / '## 대주제' / '- 하위' (들여쓰기) → {text, children}."""
    root = {"text": "마인드맵", "children": []}
    stack = [(-1, root)]
    for raw in (md or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", line.strip())
        if m:
            level = len(m.group(1)) - 1
            text = m.group(2)
        else:
            m = re.match(r"^(\s*)[-*+]\s+(.*)", line)
            if not m:
                continue
            level = 2 + len(m.group(1).replace("\t", "  ")) // 2
            text = m.group(2)
        text = re.sub(r"[*_`]", "", text).strip()
        if level == 0:
            root["text"] = text
            stack = [(0, root)]
            continue
        node = {"text": text, "children": []}
        while stack and stack[-1][0] >= level:
            stack.pop()
        (stack[-1][1] if stack else root)["children"].append(node)
        stack.append((level, node))
    # '##' 없이 '-'만 있는 개요면 첫 단계 목록을 가지로 써요
    return root


def _font(px, weight=QFont.Normal):
    f = QFont(theme.FAMILY)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def _text_h(font, text, w):
    return QFontMetrics(font).boundingRect(QRectF(0, 0, w, 100000).toRect(), Qt.TextWordWrap, text).height()


def _flatten(children, depth=0):
    """카드 안 목록: (깊이, 글) — 2단계까지만 들여쓰고 더 깊은 건 2단계로 붙여요."""
    out = []
    for c in children:
        out.append((min(depth, 1), c["text"]))
        out += _flatten(c["children"], depth + 1)
    return out


class Root(QGraphicsItem):
    def __init__(self, text):
        super().__init__()
        self.text = text
        self.font = _font(17, QFont.DemiBold)
        fm = QFontMetrics(self.font)
        self.tw = min(fm.horizontalAdvance(text) + 2, 240)
        self.th = _text_h(self.font, text, self.tw)
        self.w, self.h = self.tw + 40, self.th + 26

    def boundingRect(self):
        return QRectF(-self.w / 2, -self.h / 2, self.w, self.h)

    def paint(self, p, *_):
        p.setRenderHint(QPainter.Antialiasing)
        r = self.boundingRect()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T["accent"]))
        p.drawRoundedRect(r, 12, 12)
        p.setPen(QColor(T["accent_ink"]))
        p.setFont(self.font)
        p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, self.text)


class Card(QGraphicsItem):
    """가지 하나: 색 머리 + 하위 항목 목록."""

    PAD = 14

    def __init__(self, data, color, view):
        super().__init__()
        self.data, self.color, self.view = data, color, view
        self.items = _flatten(data["children"])
        self.collapsed = False
        self.hover = False
        self.hf, self.f1, self.f2, self.ff = _font(15, QFont.DemiBold), _font(13), _font(12), _font(11)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor if self.items else Qt.ArrowCursor)
        self.measure()

    def measure(self):
        iw = CARD_W - self.PAD * 2
        self.head_h = _text_h(self.hf, self.data["text"], iw - 14) + 24
        self.rows = []
        y = self.head_h
        if self.items and not self.collapsed:
            y += 2
            for d, t in self.items:
                ind = 14 if d == 0 else 30
                f = self.f1 if d == 0 else self.f2
                h = _text_h(f, t, iw - ind)
                self.rows.append((d, t, y, h, ind))
                y += h + (7 if d == 0 else 4)
            y += 8
        self.h = y
        self.prepareGeometryChange()

    def boundingRect(self):
        return QRectF(0, 0, CARD_W, self.h)

    def anchor_y(self):
        return self.head_h / 2

    def paint(self, p, *_):
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.color)
        r = self.boundingRect()
        p.setPen(QPen(QColor(T["line2"]), 1))
        p.setBrush(QColor(T["surface2"]))
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        # 머리 배경 (가지 색을 옅게)
        clip = QPainterPath()
        clip.addRoundedRect(r.adjusted(1, 1, -1, -1), 9.5, 9.5)
        tint = QColor(c)
        tint.setAlpha((70 if self.hover else 46) if theme.mode() == "dark" else (50 if self.hover else 30))
        p.save()
        p.setClipPath(clip)
        p.fillRect(QRectF(0, 0, CARD_W, self.head_h), tint)
        p.restore()
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(self.PAD + 4, self.head_h / 2), 4, 4)
        p.setPen(QColor(T["text"]))
        p.setFont(self.hf)
        p.drawText(QRectF(self.PAD + 14, 12, CARD_W - self.PAD * 2 - 14, self.head_h - 24), Qt.TextWordWrap | Qt.AlignVCenter,
                   self.data["text"])
        if self.collapsed and self.items:
            p.setFont(self.ff)
            p.setPen(QColor(T["text3"]))
            p.drawText(QRectF(0, 0, CARD_W - self.PAD, self.head_h), Qt.AlignRight | Qt.AlignVCenter, f"+{len(self.items)}")
        for d, t, y, h, ind in self.rows:
            x = self.PAD + ind
            if d == 0:
                p.setPen(Qt.NoPen)
                p.setBrush(c)
                fm = QFontMetrics(self.f1)
                p.drawEllipse(QPointF(self.PAD + 4, y + fm.ascent() * 0.62 + 2), 2.6, 2.6)
                p.setPen(QColor(T["text"]))
                p.setFont(self.f1)
            else:
                p.setPen(QPen(QColor(T["line2"]), 1.2))
                p.drawLine(QPointF(self.PAD + 18, y + 2), QPointF(self.PAD + 18, y + h - 2))
                p.setPen(QColor(T["text2"]))
                p.setFont(self.f2)
            p.drawText(QRectF(x, y, CARD_W - self.PAD - x, h), Qt.TextWordWrap, t)

    def hoverEnterEvent(self, e):
        self.hover = True
        self.update()

    def hoverLeaveEvent(self, e):
        self.hover = False
        self.update()

    def mousePressEvent(self, e):
        if self.items and e.pos().y() <= self.head_h:
            self.collapsed = not self.collapsed
            self.measure()
            self.view.relayout()
        else:
            e.ignore()


class MindMap(QGraphicsView):
    def __init__(self, md):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setFrameShape(QGraphicsView.NoFrame)
        tree = parse(md)
        branches = tree["children"]
        # '## 대주제'가 하나뿐이면 그 아래 항목들을 가지로 펼쳐요
        if len(branches) == 1 and len(branches[0]["children"]) >= 2:
            branches = branches[0]["children"]
        self.root = Root(tree["text"])
        self.scene().addItem(self.root)
        self.cards = [Card(b, BRANCH[i % len(BRANCH)], self) for i, b in enumerate(branches)]
        for c in self.cards:
            self.scene().addItem(c)
        self._edges = []
        self.relayout(fit=True)
        theme.on_change(self._recolor)
        self._recolor()

    def _recolor(self):
        self.setBackgroundBrush(QBrush(QColor(T["surface"])))
        for c in self.cards:
            c.measure()
        self.relayout()

    def _split(self):
        """오른쪽부터 위→아래로 채우고, 높이가 절반을 넘으면 왼쪽으로 (시계 방향으로 읽혀요)."""
        if len(self.cards) <= 2:
            return self.cards, []
        total = sum(c.h + GAP_Y for c in self.cards)
        right, acc = [], 0
        for c in self.cards:
            if acc >= total / 2 and right:
                break
            right.append(c)
            acc += c.h + GAP_Y
        return right, self.cards[len(right):]

    def relayout(self, fit=False):
        for e in self._edges:
            self.scene().removeItem(e)
        self._edges = []
        right, left = self._split()
        rw = self.root.w / 2
        for side, cards in ((1, right), (-1, left)):
            total = sum(c.h for c in cards) + GAP_Y * max(0, len(cards) - 1)
            y = -total / 2
            x = rw + GAP_X if side == 1 else -rw - GAP_X - CARD_W
            for c in cards:
                c.setPos(x, y)
                ay = y + c.anchor_y()
                sx = rw * side
                ex = x if side == 1 else x + CARD_W
                path = QPainterPath(QPointF(sx, 0))
                mx = (sx + ex) / 2
                path.cubicTo(QPointF(mx, 0), QPointF(mx, ay), QPointF(ex, ay))
                edge = QGraphicsPathItem(path)
                col = QColor(c.color)
                col.setAlpha(200)
                pen = QPen(col, 2.2)
                pen.setCapStyle(Qt.RoundCap)
                edge.setPen(pen)
                edge.setZValue(-1)
                self.scene().addItem(edge)
                self._edges.append(edge)
                y += c.h + GAP_Y
        self.scene().setSceneRect(self.scene().itemsBoundingRect().adjusted(-40, -40, 40, 40))
        if fit:
            self.fit()

    def fit(self):
        self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)
        if self.transform().m11() > 1.1:
            self.resetTransform()
            self.scale(1.1, 1.1)

    def showEvent(self, e):
        super().showEvent(e)
        self.fit()

    def zoom(self, f):
        self.scale(f, f)

    def wheelEvent(self, e):
        self.zoom(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)

    def set_all(self, collapsed):
        for c in self.cards:
            c.collapsed = collapsed
            c.measure()
        self.relayout(fit=True)
