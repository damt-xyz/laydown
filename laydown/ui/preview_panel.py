"""
The sheet canvas.

It holds no document and does no rendering: it knows how many sides the job has and how
big they are, works out which are on screen, asks the preview service for those, and
paints what comes back. A two-thousand-page book therefore opens as fast as a flyer and
costs the same memory.

Everything drawn *over* the sheets — cut lines, page numbers, page tops — is painted
here at screen resolution from the placement the engine reports with each picture, so
switching an overlay on or off is a repaint, not a render.
"""

import math
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap,
)
from PyQt6.QtWidgets import QAbstractScrollArea, QToolTip

from laydown.engine.data_model import Project
from laydown.engine.impose import ImposeResult, PlacedPage
from laydown.engine.service import PlanInfo, Request, SheetImage
from laydown.engine.utils import Unit, pt_to_mm
from laydown.i18n import number as written, tr
from laydown.ui import theme as t
from laydown.ui.language import families
from laydown.ui.render_client import RenderClient

#: Pictures kept for scrolling back, across the whole job.
IMAGE_BUDGET_BYTES = 256 * 1024 * 1024

#: A sheet is drawn whole up to this many pixels. Zoomed in further, only the part on
#: screen is drawn at full sharpness, over the whole sheet at this size.
MAX_SHEET_PIXELS = 9_000_000

ZOOM_MIN, ZOOM_MAX = 0.04, 32.0   # screen pixels per point
_ZOOM_STEP = 1.25

_MARGIN = 24
_GAP = 24
_LABEL_H = 28

_PAPER = QColor("#FFFFFF")
_MAGENTA = QColor(t.OVERLAY)


def overlay_cells(result: ImposeResult, side: int) -> List[PlacedPage]:
    """What the overlays outline on one side: the trims the engine actually placed."""
    return list(result.placed[side]) if side < len(result.placed) else []


class _Picture:
    """A sheet (or a clip of one) as it was last drawn."""
    __slots__ = ("pixmap", "scale", "clip", "generation", "bytes")

    def __init__(self, image: SheetImage, generation: int):
        picture = QImage(image.samples, image.width, image.height, image.stride,
                         QImage.Format.Format_RGB888)
        self.pixmap = QPixmap.fromImage(picture)
        self.scale = image.request.scale
        self.clip = image.request.clip
        self.generation = generation
        self.bytes = image.width * image.height * 4


class SheetCanvas(QAbstractScrollArea):
    """Scrollable, zoomable view of every side of the job."""

    open_requested = pyqtSignal()            # the empty canvas was double-clicked
    view_changed = pyqtSignal()              # zoom, scroll position or number of sides
    plan_changed = pyqtSignal(object)        # PlanInfo, or None
    findings_changed = pyqtSignal(object, bool)
    load_failed = pyqtSignal(str, object)

    def __init__(self, parent=None, client: Optional[RenderClient] = None):
        super().__init__(parent)
        self.client = client or RenderClient(self)
        self.client.planned.connect(self._on_planned)
        self.client.failed.connect(self._on_failed)
        self.client.image.connect(self._on_image)
        self.client.sheet_failed.connect(self._on_sheet_failed)
        self.client.findings.connect(self._on_findings)

        self._project: Optional[Project] = None
        self._plan: Optional[PlanInfo] = None
        self._generation = 0
        self._message = ""
        self._pictures: Dict[int, _Picture] = {}
        self._details: Dict[int, _Picture] = {}      # sharp clips, when zoomed far in
        self._placed: Dict[int, Tuple[PlacedPage, ...]] = {}
        self._broken: Dict[int, str] = {}

        self._columns = 2
        self._zoom = 1.0
        self._fit: Optional[str] = "width"           # "width", "page" or None
        self._drag: Optional[Tuple[QPoint, int, int]] = None
        self.unit = Unit.MM

        self._show_tops = False
        self._show_numbers = True
        self._show_frames = True
        self._show_previews = True

        self._submit = self._timer(40, self._submit_project)
        self._ask = self._timer(12, self._ask_for_pictures)

        self.setFrameShape(self.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.verticalScrollBar().setSingleStep(48)
        self.horizontalScrollBar().setSingleStep(48)

    def _timer(self, ms: int, slot) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(ms)
        timer.timeout.connect(slot)
        return timer

    # ── what to show ─────────────────────────────

    def update_project(self, project: Project) -> None:
        """New settings. Coalesced, so dragging a value does not queue up work."""
        self._project = project
        if not self._submit.isActive():
            self._submit.start()

    def _submit_project(self) -> None:
        if self._project is not None and self._project.source_pdf_path:
            self._broken.clear()  # new settings, another chance
            self._generation = self.client.submit(self._project)

    def clear_all(self) -> None:
        self._submit.stop()
        self._ask.stop()
        self.client.forget()
        self._generation = self.client.generation
        self._project = self._plan = None
        self._message = ""
        for store in (self._pictures, self._details, self._placed, self._broken):
            store.clear()
        self._relayout()
        self.plan_changed.emit(None)

    def cleanup(self) -> None:
        self._submit.stop()
        self._ask.stop()
        self.client.stop()

    def set_overlays(self, show_tops, show_numbers, show_frames, show_previews) -> None:
        self._show_tops, self._show_numbers = show_tops, show_numbers
        self._show_frames, self._show_previews = show_frames, show_previews
        self.viewport().update()

    @property
    def plan(self) -> Optional[PlanInfo]:
        return self._plan

    # ── answers from the service ─────────────────

    def _on_planned(self, generation: int, plan: PlanInfo) -> None:
        if generation != self._generation:
            return
        # The same generation is planned twice if the service had to be restarted. What
        # is known to be broken stays that way, or it would be waited for ever after.
        old, self._plan, self._message = self._plan, plan, ""
        self._details.clear()
        if old is None or (old.width, old.height) != (plan.width, plan.height):
            # Another sheet size: the old pictures would only be stretched.
            self._pictures.clear()
            self._placed.clear()
        else:
            # Same paper: keep the old pictures up until the new ones land. No flicker.
            for store in (self._pictures, self._placed):
                for index in [i for i in store if i >= plan.sides]:
                    del store[index]
        self._relayout()
        if old is None:
            self.verticalScrollBar().setValue(0)
        self.plan_changed.emit(plan)
        self._ask_for_pictures()

    def _on_failed(self, generation: int, message: str, problem) -> None:
        if generation != self._generation:
            return
        self._plan = None
        self._message = message
        self._pictures.clear()
        self._details.clear()
        self._placed.clear()
        self._relayout()
        self.plan_changed.emit(None)
        self.load_failed.emit(message, problem)

    def _on_image(self, generation: int, image: SheetImage) -> None:
        if generation != self._generation or self._plan is None:
            return
        index = image.request.index
        store = self._details if image.request.clip else self._pictures
        store[index] = _Picture(image, generation)
        self._placed[index] = image.placed
        self._broken.pop(index, None)
        self._evict()
        self.viewport().update(self._sheet_rect(index).adjusted(-4, -4, 4, 4).toAlignedRect())

    def _on_sheet_failed(self, generation: int, index: int, message: str) -> None:
        if generation == self._generation:
            self._broken[index] = message
            self.viewport().update()

    def _on_findings(self, generation: int, findings, complete: bool) -> None:
        if generation == self._generation:
            self.findings_changed.emit(findings, complete)

    def _evict(self) -> None:
        """Forget the pictures furthest from the screen once the budget is spent."""
        total = sum(p.bytes for p in self._pictures.values())
        if total <= IMAGE_BUDGET_BYTES:
            return
        visible = self._visible()
        middle = visible[len(visible) // 2] if visible else 0
        for index in sorted(self._pictures, key=lambda i: -abs(i - middle)):
            if total <= IMAGE_BUDGET_BYTES or index in visible:
                break
            total -= self._pictures.pop(index).bytes
            self._placed.pop(index, None)

    # ── geometry ─────────────────────────────────
    #
    # Every side has the same size, so the position of any of them is arithmetic. That is
    # what keeps scrolling independent of how long the job is.

    def _cols(self) -> int:
        return min(self._columns, self._plan.sides) if self._plan else self._columns

    def _rows(self) -> int:
        return -(-self._plan.sides // self._cols()) if self._plan else 0

    def _content_size(self) -> Tuple[float, float]:
        if self._plan is None:
            return 0.0, 0.0
        w, h = self._plan.width * self._zoom, self._plan.height * self._zoom
        cols, rows = self._cols(), self._rows()
        return (2 * _MARGIN + cols * w + (cols - 1) * _GAP,
                _MARGIN + rows * (h + _LABEL_H) + (rows - 1) * (_GAP - 8) + 8)

    def _origin(self) -> Tuple[float, float]:
        """Top left of the content in viewport coordinates, centred when it is smaller."""
        cw, ch = self._content_size()
        vw, vh = self.viewport().width(), self.viewport().height()
        x = (vw - cw) / 2 if cw < vw else -self.horizontalScrollBar().value()
        y = (vh - ch) / 2 if ch < vh else -self.verticalScrollBar().value()
        return x, y

    def _row_pitch(self) -> float:
        return self._plan.height * self._zoom + _LABEL_H + _GAP - 8

    def _sheet_rect(self, index: int) -> QRectF:
        """A side in viewport coordinates, on whole device pixels so it draws crisp."""
        x, y = self._origin()
        w, h = self._plan.width * self._zoom, self._plan.height * self._zoom
        row, col = divmod(index, self._cols())
        dpr = self.devicePixelRatioF()
        left = round((x + _MARGIN + col * (w + _GAP)) * dpr) / dpr
        top = round((y + _MARGIN + row * self._row_pitch()) * dpr) / dpr
        return QRectF(left, top, w, h)

    def _visible(self) -> List[int]:
        """Sides at least partly on screen."""
        if self._plan is None:
            return []
        _, y = self._origin()
        pitch = self._row_pitch()
        first = max(0, int((-y - _MARGIN) // pitch))
        last = min(self._rows() - 1, int((-y + self.viewport().height() - _MARGIN) // pitch))
        cols = self._cols()
        return [i for i in range(first * cols, (last + 1) * cols) if i < self._plan.sides]

    def current_side(self) -> int:
        """The side the reader is looking at: the first whose middle is on screen."""
        for index in self._visible():
            if self._sheet_rect(index).center().y() >= 0:
                return index
        return 0

    def _relayout(self) -> None:
        self._apply_fit()
        cw, ch = self._content_size()
        view = self.viewport().size()
        for bar, content, visible in ((self.horizontalScrollBar(), cw, view.width()),
                                      (self.verticalScrollBar(), ch, view.height())):
            bar.setRange(0, max(0, math.ceil(content - visible)))
            bar.setPageStep(visible)
        self.viewport().update()
        self.view_changed.emit()
        if self._plan is not None and not self._ask.isActive():
            self._ask.start()

    # ── asking for pictures ──────────────────────

    def _wanted_scale(self) -> float:
        return self._zoom * self.devicePixelRatioF()

    def _sheet_scale(self) -> float:
        """What whole sheets are drawn at: the screen's scale, up to a sensible size."""
        area = self._plan.width * self._plan.height
        return min(self._wanted_scale(), math.sqrt(MAX_SHEET_PIXELS / area))

    def _requests(self) -> List[Request]:
        """What is missing, most urgent first."""
        scale = self._sheet_scale()
        middle = QPointF(self.viewport().rect().center())
        visible = sorted(self._visible(), key=lambda i: (
            self._sheet_rect(i).center() - middle).manhattanLength())

        def missing(index: int) -> bool:
            have = self._pictures.get(index)
            return index not in self._broken and (
                have is None or have.generation != self._generation
                or abs(have.scale - scale) > scale * 0.002)

        wanted = [Request(i, scale) for i in visible if missing(i)]
        if self._wanted_scale() > scale * 1.02:
            wanted += [r for r in map(self._detail_request, visible) if r is not None]
        if visible:
            # One screenful either way, so ordinary scrolling never shows blank paper.
            reach = max(len(visible), self._cols())
            near = [i for step in range(1, reach + 1)
                    for i in (max(visible) + step, min(visible) - step)
                    if 0 <= i < self._plan.sides]
            affordable = int(IMAGE_BUDGET_BYTES * 0.6 / max(
                1.0, self._plan.width * self._plan.height * scale * scale * 4))
            wanted += [Request(i, scale) for i in near[:max(0, affordable - len(visible))]
                       if missing(i)]
        return wanted

    def _detail_request(self, index: int) -> Optional[Request]:
        """The part of a side that is on screen, at full sharpness."""
        rect = self._sheet_rect(index)
        shown = rect.intersected(QRectF(self.viewport().rect()))
        if shown.isEmpty():
            return None
        have = self._details.get(index)
        scale = self._wanted_scale()

        def on_sheet(r: QRectF) -> QRectF:
            return QRectF((r.x() - rect.x()) / self._zoom, (r.y() - rect.y()) / self._zoom,
                          r.width() / self._zoom, r.height() / self._zoom)

        area = on_sheet(shown)
        if have is not None and have.generation == self._generation and abs(
                have.scale - scale) < scale * 0.002:
            x0, y0, x1, y1 = have.clip
            if QRectF(x0, y0, x1 - x0, y1 - y0).adjusted(-.5, -.5, .5, .5).contains(area):
                return None
        spare = 0.2  # a little more than the screen, so small moves need nothing new
        area = area.adjusted(-area.width() * spare, -area.height() * spare,
                             area.width() * spare, area.height() * spare).intersected(
            QRectF(0, 0, self._plan.width, self._plan.height))
        # Whole pixels, or the clip would sit a fraction off the sheet beneath it.
        clip = (math.floor(area.left() * scale) / scale, math.floor(area.top() * scale) / scale,
                math.ceil(area.right() * scale) / scale, math.ceil(area.bottom() * scale) / scale)
        return Request(index, scale, clip)

    def _ask_for_pictures(self) -> None:
        if self._plan is None or self.client.generation != self._generation:
            return
        self._ask.stop()
        for index in [i for i in self._details if i not in self._visible()]:
            del self._details[index]
        self.client.want(self._requests())

    # ── zoom and scroll ──────────────────────────

    def set_columns(self, n: int) -> None:
        side = self.current_side()
        self._columns = n
        self._relayout()
        self.go_to_side(side)

    def _apply_fit(self) -> None:
        """Keep a fitted view fitted when the window or the sheet changes size."""
        if self._plan is None or self._fit is None:
            return
        cols = self._cols()
        # The scroll bar's width is always reserved: letting it decide the fit makes the
        # view flip back and forth between fitting with it and without it.
        view = self.maximumViewportSize()
        bar = self.verticalScrollBar().sizeHint().width()
        across = (view.width() - bar - 2 * _MARGIN - (cols - 1) * _GAP) / cols / self._plan.width
        zoom = across
        if self._fit == "page":
            down = (view.height() - 2 * _MARGIN - _LABEL_H + 8) / self._plan.height
            zoom = min(across, down)
        self._zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))

    def _zoom_to(self, zoom: float, anchor: Optional[QPointF] = None) -> None:
        """Zoom, keeping whatever is under *anchor* (the middle by default) in place."""
        if self._plan is None:
            return
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        anchor = anchor or QPointF(self.viewport().rect().center())
        visible = self._visible()
        index = min(visible, default=0, key=lambda i: (
            self._sheet_rect(i).center() - anchor).manhattanLength())
        rect = self._sheet_rect(index)
        spot = QPointF((anchor.x() - rect.x()) / self._zoom, (anchor.y() - rect.y()) / self._zoom)

        self._fit = None
        self._zoom = zoom
        self._ask.stop()
        self._relayout()
        rect = self._sheet_rect(index)
        self._scroll_by(rect.x() + spot.x() * zoom - anchor.x(),
                        rect.y() + spot.y() * zoom - anchor.y())
        self._ask.start(90)  # let a wheel gesture finish; the old picture stretches meanwhile

    def _scroll_by(self, dx: float, dy: float) -> None:
        for bar, delta in ((self.horizontalScrollBar(), dx), (self.verticalScrollBar(), dy)):
            bar.setValue(bar.value() + round(delta))

    def zoom_in(self) -> None:
        self._zoom_to(self._zoom * _ZOOM_STEP)

    def zoom_out(self) -> None:
        self._zoom_to(self._zoom / _ZOOM_STEP)

    def fit_width(self) -> None:
        self._refit("width")

    def fit_page(self) -> None:
        self._refit("page")

    def _refit(self, how: str) -> None:
        side = self.current_side()
        self._fit = how
        self._relayout()
        self.go_to_side(side)

    def _actual_zoom(self) -> float:
        screen = self.screen()
        return (screen.logicalDotsPerInch() if screen else 96.0) / 72.0

    def actual_size(self) -> None:
        self._zoom_to(self._actual_zoom())

    def get_zoom_percent(self) -> int:
        """Of actual size: 100 means a printed centimetre is a centimetre on screen."""
        return round(self._zoom / self._actual_zoom() * 100)

    def go_to_side(self, index: int) -> None:
        if self._plan is None:
            return
        index = max(0, min(self._plan.sides - 1, index))
        row = index // self._cols()
        self.verticalScrollBar().setValue(round(row * self._row_pitch()))

    def look_at(self, index: int, x: float, y: float, span: float) -> bool:
        """
        Bring a spot of a side to the middle. *x* and *y* go from 0 to 1 across the sheet;
        *span* is how much of its width to show. False if there is nothing to show yet.
        """
        if self._plan is None:
            return False
        self.go_to_side(min(index, self._plan.sides - 1))
        rect = self._sheet_rect(min(index, self._plan.sides - 1))
        spot = QPointF(rect.x() + x * rect.width(), rect.y() + y * rect.height())
        middle = QPointF(self.viewport().rect().center())
        self._scroll_by(spot.x() - middle.x(), spot.y() - middle.y())
        rect = self._sheet_rect(min(index, self._plan.sides - 1))
        spot = QPointF(rect.x() + x * rect.width(), rect.y() + y * rect.height())
        self._zoom_to(self.viewport().width() / (span * self._plan.width), spot)
        rect = self._sheet_rect(min(index, self._plan.sides - 1))
        self._scroll_by(rect.x() + x * rect.width() - middle.x(),
                        rect.y() + y * rect.height() - middle.y())
        return True

    def look_at_corner(self, span: float) -> bool:
        """The top left corner of the first page, where cuts, bleed and marks meet."""
        placed = self._placed.get(0)
        if self._plan is None or not placed or self._generation != self.client.generation:
            return False
        first = min(placed, key=lambda page: (page.trim.y0, page.trim.x0)).trim
        return self.look_at(0, first.x0 / self._plan.width, first.y0 / self._plan.height, span)

    # ── painting ─────────────────────────────────

    def paintEvent(self, _event) -> None:
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), QColor(t.BG))
        if self._plan is None:
            self._paint_message(painter)
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index in self._visible():
            self._paint_sheet(painter, index)

    def _paint_message(self, painter: QPainter) -> None:
        text = self._message or (tr("Reading the file…") if self._project is not None else "")
        painter.setPen(QColor(t.DESTRUCTIVE if self._message else t.FG_MUTED))
        painter.setFont(_font(t.TEXT_MD))
        area = self.viewport().rect().adjusted(80, 0, -80, 0)
        painter.drawText(
            area, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)

    def _paint_sheet(self, painter: QPainter, index: int) -> None:
        rect = self._sheet_rect(index)
        painter.setPen(Qt.PenStyle.NoPen)
        for spread, alpha in ((6, 18), (3, 34), (1, 60)):
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(rect.adjusted(-spread, -spread + 1, spread, spread + 1),
                                    spread, spread)
        painter.fillRect(rect, _PAPER)

        painter.save()
        painter.setClipRect(rect)
        for picture in (self._pictures.get(index), self._details.get(index)):
            if picture is not None:
                self._paint_picture(painter, rect, picture)
        broken = self._broken.get(index)
        if broken:
            painter.setPen(QColor(t.DESTRUCTIVE))
            painter.setFont(_font(t.TEXT_SM))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, broken)
        for page in self._placed.get(index, ()):
            self._paint_overlays(painter, rect, page)
        painter.restore()

        number, side = self._plan.labels[index]
        label = tr("Sheet {number}", number=number) + (
            f"  ·  {tr(side, 'side of the sheet')}" if side else "")
        painter.setPen(QColor(t.FG_FAINT))
        painter.setFont(_font(t.TEXT_2XS))
        painter.drawText(QRectF(rect.x(), rect.bottom(), rect.width(), _LABEL_H),
                         Qt.AlignmentFlag.AlignCenter, label)

    def _paint_picture(self, painter: QPainter, rect: QRectF, picture: _Picture) -> None:
        pixmap, exact = picture.pixmap, self._wanted_scale()
        x, y = (picture.clip[0], picture.clip[1]) if picture.clip else (0.0, 0.0)
        at = QPointF(rect.x() + x * self._zoom, rect.y() + y * self._zoom)
        if abs(picture.scale - exact) <= exact * 0.002:
            # One picture pixel per screen pixel: no resampling, no softness.
            dpr = self.devicePixelRatioF()
            pixmap.setDevicePixelRatio(dpr)
            painter.drawPixmap(QPointF(round(at.x() * dpr) / dpr, round(at.y() * dpr) / dpr),
                               pixmap)
            return
        pixmap.setDevicePixelRatio(1.0)
        size = self._zoom / picture.scale
        painter.drawPixmap(
            QRectF(at.x(), at.y(), pixmap.width() * size, pixmap.height() * size),
            pixmap, QRectF(pixmap.rect()))

    def _paint_overlays(self, painter: QPainter, sheet: QRectF, page: PlacedPage) -> None:
        z = self._zoom
        trim = QRectF(sheet.x() + page.trim.x0 * z, sheet.y() + page.trim.y0 * z,
                      page.trim.width * z, page.trim.height * z)
        if not self._show_previews:
            painter.fillRect(trim, QColor("#F1F1F1"))
        if self._show_frames:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_MAGENTA, 1.0))
            painter.drawRect(trim)
        if self._show_tops:
            self._paint_top(painter, trim, page.rotate)
        if self._show_numbers:
            self._paint_number(painter, trim, str(page.page_number))

    @staticmethod
    def _paint_top(painter: QPainter, trim: QRectF, rotate: int) -> None:
        """A bar along the page's own top edge and an arrow pointing at it."""
        corners = {0: (trim.topLeft(), trim.topRight(), QPointF(0, 1)),
                   90: (trim.bottomLeft(), trim.topLeft(), QPointF(1, 0)),
                   180: (trim.bottomRight(), trim.bottomLeft(), QPointF(0, -1)),
                   270: (trim.topRight(), trim.bottomRight(), QPointF(-1, 0))}
        a, b, inward = corners.get(rotate % 360, corners[0])
        middle = (a + b) / 2
        size = max(5.0, min(14.0, min(trim.width(), trim.height()) * 0.06))
        along = (b - a) / max(1.0, math.hypot(b.x() - a.x(), b.y() - a.y()))
        painter.setPen(QPen(_MAGENTA, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawLine(a + inward * 1.5, b + inward * 1.5)
        arrow = QPainterPath(middle + inward * 5)
        arrow.lineTo(middle + inward * (5 + size) + along * size * 0.7)
        arrow.lineTo(middle + inward * (5 + size) - along * size * 0.7)
        arrow.closeSubpath()
        painter.fillPath(arrow, _MAGENTA)

    @staticmethod
    def _paint_number(painter: QPainter, trim: QRectF, text: str) -> None:
        """
        The source page's number on a badge in the middle of the page.

        Centred by the ink of the digits, not by the font's line box, which sits them
        visibly high; and small enough to leave the page readable.
        """
        size = max(9.0, min(26.0, min(trim.width(), trim.height()) * 0.12))
        if min(trim.width(), trim.height()) < 16:
            return
        font = _font(size, QFont.Weight.DemiBold)
        ink = QPainterPath()
        ink.addText(0, 0, font, text)
        bounds = ink.boundingRect()
        height = size * 1.75
        width = max(height, bounds.width() + size * 1.1)
        centre = trim.center()
        badge = QRectF(centre.x() - width / 2, centre.y() - height / 2, width, height)
        painter.setPen(QPen(QColor(255, 255, 255, 215), 1.5))
        painter.setBrush(_MAGENTA)
        painter.drawRoundedRect(badge, height / 2, height / 2)
        painter.fillPath(ink.translated(centre - bounds.center()), QColor("#FFFFFF"))

    # ── input ────────────────────────────────────

    def scrollContentsBy(self, _dx: int, _dy: int) -> None:
        self.viewport().update()
        self.view_changed.emit()
        if self._plan is not None and not self._ask.isActive():
            self._ask.start(12)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        side = self.current_side() if self._fit else None
        self._relayout()
        if side:
            self.go_to_side(side)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self._relayout()  # moved to a screen with another scale: draw again for it
        return super().event(event)

    def viewportEvent(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            text = self._describe(QPointF(event.pos()))
            if text:
                QToolTip.showText(event.globalPos(), text, self.viewport())
            else:
                QToolTip.hideText()
            return True
        return super().viewportEvent(event)

    def page_at(self, point: QPointF) -> Optional[PlacedPage]:
        for index in self._visible():
            rect = self._sheet_rect(index)
            if rect.contains(point):
                x, y = ((point.x() - rect.x()) / self._zoom, (point.y() - rect.y()) / self._zoom)
                for page in self._placed.get(index, ()):
                    if page.trim.x0 <= x <= page.trim.x1 and page.trim.y0 <= y <= page.trim.y1:
                        return page
        return None

    def _describe(self, point: QPointF) -> str:
        page = self.page_at(point)
        if page is None:
            return ""
        w, h = page.trim.width, page.trim.height
        if page.rotate % 180:
            w, h = h, w
        size = " × ".join(
            written(self.unit.from_mm(pt_to_mm(v)), max(0, self.unit.decimals - 1))
            for v in (w, h))
        lines = [tr("Page {number}", number=page.page_number),
                 tr("{size}, {percent}% of original size",
                    size=f"{size} {self.unit.value}", percent=written(page.scale * 100))]
        if page.rotate:
            lines.append(tr("Upside down") if page.rotate == 180 else tr("On its side"))
        return "\n".join(lines)

    def wheelEvent(self, event) -> None:
        modifiers = event.modifiers()
        delta = event.angleDelta()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            steps = (delta.y() or delta.x()) / 120
            self._zoom_to(self._zoom * _ZOOM_STEP ** steps, event.position())
        elif modifiers & Qt.KeyboardModifier.ShiftModifier:
            self._scroll_by(-(delta.y() or delta.x()), 0)
        elif not event.pixelDelta().isNull():
            self._scroll_by(-event.pixelDelta().x(), -event.pixelDelta().y())
        else:
            self._scroll_by(-delta.x(), -delta.y())
        event.accept()

    def mousePressEvent(self, event) -> None:
        middle = event.button() == Qt.MouseButton.MiddleButton
        if self._plan is not None and (middle or event.button() == Qt.MouseButton.LeftButton):
            self._drag = (event.globalPosition().toPoint(), self.horizontalScrollBar().value(),
                          self.verticalScrollBar().value())
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            start, h, v = self._drag
            moved = event.globalPosition().toPoint() - start
            self.horizontalScrollBar().setValue(h - moved.x())
            self.verticalScrollBar().setValue(v - moved.y())

    def mouseReleaseEvent(self, _event) -> None:
        self._drag = None
        self.viewport().unsetCursor()

    def mouseDoubleClickEvent(self, event) -> None:
        if self._plan is None:
            self.open_requested.emit()
            return
        # In to the page under the pointer; again to see the whole sheet.
        if self._fit is None and self._zoom > self._actual_zoom() * 1.4:
            self.fit_page()
        else:
            self._zoom_to(max(self._zoom * 2, self._actual_zoom() * 1.5), event.position())

    def keyPressEvent(self, event) -> None:
        page = self.viewport().height() * 0.9
        moves = {
            Qt.Key.Key_PageDown: (0, page), Qt.Key.Key_Space: (0, page),
            Qt.Key.Key_PageUp: (0, -page), Qt.Key.Key_Down: (0, 60), Qt.Key.Key_Up: (0, -60),
            Qt.Key.Key_Left: (-60, 0), Qt.Key.Key_Right: (60, 0),
            Qt.Key.Key_Home: (0, -1e9), Qt.Key.Key_End: (0, 1e9),
        }
        move = moves.get(event.key())
        if move is None or event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            super().keyPressEvent(event)
            return
        limit = self.verticalScrollBar().maximum()
        self._scroll_by(move[0], max(-limit, min(limit, move[1])))


def _font(pixels: float, weight=QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setFamilies(families())
    font.setPixelSize(max(1, round(pixels)))
    font.setWeight(weight)
    return font
