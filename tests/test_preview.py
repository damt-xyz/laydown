"""
The preview: a canvas that holds no document, and a service in another process that does.

What has to stay true, each of which was once not: opening a long job costs no more than
a short one; nothing the PDF does can freeze or crash the window; what is on screen
belongs to the current settings; and it is sharp.
"""

import copy
import time

import fitz
import pytest
from PyQt6.QtCore import QPointF, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from laydown.engine.data_model import (
    LayoutSettings, LayoutType, Orientation, Project, SheetSettings,
)
from laydown.engine.impose import impose_detailed
from laydown.engine.service import Request
from laydown.engine.utils import mm_to_pt
from laydown.ui import preview_panel
from laydown.ui.preview_panel import MAX_SHEET_PIXELS

from tests.conftest import settled
from tests.helpers import make_source_pdf


def a_project(src, **layout):
    project = Project(source_pdf_path=src)
    project.sheet = SheetSettings(preset="A3", orientation=Orientation.LANDSCAPE)
    project.layout = LayoutSettings(**layout)
    return project


@pytest.fixture
def long_book(tmp_path):
    return make_source_pdf(str(tmp_path / "long.pdf"), n_pages=300, w_mm=148, h_mm=210)


class TestOnlyWhatIsOnScreen:
    def test_a_long_job_draws_a_screenful(self, canvas, wait_for, long_book):
        canvas.update_project(a_project(long_book, nup=1))
        wait_for(lambda: settled(canvas), "the preview")
        assert canvas.plan.sides == 300
        assert len(canvas._pictures) < 30, "sheets nobody is looking at were drawn"

    def test_scrolling_to_the_end_draws_the_end(self, canvas, wait_for, long_book):
        canvas.update_project(a_project(long_book, nup=1))
        wait_for(lambda: settled(canvas), "the preview")
        bar = canvas.verticalScrollBar()
        bar.setValue(bar.maximum())
        wait_for(lambda: 299 in canvas._pictures, "the last sheet")
        assert canvas._placed[299][0].page_number == 300

    def test_pictures_far_away_are_forgotten(self, canvas, wait_for, long_book, monkeypatch):
        monkeypatch.setattr(preview_panel, "IMAGE_BUDGET_BYTES", 20_000_000)
        canvas.update_project(a_project(long_book, nup=1))
        bar = canvas.verticalScrollBar()
        wait_for(lambda: settled(canvas), "the preview")
        for part in (0.3, 0.6, 1.0):
            bar.setValue(int(bar.maximum() * part))
            wait_for(lambda: settled(canvas), "the sheets there")
        held = sum(p.bytes for p in canvas._pictures.values())
        visible = sum(canvas._pictures[i].bytes for i in canvas._visible())
        assert held <= max(20_000_000, visible)
        assert 0 not in canvas._pictures


class TestCurrentSettings:
    def test_the_last_of_several_quick_changes_wins(self, canvas, wait_for, source_pdf):
        src = source_pdf(n_pages=6)
        for nup in (1, 4, 2):
            canvas.update_project(a_project(src, nup=nup))
        wait_for(lambda: settled(canvas), "the preview")
        assert canvas.plan.sides == 3

    def test_an_answer_to_an_older_question_is_dropped(self, canvas, wait_for, source_pdf):
        canvas.update_project(a_project(source_pdf(n_pages=6), nup=2))
        wait_for(lambda: settled(canvas), "the preview")
        stale = copy.copy(canvas.plan)
        object.__setattr__(stale, "sides", 77)
        canvas._on_planned(canvas._generation - 1, stale)
        assert canvas.plan.sides == 3

    def test_the_old_picture_stays_up_until_the_new_one_lands(
            self, canvas, wait_for, source_pdf):
        src = source_pdf(n_pages=4)
        canvas.update_project(a_project(src))
        wait_for(lambda: settled(canvas), "the preview")
        before = canvas._pictures[0]
        canvas.update_project(a_project(src, gutter_h_mm=8))
        generation = canvas._generation
        wait_for(lambda: canvas._generation > generation, "the change to be sent")
        assert canvas._pictures[0] is before, "the preview went blank between two renders"
        wait_for(lambda: canvas._pictures[0] is not before, "the new picture")

    def test_fewer_sheets_leave_no_ghosts(self, canvas, wait_for, source_pdf):
        src = source_pdf(n_pages=8)
        canvas.update_project(a_project(src, nup=1))
        wait_for(lambda: settled(canvas), "the preview")
        canvas.update_project(a_project(src, nup=8))
        wait_for(lambda: settled(canvas) and canvas.plan.sides == 1, "one sheet")
        assert set(canvas._pictures) == {0}


class TestThePreviewIsTheOutput:
    def test_the_picture_matches_the_exported_page(self, canvas, wait_for, source_pdf, out_path):
        project = a_project(source_pdf(n_pages=4), layout_type=LayoutType.BOOKLET)
        canvas.update_project(project)
        wait_for(lambda: settled(canvas), "the preview")
        result = impose_detailed(project, out_path())
        picture = canvas._pictures[1]
        image = picture.pixmap.toImage()
        with fitz.open(out_path()) as doc:
            real = doc[1].get_pixmap(matrix=fitz.Matrix(picture.scale, picture.scale))
        assert (image.width(), image.height()) == (real.width, real.height)
        for x in range(5, real.width, 37):
            for y in range(5, real.height, 31):
                c = image.pixelColor(x, y)
                assert (c.red(), c.green(), c.blue()) == real.pixel(x, y)[:3]
        assert [p.trim for p in canvas._placed[1]] == [p.trim for p in result.placed[1]]


class TestSharpness:
    @pytest.mark.parametrize("dpr", [1.0, 1.5, 2.0])
    def test_one_picture_pixel_per_screen_pixel(
            self, canvas, wait_for, source_pdf, monkeypatch, dpr):
        # Sheets used to be drawn with the extra pixels of a 150-200 % screen, scaled
        # down to normal size, and stretched back up by Qt.
        monkeypatch.setattr(type(canvas), "devicePixelRatioF", lambda self: dpr)
        canvas.update_project(a_project(source_pdf(n_pages=2)))
        wait_for(lambda: settled(canvas), "the preview")
        rect = canvas._sheet_rect(0)
        assert canvas._pictures[0].pixmap.width() == pytest.approx(rect.width() * dpr, abs=1.5)

    def test_far_in_only_the_visible_part_is_drawn_sharp(self, canvas, wait_for, source_pdf):
        canvas.update_project(a_project(source_pdf(n_pages=1), nup=1))
        wait_for(lambda: settled(canvas), "the preview")
        canvas._zoom_to(16.0)
        wait_for(lambda: canvas._details and settled(canvas), "the sharp part")
        whole, part = canvas._pictures[0], canvas._details[0]
        assert whole.pixmap.width() * whole.pixmap.height() <= MAX_SHEET_PIXELS * 1.01
        assert part.scale == pytest.approx(16.0, rel=0.01)
        view = canvas.viewport()
        assert part.pixmap.width() < view.width() * 2 and part.pixmap.height() < view.height() * 2

    def test_the_sharp_part_sits_exactly_on_the_sheet(self, canvas, wait_for, tmp_path):
        # A hairline cross: zoomed in, it must be where the geometry says it is.
        doc = fitz.open()
        page = doc.new_page(width=mm_to_pt(420), height=mm_to_pt(297))
        x = mm_to_pt(200)
        page.draw_line((x, 0), (x, page.rect.height), width=0.5)
        src = str(tmp_path / "line.pdf")
        doc.save(src)
        project = a_project(src, nup=1)
        for side in ("top", "bottom", "left", "right"):
            setattr(project.sheet, f"margin_{side}_mm", 0.0)
        canvas.set_overlays(False, False, False, True)
        canvas.update_project(project)
        wait_for(lambda: settled(canvas), "the preview")
        rect = canvas._sheet_rect(0)
        canvas._zoom_to(20.0, QPointF(rect.x() + x * canvas._zoom, rect.center().y()))
        wait_for(lambda: canvas._details and settled(canvas), "the sharp part")
        shot = canvas.viewport().grab().toImage()
        row = shot.height() // 2
        dark = [i for i in range(shot.width()) if shot.pixelColor(i, row).lightness() < 100]
        middle = canvas._sheet_rect(0).x() + x * canvas._zoom
        assert dark, "the line is not on screen"
        assert (dark[0] + dark[-1] + 1) / 2 == pytest.approx(middle, abs=1.0)


class TestZoom:
    @pytest.fixture
    def shown(self, canvas, wait_for, source_pdf):
        canvas.update_project(a_project(source_pdf(n_pages=12), nup=1))
        wait_for(lambda: settled(canvas), "the preview")
        return canvas

    def test_the_point_under_the_mouse_stays_put(self, shown):
        shown._zoom_to(1.2)
        rect = shown._sheet_rect(0)
        anchor = QPointF(400, 300)
        spot = (anchor - rect.topLeft()) / shown._zoom
        shown._zoom_to(2.4, anchor)
        after = shown._sheet_rect(0).topLeft() + spot * shown._zoom
        assert after.x() == pytest.approx(anchor.x(), abs=1.5)
        assert after.y() == pytest.approx(anchor.y(), abs=1.5)

    def test_zooming_opens_no_windows(self, shown):
        # 0.4.2: every zoom click flashed a window per sheet.
        before = len(QApplication.topLevelWidgets())
        for _ in range(6):
            shown.zoom_in()
            QApplication.processEvents()
        assert len(QApplication.topLevelWidgets()) <= before

    def test_a_fitted_view_stays_fitted(self, shown):
        shown.fit_width()
        shown.resize(700, 700)
        QApplication.processEvents()
        last = shown._sheet_rect(1)
        assert last.right() <= shown.viewport().width() + 0.5
        assert last.right() > shown.viewport().width() * 0.9

    def test_actual_size_is_a_hundred_percent(self, shown):
        shown.actual_size()
        assert shown.get_zoom_percent() == 100

    @pytest.mark.parametrize("columns", [1, 2, 4])
    def test_columns(self, shown, columns):
        shown.set_columns(columns)
        tops = {round(shown._sheet_rect(i).y()) for i in range(columns)}
        assert len(tops) == 1
        assert round(shown._sheet_rect(columns).y()) not in tops


class TestOverlays:
    @pytest.fixture
    def shown(self, canvas, wait_for, tmp_path):
        doc = fitz.open()
        for _ in range(2):
            doc.new_page(width=mm_to_pt(148), height=mm_to_pt(210))
        doc.save(str(tmp_path / "blank.pdf"))
        canvas.update_project(a_project(str(tmp_path / "blank.pdf")))
        wait_for(lambda: settled(canvas), "the preview")
        return canvas

    def _pink(self, canvas):
        image = canvas.viewport().grab().toImage()
        pink = QColor(preview_panel.t.OVERLAY)
        return [(x, y) for x in range(0, image.width()) for y in range(0, image.height(), 2)
                if image.pixelColor(x, y).rgb() == pink.rgb()]

    def test_switching_one_off_needs_no_new_picture(self, shown):
        generation, pictures = shown._generation, dict(shown._pictures)
        assert self._pink(shown)
        shown.set_overlays(False, False, False, True)
        assert not self._pink(shown)
        assert shown._generation == generation and shown._pictures == pictures

    def test_the_number_sits_in_the_middle_of_its_page(self, shown):
        shown.set_overlays(False, True, False, True)
        sheet, page = shown._sheet_rect(0), shown._placed[0][0]
        middle = QPointF(sheet.x() + (page.trim.x0 + page.trim.x1) / 2 * shown._zoom,
                         sheet.y() + (page.trim.y0 + page.trim.y1) / 2 * shown._zoom)
        mine = [p for p in self._pink(shown) if abs(p[0] - middle.x()) < 40]
        xs, ys = [p[0] for p in mine], [p[1] for p in mine]
        assert (min(xs) + max(xs)) / 2 == pytest.approx(middle.x(), abs=1.5)
        assert (min(ys) + max(ys)) / 2 == pytest.approx(middle.y(), abs=2.5)

    def test_page_tops_turn_with_the_page(self, canvas, wait_for, source_pdf):
        # The bar used to be drawn along the top of the cell whichever way the page lay,
        # which made it useless for the one thing it is for.
        project = a_project(source_pdf(n_pages=2, w_mm=297, h_mm=100), nup=2, auto_rotate=True)
        canvas.set_overlays(True, False, False, True)
        canvas.update_project(project)
        wait_for(lambda: settled(canvas), "the preview")
        page = canvas._placed[0][0]
        assert page.rotate == 90
        sheet = canvas._sheet_rect(0)
        left = sheet.x() + page.trim.x0 * canvas._zoom
        middle = sheet.x() + (page.trim.x0 + page.trim.x1) / 2 * canvas._zoom
        mine = [p for p in self._pink(canvas) if p[0] < middle]
        assert mine and max(p[0] for p in mine) < left + 25, "the top of the page is on its left"

    def test_pointing_at_a_page_names_it(self, shown):
        sheet, page = shown._sheet_rect(0), shown._placed[0][1]
        point = QPointF(sheet.x() + (page.trim.x0 + 9) * shown._zoom,
                        sheet.y() + (page.trim.y0 + 9) * shown._zoom)
        text = shown._describe(point)
        assert "Page 2" in text and "148 × 210 mm" in text and "100%" in text


class TestTheServiceCannotHurtTheWindow:
    def test_the_window_stays_alive_while_a_page_is_drawn(
            self, canvas, wait_for, tmp_path):
        import random
        rng = random.Random(3)
        doc = fitz.open()
        page = doc.new_page()
        shape = page.new_shape()
        for _ in range(6000):
            x, y = rng.uniform(0, 500), rng.uniform(0, 700)
            shape.draw_bezier((x, y), (x + 90, y - 40), (x + 10, y + 90), (x + 80, y + 60))
            shape.finish(color=(rng.random(), .5, .5), width=.4)
        shape.commit()
        src = str(tmp_path / "heavy.pdf")
        doc.save(src)
        gaps, last = [], [time.perf_counter()]

        def tick():
            now = time.perf_counter()
            gaps.append(now - last[0])
            last[0] = now

        timer = QTimer()
        timer.timeout.connect(tick)
        canvas.client.start()
        wait_for(lambda: canvas.client._worker.pid, "the process")
        timer.start(5)
        canvas.update_project(a_project(src, nup=1))
        wait_for(lambda: settled(canvas), "the preview")
        assert max(gaps) < 0.35, f"the window froze for {max(gaps):.2f} s"

    def test_a_crash_is_survived(self, canvas, wait_for, source_pdf):
        canvas.update_project(a_project(source_pdf(n_pages=4)))
        wait_for(lambda: settled(canvas), "the preview")
        first = canvas.client._worker
        first.kill()
        wait_for(lambda: canvas.client._worker not in (None, first), "a new process")
        canvas._pictures.clear()
        canvas._ask_for_pictures()
        wait_for(lambda: settled(canvas), "the preview, drawn by the new process")

    def test_the_sheet_that_crashed_it_is_left_out(self, canvas, wait_for, source_pdf):
        canvas.update_project(a_project(source_pdf(n_pages=8), nup=1))
        wait_for(lambda: settled(canvas), "the preview")
        canvas.client._drawing = 1    # as if it died in the middle of the second sheet
        canvas.client._worker.kill()
        wait_for(lambda: 1 in canvas._broken, "the sheet to be marked")
        canvas._pictures.clear()
        canvas._ask_for_pictures()
        wait_for(lambda: 0 in canvas._pictures and settled(canvas), "the other sheets")
        assert 1 not in canvas._pictures

    def test_a_file_that_keeps_crashing_it_is_given_up_on(self, canvas, wait_for, source_pdf):
        told = []
        canvas.load_failed.connect(lambda message, _: told.append(message))
        canvas.update_project(a_project(source_pdf(n_pages=2)))
        wait_for(lambda: canvas.plan is not None, "the plan")
        canvas.client._crashes = [time.monotonic()] * 4
        canvas.client._worker.kill()
        wait_for(lambda: told, "the message")
        assert "damaged" in told[0]

    def test_closing_does_not_wait_for_a_long_job(self, canvas, wait_for, long_book):
        canvas.update_project(a_project(long_book, nup=1))
        wait_for(lambda: canvas.plan is not None, "the plan")
        started = time.perf_counter()
        canvas.cleanup()
        assert time.perf_counter() - started < 3

    def test_it_works_on_a_thread_when_there_can_be_no_process(
            self, canvas, wait_for, source_pdf, monkeypatch):
        monkeypatch.setenv("LAYDOWN_RENDER", "thread")
        canvas.update_project(a_project(source_pdf(n_pages=4)))
        wait_for(lambda: settled(canvas), "the preview")
        assert not hasattr(canvas.client._worker, "terminate")


class TestTheServiceItself:
    """Spoken to directly, over a pipe, without Qt."""

    @pytest.fixture
    def service(self):
        import multiprocessing
        import threading
        from laydown.engine.service import PreviewService
        ours, theirs = multiprocessing.Pipe()
        worker = threading.Thread(target=PreviewService(theirs).run, daemon=True)
        worker.start()

        class Wire:
            def send(self, *message):
                ours.send(message)

            def until(self, kind, timeout=20):
                seen = []
                while True:
                    assert ours.poll(timeout), f"no {kind!r} came, only {[m[0] for m in seen]}"
                    seen.append(ours.recv())
                    if seen[-1][0] == kind:
                        return seen[-1], seen

        yield Wire()
        ours.send(("quit",))
        worker.join(10)

    def test_a_picture_already_sent_is_not_drawn_again(self, service, source_pdf):
        service.send("job", 1, a_project(source_pdf(n_pages=8), nup=1))
        service.until("plan")
        wanted = [Request(0, 0.5), Request(1, 0.5)]
        service.send("want", 1, 0, wanted)
        service.until("image")
        # The window writes its next list before it has seen the first picture.
        service.send("want", 1, 0, wanted)
        service.until("image")
        service.send("want", 1, 2, [Request(2, 0.5)])
        image, seen = service.until("image")
        assert image[2].request.index == 2, "a picture in the pipe was drawn a second time"

    def test_one_that_was_received_and_forgotten_is(self, service, source_pdf):
        service.send("job", 1, a_project(source_pdf(n_pages=2), nup=1))
        service.send("want", 1, 0, [Request(0, 0.5)])
        service.until("image")
        service.send("want", 1, 1, [Request(0, 0.5)])
        assert service.until("image")[0][2].request.index == 0

    def test_findings_come_twice_the_second_time_with_the_artwork(self, service, source_pdf):
        service.send("job", 1, a_project(source_pdf(n_pages=2)))
        first, _ = service.until("findings")
        assert first[3] is False
        second, _ = service.until("findings")
        assert second[3] is True
        assert any("not embedded" in f.message for f in second[2])

    def test_the_document_is_read_once(self, service, source_pdf, monkeypatch):
        from laydown.engine import service as module
        opened = []
        real = module.open_source
        monkeypatch.setattr(module, "open_source", lambda p: opened.append(1) or real(p))
        src = source_pdf(n_pages=4)
        for generation, nup in enumerate((1, 2, 4), start=1):
            service.send("job", generation, a_project(src, nup=nup))
            service.until("plan")
        assert len(opened) == 1

    def test_impossible_settings_are_explained(self, service, source_pdf):
        project = a_project(source_pdf(n_pages=2))
        project.sheet.margin_left_mm = 500
        service.send("job", 1, project)
        service.until("failed")
        findings, _ = service.until("findings")
        assert "Margins" in findings[2][0].message

    def test_a_cancelled_export_leaves_nothing(self, service, tmp_path):
        src = make_source_pdf(str(tmp_path / "long.pdf"), n_pages=400)
        out = tmp_path / "out"
        out.mkdir()
        service.send("export", a_project(src, nup=1), str(out / "x.pdf"))
        service.until("export_progress")
        service.send("cancel_export")
        message, _ = service.until("export_failed")
        assert message[2] is True
        assert list(out.iterdir()) == []
