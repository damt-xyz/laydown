"""
Printing the sheets directly.

The preview service draws every side at the printer's own resolution and hands it over one
at a time; this puts it on the paper at exactly its real size. What people get wrong with a
booklet is the back: the dialog opens with "both sides" switched on and the right edge to
flip on, worked out from the sheet and from how it is meant to turn over.
"""

import math
from typing import List, Optional, Tuple

from PyQt6.QtCore import QMarginsF, QObject, QRectF, QSizeF, pyqtSignal
from PyQt6.QtGui import QImage, QPageLayout, QPageSize, QPainter
from PyQt6.QtPrintSupport import QPrintDialog, QPrinter, QPrinterInfo

from laydown.engine.data_model import Project, SheetTurn
from laydown.engine.service import PlanInfo
from laydown.engine.utils import pt_to_mm

#: Plenty for an office printer. Twice as fine would take four times as long and as much memory.
_MAX_DPI = 400
_MAX_PIXELS = 50e6

#: Printers and drivers round paper sizes. This much is still the same paper, in mm.
_SAME_PAPER_MM = 3.0


def flip_edge(width: float, height: float, turn: SheetTurn) -> QPrinter.DuplexMode:
    """
    Which edge the paper turns over on. A sheet that turns like a page turns round its
    upright edges; on a landscape sheet those are the short ones.
    """
    round_upright = turn is SheetTurn.LEFT_RIGHT
    upright_is_short = width >= height
    return (QPrinter.DuplexMode.DuplexShortSide if round_upright == upright_is_short
            else QPrinter.DuplexMode.DuplexLongSide)


def set_up(printer: QPrinter, plan: PlanInfo, project: Project) -> None:
    """The sheet's paper, its direction and both sides, before the dialog is opened."""
    w, h = pt_to_mm(plan.width), pt_to_mm(plan.height)
    size = QPageSize(QSizeF(min(w, h), max(w, h)), QPageSize.Unit.Millimeter, "",
                     QPageSize.SizeMatchPolicy.FuzzyMatch)
    turned = (QPageLayout.Orientation.Landscape if w > h else QPageLayout.Orientation.Portrait)
    printer.setPageLayout(QPageLayout(size, turned, QMarginsF(0, 0, 0, 0)))
    printer.setFullPage(True)                    # measure from the paper's own corner
    printer.setDuplex(flip_edge(w, h, project.layout.sheet_turn) if plan.sides > plan.sheets
                      else QPrinter.DuplexMode.DuplexNone)


def prints_both_sides(printer: QPrinter) -> bool:
    """Whether the printer is going to turn the paper over by itself."""
    if printer.duplex() == QPrinter.DuplexMode.DuplexNone:
        return False
    if printer.outputFormat() != QPrinter.OutputFormat.NativeFormat:
        return True
    modes = QPrinterInfo(printer).supportedDuplexModes()
    return not modes or any(mode != QPrinter.DuplexMode.DuplexNone for mode in modes)


def paper_mm(printer: QPrinter) -> Tuple[float, float]:
    size = printer.pageLayout().fullRect(QPageLayout.Unit.Millimeter)
    return size.width(), size.height()


def too_small(printer: QPrinter, plan: PlanInfo) -> bool:
    """Whether the paper chosen in the dialog cannot hold the sheet."""
    pw, ph = paper_mm(printer)
    return (pt_to_mm(plan.width) > pw + _SAME_PAPER_MM
            or pt_to_mm(plan.height) > ph + _SAME_PAPER_MM)


def chosen_sides(printer: QPrinter, plan: PlanInfo, only: str = "") -> List[int]:
    """The sides to print: the dialog's page range, or just the "Front" or "Back" ones."""
    sides = list(range(plan.sides))
    if printer.printRange() == QPrinter.PrintRange.PageRange and printer.fromPage():
        sides = sides[printer.fromPage() - 1:printer.toPage() or None]
    return [i for i in sides if not only or plan.labels[i][1] == only]


def ask(printer: QPrinter, plan: PlanInfo, parent) -> bool:
    dialog = QPrintDialog(printer, parent)
    dialog.setOption(QPrintDialog.PrintDialogOption.PrintPageRange, True)
    dialog.setMinMax(1, plan.sides)
    return dialog.exec() == QPrintDialog.DialogCode.Accepted


class PrintRun(QObject):
    """One job on its way to the printer."""

    progress = pyqtSignal(int, int)
    finished = pyqtSignal(int, str, bool)       # sides printed, what went wrong, cancelled

    def __init__(self, client, printer: QPrinter, plan: PlanInfo, project: Project,
                 sides: List[int], shrink: bool = False, parent=None):
        super().__init__(parent)
        self._client, self._printer, self._sides = client, printer, sides
        self._painter: Optional[QPainter] = None
        self._done = 0
        repeat = 1 if printer.supportsMultipleCopies() else max(1, printer.copyCount())
        self._sides = sides * repeat

        dpi = min(printer.resolution(), _MAX_DPI)
        pixels = plan.width * plan.height * (dpi / 72) ** 2
        if pixels > _MAX_PIXELS:
            dpi = dpi * math.sqrt(_MAX_PIXELS / pixels)
        dot = printer.resolution() / 72          # printer dots per point
        paper = printer.pageLayout().fullRectPixels(printer.resolution())
        size = (min(1.0, paper.width() / (plan.width * dot), paper.height() / (plan.height * dot))
                if shrink else 1.0)
        w, h = plan.width * dot * size, plan.height * dot * size
        self._where = QRectF((paper.width() - w) / 2, (paper.height() - h) / 2, w, h)

        client.print_side.connect(self._on_side)
        client.print_done.connect(self._on_done)
        client.print_sides(project, dpi / 72, self._sides)

    def cancel(self) -> None:
        self._client.cancel_export()

    def _on_side(self, width: int, height: int, stride: int, samples: bytes) -> None:
        if self._painter is None:
            self._painter = QPainter()
            if not self._painter.begin(self._printer):
                self._painter = None
                self._client.cancel_export()
                self._client.next_side()
                return
            self._painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        else:
            self._printer.newPage()
        picture = QImage(samples, width, height, stride, QImage.Format.Format_RGB888)
        self._painter.drawImage(self._where, picture)
        self._done += 1
        self.progress.emit(self._done, len(self._sides))
        self._client.next_side()

    def _on_done(self, problem: str, cancelled: bool) -> None:
        self._client.print_side.disconnect(self._on_side)
        self._client.print_done.disconnect(self._on_done)
        started = self._painter is not None
        if started:
            if cancelled or problem:
                self._printer.abort()
            self._painter.end()
            self._painter = None
        self.finished.emit(self._done if started else 0, problem, cancelled and started)

