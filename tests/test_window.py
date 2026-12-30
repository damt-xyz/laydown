"""
The window: opening, dropping, resetting, remembering — and everything lined up.
"""

import os
import shutil
import time

import fitz
import pytest
from PyQt6.QtCore import QMimeData, QPoint, QUrl
from PyQt6.QtWidgets import QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox

from laydown.engine.data_model import LayoutType, MarkType, PreprocessorType
from laydown.engine.preflight import Severity
from laydown.engine.utils import Unit
from laydown.ui import theme as t
from laydown.ui.components import PairRow, Segmented, Tiles
from laydown.ui.schema import SCHEMA, defaults
from laydown.ui.settings import app_settings
from laydown.ui.templates import TEMPLATES, preset_path, saved_presets

from tests.conftest import settled
from tests.helpers import make_source_pdf


@pytest.fixture
def pdf(tmp_path):
    return make_source_pdf(str(tmp_path / "book.pdf"), n_pages=8, w_mm=148, h_mm=210)


def field(window, target):
    for tab in window._tabs:
        for section in tab.sections:
            if target in section._bound:
                return section._bound[target], section
    raise AssertionError(target)


class TestOpening:
    def test_a_file_is_shown_and_summed_up(self, window, wait_for, pdf):
        assert window._view.currentWidget() is window._start_page
        window.load_pdf(pdf)
        assert window._view.currentWidget() is window._canvas
        wait_for(lambda: settled(window._canvas), "the preview")
        assert window._summary.text() == "4 A3 sheets"
        assert "2 pages per side at actual size" in window._summary_detail.text()
        assert window._position.text() == "Sheet 1 of 4"
        assert window._generate.isEnabled()
        assert "book.pdf" in window.windowTitle()

    def test_several_files_are_joined_in_natural_order(self, window, wait_for, tmp_path):
        for name in ("page10.pdf", "page2.pdf"):
            make_source_pdf(str(tmp_path / name), n_pages=1)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(tmp_path / n))
                      for n in ("page10.pdf", "notes.txt", "page2.pdf")])
        paths = window._dropped(mime)
        assert [os.path.basename(p) for p in paths] == ["page2.pdf", "page10.pdf"]
        window.open_files(paths)
        wait_for(lambda: window._plan is not None, "the files")
        assert window._plan.source_pages == 2
        assert window._files_panel.paths() == paths

    def test_removing_the_last_file_goes_back_to_the_start(self, window, wait_for, pdf):
        window.load_pdf(pdf)
        wait_for(lambda: window._plan is not None, "the file")
        window._files_panel.changed.emit([])
        assert window._view.currentWidget() is window._start_page
        assert window._plan is None and not window._generate.isEnabled()
        assert window._summary.isHidden()

    def test_the_sample_opens_as_a_clean_booklet(self, window, wait_for):
        window.open_sample()
        complete = []
        window._canvas.findings_changed.connect(lambda _, done: complete.append(done))
        wait_for(lambda: True in complete, "the full check")
        assert window._plan.sheets == 2 and window._plan.sides == 4
        loud = [f for f in window._findings if f.severity is not Severity.NOTE]
        assert loud == [], "the sample must not trip the checks it is there to show"

    def test_a_new_version_on_disk_is_picked_up(self, window, wait_for, tmp_path, pdf):
        window.load_pdf(pdf)
        wait_for(lambda: window._plan is not None, "the file")
        # The way InDesign and Acrobat save: write beside it, then swap.
        newer = make_source_pdf(str(tmp_path / "newer.pdf"), n_pages=2, w_mm=148, h_mm=210)
        os.replace(newer, pdf)
        wait_for(lambda: window._plan is not None and window._plan.source_pages == 2,
                 "the new version")
        shutil.copy(make_source_pdf(str(tmp_path / "third.pdf"), n_pages=4), pdf)
        wait_for(lambda: window._plan is not None and window._plan.source_pages == 4,
                 "the version after that")


class TestResetsReachTheFields:
    """The value went back and the old number stayed in the field."""

    def test_section_reset(self, window):
        spin, section = field(window, "sheet.margin_top_mm")
        assert section.header._reset.isHidden(), "nothing to reset yet"
        spin.setValue(33)
        assert not section.header._reset.isHidden()
        section.header.reset_clicked.emit()
        assert window._store.get("sheet.margin_top_mm") == 5.0
        assert spin.mm() == 5.0
        assert section.header._reset.isHidden()

    def test_reset_all(self, window):
        field(window, "sheet.margin_top_mm")[0].setValue(33)
        tiles, _ = field(window, "layout.layout_type")
        window._store.set("layout.layout_type", LayoutType.CUT_STACK)
        window._collections["marks"].add(MarkType.CROP_MARKS)
        window._on_reset_all()
        assert field(window, "sheet.margin_top_mm")[0].mm() == 5.0
        assert tiles.value() is LayoutType.NUP
        assert window._collections["marks"].items() == []

    def test_resetting_a_list_empties_it(self, window):
        window._collections["marks"].add(MarkType.CROP_MARKS)
        section = window._tabs[3].sections[0]
        section.header.reset_clicked.emit()
        assert window._store.get("marks") == [] and window._collections["marks"].cards == []

    def test_undo_brings_all_of_it_back(self, window):
        window._collections["marks"].add(MarkType.CROP_MARKS)
        window._on_reset_all()
        window._undo()
        assert [m.mark_type for m in window._collections["marks"].items()] == [
            MarkType.CROP_MARKS]


class TestRemembering:
    def test_the_unit_survives_a_restart(self, window, qapp_):
        # It was written on every change and read on none.
        from laydown.ui.main_window import MainWindow
        window._on_unit_changed(Unit.INCH)
        again = MainWindow()
        try:
            assert again._store.unit is Unit.INCH
            assert again._unit_actions[Unit.INCH].isChecked()
        finally:
            again.close()
            app_settings().remove("display_unit")

    def test_job_settings_do_not(self, window, qapp_):
        # Creep left on from last week's book is how plates get wasted.
        from laydown.ui.main_window import MainWindow
        window._store.set("layout.creep_enabled", True)
        window.close()
        again = MainWindow()
        try:
            assert again._store.get("layout.creep_enabled") is False
        finally:
            again.close()

    def test_but_the_last_job_can_be_called_back(self, window, wait_for, pdf, tmp_path):
        window.load_pdf(pdf)
        window._store.set("layout.nup", 4)
        wait_for(lambda: window._plan is not None and window._plan.per_side == 4, "the layout")
        window.export_to(str(tmp_path / "out.pdf"))
        wait_for(lambda: not window._canvas.client.is_exporting, "the export")
        window._on_reset_all()
        window._on_last_job()
        assert window._store.get("layout.nup") == 4

    def test_the_guide_comes_once(self, window, monkeypatch):
        from laydown.ui import main_window
        shown = []

        class Closed:
            use_sample = False

            class show_again:
                isChecked = staticmethod(lambda: False)

        monkeypatch.setattr(main_window, "run_guide",
                            lambda parent, first: shown.append(first) or Closed)
        window._settings.remove("guide_at_start")
        window.show_guide_if_new()
        window.show_guide_if_new()
        assert shown == [True]


class TestTemplatesAndPresets:
    @pytest.mark.parametrize("template", TEMPLATES, ids=lambda x: x.name)
    def test_every_template_makes_a_job_without_complaints(self, template, tmp_path, qapp_):
        from laydown.engine.preflight import preflight
        from laydown.engine.source import prepare
        from laydown.engine.impose import Job
        from laydown.ui.panel import ValueStore
        assert set(template.values) <= set(defaults()) | {"marks", "preprocessors"}
        size = (85, 55) if any(w in template.name for w in ("Cards", "Labels", "Tickets")) else (
            (148, 210) if "A4" in template.name else (210, 297))
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=16, w_mm=size[0] + 10,
                              h_mm=size[1] + 10, trim_inset_mm=5, bleed_mm=3)
        store = ValueStore()
        store.load(template.values)
        project = store.to_project(src)
        with prepare(project) as prepared:
            findings = preflight(project, prepared=prepared)
            assert not [f for f in findings if f.severity is Severity.ERROR]
            assert not [f for f in findings if "gutter" in f.message], (
                "a template's own gutters must leave room for its bleed")
            Job(project, prepared).write(str(tmp_path / "out.pdf"))
        with fitz.open(str(tmp_path / "out.pdf")) as doc:
            assert len(doc) >= 1

    def test_saving_and_finding_a_preset(self, window, monkeypatch):
        from laydown.ui import main_window
        monkeypatch.setattr(main_window.QInputDialog, "getText",
                            lambda *a, **k: ("Menu / Café: 4-up", True))
        window._store.set("layout.nup", 4)
        window._on_save_preset()
        assert [name for name, _ in saved_presets()] == ["Menu - Café- 4-up"]
        window._on_reset_all()
        window.load_preset_file(preset_path("Menu / Café: 4-up"))
        assert window._store.get("layout.nup") == 4
        assert field(window, "layout.nup")[0].currentData() == 4
        os.remove(preset_path("Menu / Café: 4-up"))

    def test_file_names_say_what_was_done(self, window, wait_for, pdf):
        window.load_pdf(pdf)
        wait_for(lambda: window._plan is not None, "the file")
        assert window.suggested_name() == "book, 2-up on A3.pdf"
        window._store.set("layout.layout_type", LayoutType.BOOKLET)
        assert window.suggested_name() == "book, booklet on A3.pdf"


class TestOneInstance:
    def test_a_second_start_hands_over_and_leaves(self, qapp_, tmp_path):
        import subprocess
        import sys
        from laydown.ui.single_instance import InstanceServer
        name = f"laydown-test-{os.getpid()}"
        server = InstanceServer(name=name)
        got = []
        server.activated.connect(got.append)
        assert server.is_listening()
        code = ("import sys; from PyQt6.QtCore import QCoreApplication; app = QCoreApplication([]);"
                "from laydown.ui.single_instance import hand_over;"
                f"sys.exit(0 if hand_over([r'{tmp_path / 'a b.pdf'}'], {name!r}) else 3)")
        second = subprocess.Popen([sys.executable, "-c", code])
        deadline = time.monotonic() + 20
        while second.poll() is None and time.monotonic() < deadline:
            qapp_.processEvents()
            time.sleep(0.005)
        assert second.returncode == 0
        assert got == [[str(tmp_path / "a b.pdf")]]
        server.close()

    def test_the_first_start_is_not_held_up(self, qapp_):
        from laydown.ui.single_instance import hand_over
        started = time.perf_counter()
        assert hand_over([], f"laydown-nobody-{os.getpid()}") is False
        assert time.perf_counter() - started < 1

    def test_handing_over_opens_the_file(self, window, wait_for, pdf):
        window.showMinimized()
        window.bring_to_front([pdf])
        assert not window.isMinimized()
        wait_for(lambda: window._plan is not None, "the file")


class TestAlignment:
    """
    One axis, equal heights, equal gaps — measured, because it drifts otherwise.
    """

    @pytest.fixture
    def everything(self, window, qapp_):
        """Every tab with as much showing as can show at once."""
        window.resize(1440, 1400)
        window._store.load({
            "layout.layout_type": LayoutType.NUP, "layout.nup": -1, "layout.double_sided": True,
            "source.bleed_mm": 3.0, "sheet.preset": "Custom"})
        window._collections["marks"].add(MarkType.CROP_MARKS)
        window._collections["preprocessors"].add(PreprocessorType.RESIZE_PAGES)
        return window

    def _shown(self, window, index, kinds):
        window._tab_buttons[index].click()
        for _ in range(3):
            window.repaint()
            from PyQt6.QtWidgets import QApplication
            QApplication.processEvents()
        page = window._tabs[index]
        return [w for w in page.findChildren(kinds) if w.isVisible()], page

    @pytest.mark.parametrize("index", range(len(SCHEMA)))
    @pytest.mark.parametrize("layout", [LayoutType.NUP, LayoutType.BOOKLET])
    def test_everything_starts_and_ends_on_the_same_two_lines(self, everything, index, layout):
        everything._store.set("layout.layout_type", layout)
        widgets, page = self._shown(everything, index, (Segmented, Tiles, PairRow))
        fields = [w for w in page.findChildren((QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit))
                  if w.isVisible() and not isinstance(w.parent(), (QComboBox, QSpinBox,
                                                                   QDoubleSpinBox))]
        alone = [w for w in fields if not self._inside(w, (PairRow,), page)]
        in_cards = lambda w: self._inside(w, (type(everything._collections["marks"]),), page)
        for widget in widgets + alone:
            if in_cards(widget):
                continue
            left = widget.mapTo(page, QPoint(0, 0)).x()
            assert left == t.PANEL_PAD, f"{widget} starts at {left}"
            assert left + widget.width() == page.width() - t.PANEL_PAD, f"{widget} ends early"

    @staticmethod
    def _inside(widget, kinds, stop):
        parent = widget.parent()
        while parent is not None and parent is not stop:
            if isinstance(parent, kinds):
                return True
            parent = parent.parent()
        return False

    def test_every_field_is_the_same_height(self, everything):
        heights = {}
        for index in range(len(SCHEMA)):
            fields, _ = self._shown(
                everything, index, (QComboBox, QSpinBox, QDoubleSpinBox, Segmented))
            for w in fields:
                heights.setdefault(w.height(), set()).add(type(w).__name__)
        assert set(heights) == {t.FIELD_H}, heights

    def test_halves_are_equal(self, everything):
        for index in range(len(SCHEMA)):
            pairs, _ = self._shown(everything, index, PairRow)
            for pair in pairs:
                shown = [w for w in pair.cells if w.isVisible()]
                assert len({w.width() for w in shown}) == 1

    def test_the_toolbar_and_the_tabs_end_on_one_line(self, window):
        bottoms = {
            w.mapTo(window, QPoint(0, w.height())).y()
            for w in (window._toolbar, window._tab_buttons[0].parentWidget())}
        assert len(bottoms) == 1

    def test_a_scroll_bar_does_not_push_the_fields_aside(self, everything, qapp_):
        window = everything
        window._tab_buttons[1].click()
        qapp_.processEvents()
        wide = field(window, "layout.layout_type")[0].width()
        window.resize(1440, 620)
        qapp_.processEvents()
        assert window._stack.currentWidget().verticalScrollBar().maximum() > 0
        assert field(window, "layout.layout_type")[0].width() == wide
