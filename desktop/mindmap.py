"""마인드맵: 마크다운 개요(# / ## / -)를 가로 트리로 그려요. 노드를 누르면 접기·펼치기, 휠로 확대."""
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QGraphicsScene, QGraphicsView

from . import theme
from .theme import T

BRANCH = ["#7C7FF2", "#4CB782", "#E5A84B", "#E06C9F", "#4AA3DF", "#A57BE8", "#D9824A"]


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
    return root


class Node(QGraphicsItem):
    def __init__(self, data, depth, color, view):
        super().__init__()
        self.data, self.depth, self.color, self.view = data, depth, color, view
        self.collapsed = depth >= 3
        f = QFont(theme.FAMILY)
        f.setPointSizeF(12 if depth == 0 else 10 if depth == 1 else 9)
        f.setWeight(QFont.DemiBold if depth <= 1 else QFont.Normal)
        self.font = f
        fm = QFontMetrics(f)
        self.text = data["text"]
        w = min(fm.horizontalAdvance(self.text), 260)
        self.lines = self._wrap(fm, 260)
        self.w = w + (28 if depth <= 1 else 16)
        self.h = fm.height() * len(self.lines) + (14 if depth <= 1 else 8)
        self.setCursor(Qt.PointingHandCursor if data["children"] else Qt.ArrowCursor)
        self.setAcceptHoverEvents(True)
        self.hover = False

    def _wrap(self, fm, maxw):
        out, cur = [], ""
        for ch in self.text:
            if fm.horizontalAdvance(cur + ch) > maxw:
                out.append(cur)
                cur = ch
            else:
                cur += ch
        out.append(cur)
        return out

    def boundingRect(self):
        return QRectF(0, -self.h / 2, self.w, self.h)

    def paint(self, p, *_):
        r = self.boundingRect()
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.color)
        if self.depth == 0:
            p.setBrush(QColor(T["accent"]))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 8, 8)
            p.setPen(QColor("white"))
        elif self.depth == 1:
            fill = QColor(c)
            fill.setAlpha(40 if theme.mode() == "dark" else 28)
            p.setBrush(fill)
            p.setPen(QPen(c, 1.2))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor(T["text"]))
        else:
            if self.hover:
                p.setBrush(QColor(T["hover"]))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor(T["text"]))
        p.setFont(self.font)
        fm = QFontMetrics(self.font)
        pad = 14 if self.depth <= 1 else 8
        y = r.top() + (self.h - fm.height() * len(self.lines)) / 2 + fm.ascent()
        for ln in self.lines:
            p.drawText(QPointF(r.left() + pad, y), ln)
            y += fm.height()
        if self.data["children"] and self.collapsed:
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawEllipse(QPointF(r.right() + 6, 0), 4.5, 4.5)

    def hoverEnterEvent(self, e):
        self.hover = True
        self.update()

    def hoverLeaveEvent(self, e):
        self.hover = False
        self.update()

    def mousePressEvent(self, e):
        if self.data["children"]:
            self.collapsed = not self.collapsed
            self.view.relayout()


class MindMap(QGraphicsView):
    def __init__(self, md):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.tree = parse(md)
        self._nodes = {}
        self._build(self.tree, 0, None)
        self.relayout(fit=True)
        theme.on_change(self._recolor)
        self._recolor()

    def _recolor(self):
        self.setBackgroundBrush(QBrush(QColor(T["surface"])))
        self.relayout()

    def _build(self, data, depth, color):
        if depth == 1:
            color = BRANCH[len([k for k in self._nodes.values() if k.depth == 1]) % len(BRANCH)]
        n = Node(data, depth, color or T["accent"], self)
        self.scene().addItem(n)
        self._nodes[id(data)] = n
        for c in data["children"]:
            self._build(c, depth + 1, color)

    def _visible_children(self, data):
        n = self._nodes[id(data)]
        return [] if n.collapsed else data["children"]

    def _height(self, data):
        kids = self._visible_children(data)
        own = self._nodes[id(data)].h + 10
        return max(own, sum(self._height(c) for c in kids)) if kids else own

    def relayout(self, fit=False):
        for it in list(self.scene().items()):
            if isinstance(it, QGraphicsPathItem):
                self.scene().removeItem(it)
        for n in self._nodes.values():
            n.setVisible(False)
        self._place(self.tree, 0, 0)
        self.scene().setSceneRect(self.scene().itemsBoundingRect().adjusted(-40, -40, 40, 40))
        if fit:
            self.fit()

    def _place(self, data, x, ycenter):
        n = self._nodes[id(data)]
        n.setVisible(True)
        n.setPos(x, ycenter)
        kids = self._visible_children(data)
        if not kids:
            return
        total = sum(self._height(c) for c in kids)
        y = ycenter - total / 2
        cx = x + n.w + (56 if n.depth == 0 else 40)
        for c in kids:
            hgt = self._height(c)
            cy = y + hgt / 2
            self._place(c, cx, cy)
            child = self._nodes[id(c)]
            path = QPainterPath(QPointF(x + n.w, ycenter))
            mx = (x + n.w + cx) / 2
            path.cubicTo(QPointF(mx, ycenter), QPointF(mx, cy), QPointF(cx, cy))
            edge = QGraphicsPathItem(path)
            col = QColor(child.color)
            col.setAlpha(170)
            edge.setPen(QPen(col, 1.6 if n.depth == 0 else 1.2))
            edge.setZValue(-1)
            self.scene().addItem(edge)
            if child.depth >= 2:  # 하위 항목 밑줄
                ul = QPainterPath(QPointF(cx, cy + child.h / 2))
                ul.lineTo(cx + child.w, cy + child.h / 2)
                u = QGraphicsPathItem(ul)
                u.setPen(QPen(col, 1.2))
                u.setZValue(-1)
                self.scene().addItem(u)
            y += hgt

    def fit(self):
        self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)
        if self.transform().m11() > 1.2:
            self.resetTransform()
            self.scale(1.2, 1.2)

    def zoom(self, f):
        self.scale(f, f)

    def wheelEvent(self, e):
        self.zoom(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)

    def set_all(self, collapsed):
        for n in self._nodes.values():
            if n.depth >= 1:
                n.collapsed = collapsed
        self.relayout(fit=True)
