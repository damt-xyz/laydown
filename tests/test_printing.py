"""
Printing: real size, right side up, and the paper turned over on the correct edge.

The printer here is Qt's own PDF writer; it goes through the same painting as a real one.
"""

import fitz
import pytest
from PyQt6.QtPrintSupport import QPrinter

from laydown.engine.data_model import LayoutType, NUP_AS_MANY_AS_FIT, SheetTurn
from laydown.engine.utils import pt_to_mm
from laydown.ui import printing

from tests.helpers import make_source_pdf

LONG, SHORT = QPrinter.DuplexMode.DuplexLongSide, QPrinter.DuplexMode.DuplexShortSide


@pytest.fixture
def job(window, wait_for, tmp_path):
    def make(**settings):
        window.load_pdf(make_source_pdf(str(tmp_path / "in.pdf"), n_pages=8, w_mm=148, h_mm=210))
        for name, value in settings.items():
            window._store.set(name.replace("__", "."), value)
        # A changed setting is planned a moment later; the old plan is there until then.
        project = window.build_project()
        wait_for(lambda: window._plan and window._plan.labels == labels(project), "the plan")
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(tmp_path / "printed.pdf"))
        printer.setResolution(150)
        printing.set_up(printer, window._plan, project)
        return printer
    return make


def labels(project):
    from laydown.engine.impose import Job
    from laydown.engine.source import prepare
    with prepare(project) as prepared:
        return tuple((s.number, s.side) for s in Job(project, prepared).plan)


@pytest.mark.parametrize("w,h,turn,edge", [
    (420, 297, SheetTurn.LEFT_RIGHT, SHORT), (420, 297, SheetTurn.TOP_BOTTOM, LONG),
    (210, 297, SheetTurn.LEFT_RIGHT, LONG), (210, 297, SheetTurn.TOP_BOTTOM, SHORT)])
def test_the_paper_turns_over_on_the_right_edge(w, h, turn, edge):
    assert printing.flip_edge(w, h, turn) is edge


def test_a_booklet_comes_out_at_its_real_size(window, wait_for, job, tmp_path):
    printer = job(layout__layout_type=LayoutType.BOOKLET)
    assert not printing.too_small(printer, window._plan)
    window.print_on(printer, printing.chosen_sides(printer, window._plan))
    wait_for(lambda: not window._canvas.client.is_exporting, "the printer")
    assert "4 sides" in window._notice.text()
    exported = str(tmp_path / "exported.pdf")
    window.export_to(exported)
    wait_for(lambda: not window._canvas.client.is_exporting, "the export")
    with fitz.open(str(tmp_path / "printed.pdf")) as printed, fitz.open(exported) as wanted:
        assert len(printed) == len(wanted) == 4
        for a, b in zip(printed, wanted):
            assert pt_to_mm(a.rect.width) == pytest.approx(420, abs=1)
            assert pt_to_mm(a.rect.height) == pytest.approx(297, abs=1)
            x = a.get_pixmap(dpi=30, colorspace=fitz.csGRAY)
            y = b.get_pixmap(dpi=30, colorspace=fitz.csGRAY)
            assert abs(x.width - y.width) <= 1 and abs(x.height - y.height) <= 1
            off = sum(abs(x.pixel(i, j)[0] - y.pixel(i, j)[0]) > 90
                      for i in range(2, y.width - 2, 2) for j in range(2, y.height - 2, 2))
            assert off < 0.02 * (y.width * y.height / 4), "the print is not the preview"


def test_fronts_and_backs_apart(window, job):
    printer = job(layout__layout_type=LayoutType.BOOKLET)
    assert printing.chosen_sides(printer, window._plan, "Front") == [0, 2]
    assert printing.chosen_sides(printer, window._plan, "Back") == [1, 3]


def test_one_sided_jobs_do_not_ask_for_both(window, job):
    printer = job(layout__layout_type=LayoutType.NUP)
    assert printer.duplex() == QPrinter.DuplexMode.DuplexNone


def test_smaller_paper_is_noticed_and_can_be_fitted(window, wait_for, job, tmp_path):
    from PyQt6.QtGui import QPageSize
    printer = job(layout__layout_type=LayoutType.STEP_REPEAT, layout__nup=NUP_AS_MANY_AS_FIT)
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    assert printing.too_small(printer, window._plan)
    window.print_on(printer, [0], shrink=True)
    wait_for(lambda: not window._canvas.client.is_exporting, "the printer")
    with fitz.open(str(tmp_path / "printed.pdf")) as printed:
        assert len(printed) == 1
        assert pt_to_mm(printed[0].rect.width) == pytest.approx(297, abs=1)


def test_cancelling_stops_it(window, wait_for, job):
    printer = job(layout__layout_type=LayoutType.BOOKLET)
    window.print_on(printer, [0, 1, 2, 3] * 5)
    window._canvas.client.cancel_export()
    wait_for(lambda: not window._canvas.client.is_exporting, "the printer to stop")
    assert "cancelled" in window._status.currentMessage().lower() or not window._notice.text()
    assert window._generate.isEnabled()
