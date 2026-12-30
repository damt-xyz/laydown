"""
What people see before there is anything to impose: the start page, and the guide.

The start page fills the canvas while no file is open. The guide is the short tour shown
on the very first start and from the Help menu afterwards: one window, five steps.
"""

import os
from typing import Callable, Optional, Sequence

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)

from laydown.ui import theme as t
from laydown.ui.components import Elided
from laydown.ui.icons import lucide

_RECENT_SHOWN = 5


# ── small drawings ───────────────────────────────────

class Sketch(QWidget):
    """A line drawing in the app's own colours. *paint* gets the painter and a 300x150 box."""

    def __init__(self, paint: Callable[[QPainter], None], height: int = 150, parent=None):
        super().__init__(parent)
        self._paint = paint
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = self.height() / 150
        p.translate((self.width() - 300 * scale) / 2, 0)
        p.scale(scale, scale)
        self._paint(p)


def _page(p: QPainter, x: float, y: float, w: float, h: float, label: str = "",
          fill: str = "#F3EEE6", ink: str = "#8A8378") -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill))
    p.drawRect(QRectF(x, y, w, h))
    if label:
        font = p.font()
        font.setPixelSize(round(min(w, h) * 0.42))
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(ink))
        p.drawText(QRectF(x, y, w, h), Qt.AlignmentFlag.AlignCenter, label)


def _sheet(p: QPainter, x: float, y: float, w: float, h: float) -> None:
    p.setPen(QPen(QColor(t.FG_FAINT), 1))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRect(QRectF(x, y, w, h))


def _arrow(p: QPainter, x0: float, x1: float, y: float) -> None:
    p.setPen(QPen(QColor(t.ACCENT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x0, y), QPointF(x1, y))
    p.drawPolyline(QPolygonF([QPointF(x1 - 6, y - 6), QPointF(x1, y), QPointF(x1 - 6, y + 6)]))


def draw_pages_to_sheet(p: QPainter) -> None:
    for i, label in enumerate("1234"):
        p.save()
        p.translate(34 + i * 11, 40 + i * 7)
        p.setPen(QPen(QColor(t.BG), 1.5))
        _page(p, 0, 0, 38, 54, label)
        p.setPen(QPen(QColor(t.SURFACE), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(0, 0, 38, 54))
        p.restore()
    _arrow(p, 126, 156, 75)
    _sheet(p, 176, 36, 108, 78)
    for i, label in enumerate("41"):
        _page(p, 184 + i * 47, 43, 45, 64, label, "#F6E3CD" if i else "#F3EEE6", t.ACCENT)


def draw_open(p: QPainter) -> None:
    p.setPen(QPen(QColor(t.FG_FAINT), 1.6, Qt.PenStyle.DashLine))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(62, 18, 176, 114), 8, 8)
    _page(p, 126, 54, 48, 66, "PDF", "#F3EEE6", t.ACCENT)
    p.setPen(QPen(QColor(t.ACCENT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(150, 29), QPointF(150, 45))
    p.drawPolyline(QPolygonF([QPointF(144, 39), QPointF(150, 45), QPointF(156, 39)]))


def draw_layouts(p: QPainter) -> None:
    _sheet(p, 24, 30, 112, 80)
    for i, label in enumerate("1234"):
        _page(p, 30 + (i % 2) * 51, 35 + (i // 2) * 36, 49, 34, label)
    # A folded booklet, standing open.
    spine, top, bottom = 216.0, 30.0, 112.0
    for inset, fill in ((0, "#E8D9C4"), (5, "#F3EEE6")):
        p.setPen(QPen(QColor(t.FG_FAINT), 1))
        p.setBrush(QColor(fill))
        for side in (-1, 1):
            p.drawPolygon(QPolygonF([
                QPointF(spine, top + 10 + inset * .3), QPointF(spine + side * (56 - inset), top + inset),
                QPointF(spine + side * (56 - inset), bottom - 10 + inset * .3),
                QPointF(spine, bottom + inset * .3)]))
    font = p.font()
    font.setPixelSize(11)
    font.setBold(False)
    p.setFont(font)
    p.setPen(QColor(t.FG_MUTED))
    p.drawText(QRectF(24, 118, 112, 18), Qt.AlignmentFlag.AlignCenter, "N-Up")
    p.drawText(QRectF(160, 118, 112, 18), Qt.AlignmentFlag.AlignCenter, "Booklet")


def draw_preview(p: QPainter) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(t.RAISED))
    p.drawRoundedRect(QRectF(54, 12, 192, 22), 4, 4)
    p.setBrush(QColor(t.ACCENT))
    p.drawEllipse(QPointF(68, 23), 4, 4)
    p.setBrush(QColor(t.FG_FAINT))
    p.drawRoundedRect(QRectF(80, 20.5, 120, 5), 2.5, 2.5)
    _sheet(p, 84, 46, 132, 92)
    p.setPen(QPen(QColor(t.OVERLAY), 1.2))
    p.setBrush(QColor("#F3EEE6"))
    for i in range(2):
        rect = QRectF(94 + i * 57, 54, 55, 76)
        p.setPen(QPen(QColor(t.OVERLAY), 1.2))
        p.setBrush(QColor("#F3EEE6"))
        p.drawRect(rect)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.OVERLAY))
        p.drawEllipse(rect.center(), 9, 9)
        font = p.font()
        font.setPixelSize(10)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "81"[i])


def draw_generate(p: QPainter) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(t.ACCENT))
    p.drawRoundedRect(QRectF(30, 58, 104, 34), 6, 6)
    font = p.font()
    font.setPixelSize(12)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor(t.ACCENT_FG))
    p.drawText(QRectF(30, 58, 104, 34), Qt.AlignmentFlag.AlignCenter, "Generate PDF")
    _arrow(p, 148, 172, 75)
    for i in (2, 1, 0):
        _sheet(p, 188 + i * 6, 34 + (2 - i) * 6, 84, 62)
    for i in range(2):
        _page(p, 194 + i * 37, 51, 35, 50)


# ── the start page ───────────────────────────────────

class StartPage(QWidget):
    """Shown in place of the canvas until a file is open."""

    open_requested = pyqtSignal()
    sample_requested = pyqtSignal()
    recent_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("start")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(f"#start {{ background: {t.BG}; }}")
        outer = QHBoxLayout(self)
        outer.addStretch(1)
        holder = QWidget()
        holder.setFixedWidth(400 + 2 * t.SPACE_3)
        outer.addWidget(holder)
        outer.addStretch(1)

        whole = QVBoxLayout(holder)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.addStretch(2)
        # The rows of recent files light up a little wider than their text; everything
        # else is indented by that much, so all the text and buttons share two edges.
        column = QVBoxLayout()
        column.setContentsMargins(t.SPACE_3, 0, t.SPACE_3, 0)
        column.setSpacing(0)
        whole.addLayout(column)
        column.addWidget(Sketch(draw_pages_to_sheet, 170))
        column.addSpacing(t.SPACE_4)

        title = QLabel("Open a PDF to start")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        column.addWidget(title)
        column.addSpacing(t.SPACE_2)
        text = QLabel("Drop it anywhere in this window, or choose it below. "
                      "Several files and images work too.")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(text)
        column.addSpacing(t.SPACE_5 + 4)

        buttons = QHBoxLayout()
        buttons.setSpacing(t.SPACE_3)
        self.open_button = QPushButton("Open files…")
        self.open_button.setProperty("accent", True)
        self.open_button.clicked.connect(self.open_requested)
        self.sample_button = QPushButton("Try the sample")
        self.sample_button.clicked.connect(self.sample_requested)
        for button in (self.open_button, self.sample_button):
            button.setFixedHeight(36)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button, 1)
        column.addLayout(buttons)

        self._recent_box = QWidget()
        recent = QVBoxLayout(self._recent_box)
        recent.setContentsMargins(0, t.SPACE_6 + 4, 0, 0)
        recent.setSpacing(2)
        caption = QLabel("Recent")
        caption.setStyleSheet(f"color: {t.FG_FAINT}; font-size: {t.TEXT_XS}px; padding: 0 0 4px {t.SPACE_3}px;")
        recent.addWidget(caption)
        self._recent_list = QVBoxLayout()
        self._recent_list.setSpacing(2)
        recent.addLayout(self._recent_list)
        whole.addWidget(self._recent_box)
        whole.addStretch(3)
        self.set_recent([])

    def set_recent(self, paths: Sequence[str]) -> None:
        while self._recent_list.count():
            widget = self._recent_list.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for path in list(paths)[:_RECENT_SHOWN]:
            row = _RecentRow(path)
            row.clicked.connect(lambda _=False, p=path: self.recent_requested.emit(p))
            self._recent_list.addWidget(row)
        self._recent_box.setVisible(bool(paths))

    def mouseDoubleClickEvent(self, _event) -> None:
        self.open_requested.emit()


class _RecentRow(QPushButton):
    """A recent file: its name, and the folder it is in."""

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.setToolTip(path)
        self.setAccessibleName(os.path.basename(path))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(34)
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid transparent;"
            f" border-radius: {t.RADIUS_MD}px; }}"
            f"QPushButton:hover {{ background: {t.RAISED}; }}"
            f"QPushButton[keyboardFocus=\"true\"] {{ border-color: {t.ACCENT}; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(t.SPACE_3 - 1, 0, t.SPACE_3 - 1, 0)  # its border is 1
        row.setSpacing(t.SPACE_3)
        icon = QLabel()
        icon.setPixmap(lucide("file", 16, t.FG_FAINT).pixmap(16, 16))
        icon.setFixedWidth(16)
        row.addWidget(icon)
        name = Elided(os.path.basename(path))
        name.setStyleSheet(f"font-size: {t.TEXT_SM}px;")
        row.addWidget(name, 3)
        folder = Elided(os.path.basename(os.path.dirname(path)) or os.path.dirname(path),
                        Qt.TextElideMode.ElideRight)
        folder.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        folder.setStyleSheet(f"color: {t.FG_FAINT}; font-size: {t.TEXT_XS}px;")
        row.addWidget(folder, 2)
        for child in (icon, name, folder):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


# ── the guide ────────────────────────────────────────

_STEPS = (
    (draw_pages_to_sheet, "Laydown puts pages on printing sheets",
     "Booklets, several pages per sheet, cards and labels, with the marks a print shop "
     "needs. Your PDF stays sharp, because pages are placed as they are and never turned "
     "into pictures."),
    (draw_open, "Open a PDF",
     "Drop a file on the window or press Ctrl+O. Several files are joined in order. No PDF "
     "at hand? Start with the sample."),
    (draw_layouts, "Choose a layout",
     "N-Up prints several pages on each sheet. Booklet orders them so the folded sheets read "
     "as a book. Then set the paper size in the Sheet tab. The Presets menu has finished "
     "setups for common jobs."),
    (draw_preview, "Check the preview",
     "It shows the real result. Pink lines are where pages get cut, and are not printed. If "
     "something will go wrong at the printer, a bar above the preview says so."),
    (draw_generate, "Generate the PDF",
     "The button at the bottom right writes a new file. Your original is never changed."),
)


class GuideDialog(QDialog):
    """Five steps in one window. ``use_sample`` is set if the sample was asked for."""

    def __init__(self, parent=None, first_run: bool = False):
        super().__init__(parent)
        self.use_sample = False
        self.setWindowTitle("Welcome to Laydown" if first_run else "Quick guide")
        self.setFixedSize(QSize(480, 430))

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._pages = QStackedWidget()
        for sketch, title, text in _STEPS:
            self._pages.addWidget(self._step(sketch, title, text))
        column.addWidget(self._pages, 1)

        footer = QFrame()
        footer.setObjectName("guidefooter")
        footer.setStyleSheet(
            f"#guidefooter {{ background: {t.RAISED}; border-top: 1px solid {t.BORDER}; }}")
        row = QHBoxLayout(footer)
        row.setContentsMargins(t.SPACE_6, t.SPACE_4, t.SPACE_6, t.SPACE_4)
        row.setSpacing(t.SPACE_3)
        self.show_again = QCheckBox("Show at every start")
        self.show_again.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        row.addWidget(self.show_again)
        row.addStretch(1)
        self.back = QPushButton("Back")
        self.back.clicked.connect(lambda: self.go(self._pages.currentIndex() - 1))
        self.sample = QPushButton("Use the sample")
        self.sample.clicked.connect(self._on_sample)
        self.next = QPushButton("Next")
        self.next.setProperty("accent", True)
        self.next.setDefault(True)
        self.next.clicked.connect(self._on_next)
        for button in (self.back, self.sample, self.next):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(32)
            row.addWidget(button)
        column.addWidget(footer)
        self.go(0)

    @staticmethod
    def _step(sketch, title: str, text: str) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(t.SPACE_6 + 8, t.SPACE_6 + 4, t.SPACE_6 + 8, t.SPACE_4)
        column.setSpacing(0)
        column.addWidget(Sketch(sketch, 170))
        column.addSpacing(t.SPACE_6)
        heading = QLabel(title)
        heading.setStyleSheet("font-size: 18px; font-weight: 600;")
        column.addWidget(heading)
        column.addSpacing(t.SPACE_3)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        body.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(body, 1)
        return page

    def step_count(self) -> int:
        return self._pages.count()

    def go(self, index: int) -> None:
        index = max(0, min(self._pages.count() - 1, index))
        self._pages.setCurrentIndex(index)
        last = index == self._pages.count() - 1
        self.back.setVisible(index > 0)
        self.sample.setVisible(index == 1)
        self.next.setText("Start" if last else "Next")

    def _on_next(self) -> None:
        if self._pages.currentIndex() == self._pages.count() - 1:
            self.accept()
        else:
            self.go(self._pages.currentIndex() + 1)

    def _on_sample(self) -> None:
        self.use_sample = True
        self.accept()


def run_guide(parent, first_run: bool = False) -> Optional[GuideDialog]:
    dialog = GuideDialog(parent, first_run)
    dialog.exec()
    return dialog
