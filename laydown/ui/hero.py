"""
The moving picture on the start page and at the beginning of the tour: eight pages, laid
out on two sheets, folded into a book that opens and turns.

It is painted from pictures of the sample's own pages, so it shows what Laydown really
does with them: the order on the sheets is the order of the imposition.
"""

import math
import os
import sys
import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF, QTransform
from PyQt6.QtWidgets import QSizePolicy, QWidget


PAGES = 8
_ASPECT = 210 / 148
_FRAME_MS = 16

#: What each side of the two sheets carries, left and right: a stapled booklet.
SIDES: Tuple[Tuple[int, int], ...] = ((8, 1), (2, 7), (6, 3), (4, 5))
#: What lies open as the book is leafed through. 0 is no page: outside of the cover.
OPENINGS: Tuple[Tuple[int, int], ...] = ((0, 1), (2, 3), (4, 5), (6, 7), (8, 0))

# The course of it, in seconds.
_READ, _LAY, _LOOK, _FOLD, _REST, _TURN, _STAY = 1.1, 1.0, 1.7, 0.9, 0.5, 0.7, 0.55
_BOOK_FROM = _READ + _LAY + _LOOK + _FOLD
LENGTH = _BOOK_FROM + _REST + 2 * (_TURN + _STAY)

_BOX_W, _BOX_H = 460.0, 236.0


def _pictures_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pictures")


def page_pictures() -> List[QPixmap]:
    """Pages 1 to 8, or nothing if the picture is missing."""
    strip = QPixmap(os.path.join(_pictures_dir(), "pages.png"))
    if strip.isNull():
        return []
    width = strip.width() // PAGES
    return [strip.copy(i * width, 0, width, strip.height()) for i in range(PAGES)]


def wants_motion() -> bool:
    """Whether the system allows animations. Some people get sick from them."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
        return bool(on.value)
    except Exception:
        return True


def ease(x: float) -> float:
    """Slow, fast, slow."""
    x = max(0.0, min(1.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _between(a: QRectF, b: QRectF, x: float) -> QRectF:
    return QRectF(a.x() + (b.x() - a.x()) * x, a.y() + (b.y() - a.y()) * x,
                  a.width() + (b.width() - a.width()) * x,
                  a.height() + (b.height() - a.height()) * x)


class Hero(QWidget):
    """Plays once when it appears, and again when clicked."""

    def __init__(self, height: int = 200, loop: bool = False, parent=None):
        super().__init__(parent)
        self._pages = page_pictures()
        self._loop = loop
        self._began: Optional[float] = None
        self.moment = LENGTH                     # what is on show, in seconds
        self._timer = QTimer(self)
        self._timer.setInterval(_FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    def sizeHint(self) -> QSize:
        return QSize(round(self.height() * _BOX_W / _BOX_H), self.height())

    # ── the clock ────────────────────────────────

    def play(self) -> None:
        if not self._pages or not wants_motion():
            self.moment = LENGTH
            self.update()
            return
        self._began = time.monotonic()
        self._timer.start()

    def is_playing(self) -> bool:
        return self._timer.isActive()

    def _tick(self) -> None:
        self.moment = time.monotonic() - (self._began or 0.0)
        if self.moment >= LENGTH + (1.6 if self._loop else 0.0):
            if self._loop:
                self._began = time.monotonic()
                self.moment = 0.0
            else:
                self.moment = LENGTH
                self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.is_playing():
            self.play()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def mousePressEvent(self, _event) -> None:
        self.play()

    # ── where things are ─────────────────────────

    @staticmethod
    def _in_order() -> List[QRectF]:
        """Two rows of four, as they come out of the file."""
        w, gap = 62.0, 12.0
        h = w * _ASPECT
        x0, y0 = (_BOX_W - 4 * w - 3 * gap) / 2, (_BOX_H - 2 * h - gap) / 2
        return [QRectF(x0 + (i % 4) * (w + gap), y0 + (i // 4) * (h + gap), w, h)
                for i in range(PAGES)]

    @staticmethod
    def _sheets() -> List[QRectF]:
        w, h, gap = 148.0, 103.0, 14.0
        x0, y0 = (_BOX_W - 2 * w - gap) / 2, (_BOX_H - 2 * h - gap) / 2
        return [QRectF(x0 + (i % 2) * (w + gap), y0 + (i // 2) * (h + gap), w, h)
                for i in range(4)]

    @classmethod
    def _on_sheets(cls) -> List[QRectF]:
        """Where each page goes: page number - 1 -> its place."""
        places = [QRectF()] * PAGES
        w = 60.0
        for sheet, pair in zip(cls._sheets(), SIDES):
            top = sheet.center().y() - w * _ASPECT / 2
            for side, page in enumerate(pair):
                places[page - 1] = QRectF(sheet.center().x() - w + side * w, top, w, w * _ASPECT)
        return places

    # ── painting ─────────────────────────────────

    def paintEvent(self, _event) -> None:
        if not self._pages:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scale = min(self.height() / _BOX_H, self.width() / _BOX_W)
        p.translate((self.width() - _BOX_W * scale) / 2, (self.height() - _BOX_H * scale) / 2)
        p.scale(scale, scale)
        now = max(0.0, self.moment)
        if now < _BOOK_FROM:
            self._paint_sheets(p, now)
        else:
            self._paint_book(p, now - _BOOK_FROM)

    def _page(self, p: QPainter, number: int, where: QRectF) -> None:
        p.drawPixmap(where, self._pages[number - 1], QRectF(self._pages[number - 1].rect()))

    @staticmethod
    def _shadow(p: QPainter, shape: QPolygonF, strength: float = 1.0) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        for grow, alpha in ((5, 16), (3, 26), (1, 44)):
            p.setBrush(QColor(0, 0, 0, round(alpha * strength)))
            box = shape.boundingRect().adjusted(-grow, -grow + 2, grow, grow + 2)
            p.drawRoundedRect(box, grow + 1, grow + 1)

    def _paint_sheets(self, p: QPainter, now: float) -> None:
        start, laid, sheets = self._in_order(), self._on_sheets(), self._sheets()
        lay = (now - _READ) / _LAY
        fold = ease((now - _READ - _LAY - _LOOK) / _FOLD)
        book = self._book_page(right=True)
        whole = QRectF(book.x() - book.width(), book.y(), 2 * book.width(), book.height())

        # The sheets gather in the middle, the outer one last, so it ends up on top.
        for index in reversed(range(4)):
            pair, sheet = SIDES[index], sheets[index]
            paper = ease(lay * 1.6)
            trimmed = QRectF(laid[pair[0] - 1]).united(laid[pair[1] - 1])
            if paper > 0:
                full = _between(sheet, trimmed, fold)     # its margins are cut away
                here = QRectF(full)
                target = QRectF(whole)
                here = _between(full, target, fold)
                p.setOpacity(paper)
                self._shadow(p, QPolygonF(here), 0.8)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#FFFFFF"))
                p.drawRect(here)
                if fold == 0:
                    self._crops(p, trimmed, paper)
                p.setOpacity(1.0)
            for side, page in enumerate(pair):
                delay = 0.35 * (page - 1) / PAGES
                moved = ease((lay - delay) / (1 - 0.35))
                there = QRectF(whole.x() + side * whole.width() / 2, whole.y(),
                               whole.width() / 2, whole.height())
                where = _between(_between(start[page - 1], laid[page - 1], moved), there, fold)
                if lay < 1:
                    self._shadow(p, QPolygonF(where), 1 - moved)
                self._page(p, page, where)

    @staticmethod
    def _crops(p: QPainter, trim: QRectF, strength: float) -> None:
        p.setPen(QPen(QColor(40, 40, 40, round(230 * strength)), 0.7))
        for x, dx in ((trim.left(), -1), (trim.right(), 1)):
            for y, dy in ((trim.top(), -1), (trim.bottom(), 1)):
                p.drawLine(QPointF(x + dx * 3, y), QPointF(x + dx * 9, y))
                p.drawLine(QPointF(x, y + dy * 2), QPointF(x, y + dy * 6.5))

    @staticmethod
    def _book_page(right: bool) -> QRectF:
        w = 140.0
        h = w * _ASPECT
        return QRectF(_BOX_W / 2 - (0 if right else w), (_BOX_H - h) / 2, w, h)

    def _paint_book(self, p: QPainter, now: float) -> None:
        """First the outside of it, back and front. Then it opens, twice."""
        now -= _REST
        # The outside is what the folding ends with: back cover left, front cover right.
        if now <= 0:
            self._paint_opening(p, 8, 1)
            return
        step = _TURN + _STAY
        turn = min(int(now // step), 1)
        along = ease((now - turn * step) / _TURN)
        before = (8, 1) if turn == 0 else (2, 3)
        after = (2, 3) if turn == 0 else (4, 5)
        if along >= 1:
            self._paint_opening(p, *after)
            return
        # The right-hand leaf turns over to the left: its front, then its back.
        self._paint_opening(p, before[0], after[1])
        angle = along * math.pi
        showing = before[1] if along < 0.5 else after[0]
        self._paint_leaf(p, showing, angle)

    def _paint_opening(self, p: QPainter, left: int, right: int) -> None:
        both = self._book_page(False).united(self._book_page(True))
        self._shadow(p, QPolygonF(both), 1.4)
        self._page(p, left, self._book_page(False))
        self._page(p, right, self._book_page(True))
        self._spine(p, both)

    @staticmethod
    def _spine(p: QPainter, both: QRectF) -> None:
        middle = both.center().x()
        p.setPen(Qt.PenStyle.NoPen)
        for reach, alpha in ((12, 10), (7, 16), (3, 30), (1, 50)):
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRect(QRectF(middle - reach, both.y(), 2 * reach, both.height()))

    def _paint_leaf(self, p: QPainter, page: int, angle: float) -> None:
        """A leaf standing up from the spine at *angle*: 0 lies right, pi lies left."""
        flat = self._book_page(True)
        reach = flat.width() * math.cos(angle)
        near = 1 + 0.10 * math.sin(angle)        # the edge that comes towards the reader
        x, middle, half = flat.x(), flat.center().y(), flat.height() / 2
        edge = x + reach * near
        spine = [QPointF(x, middle - half), QPointF(x, middle + half)]
        outer = [QPointF(edge, middle - half * near), QPointF(edge, middle + half * near)]
        # Corners in the order of the picture: top left, top right, bottom right, bottom left.
        quad = ([spine[0], outer[0], outer[1], spine[1]] if reach >= 0
                else [outer[0], spine[0], spine[1], outer[1]])
        picture = self._pages[page - 1]
        w, h = picture.width(), picture.height()
        source = QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w, h), QPointF(0, h)])
        transform = QTransform()
        if not QTransform.quadToQuad(source, QPolygonF(quad), transform):
            return                               # exactly on edge: nothing to see
        p.save()
        p.setTransform(transform, True)
        p.drawPixmap(0, 0, picture)
        p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, round(70 * math.sin(angle))))
        p.drawPolygon(QPolygonF(quad))
