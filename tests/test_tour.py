"""
The tour: every step can really be done in the real window, and nothing of it is left.
"""

import os

import pytest
from PyQt6.QtCore import QRect

from laydown.engine.data_model import LayoutType
from laydown.sample import PAGES
from laydown.ui.hero import LENGTH, OPENINGS, SIDES, Hero, page_pictures
from laydown.ui.tour import CHAPTERS, STEPS

from tests.conftest import settled
from tests.helpers import make_source_pdf


@pytest.fixture
def tour(window, wait_for):
    window.resize(1280, 800)
    window.start_tour(first_run=True)
    window._tour.begin()
    wait_for(lambda: settled(window._canvas), "the sample")
    yield window._tour
    if window._tour is not None:
        window._tour.end(False)


class TestSteps:
    def test_it_walks_through_every_tab(self):
        assert [s.chapter for s in STEPS] == sorted(s.chapter for s in STEPS)
        assert {s.chapter for s in STEPS} == set(range(len(CHAPTERS)))

    @pytest.mark.parametrize("index", range(len(STEPS)), ids=[s.title for s in STEPS])
    def test_a_step_can_be_done_and_is_noticed(self, window, tour, wait_for, index):
        step = STEPS[index]
        tour.go(index)
        wait_for(lambda: settled(window._canvas), "the preview")
        assert tour._target_rect() is not None, "there is nothing to light up"
        if step.done is None:
            assert not tour.card.task_box.isVisible()
        else:
            assert not step.done(window, tour._start), "it is done before it began"
            assert step.task and step.result
            tour.card.next_button.click()                 # "Show me"
            wait_for(lambda: tour._done, "the step to be noticed")
            assert not tour.card.skip_button.isVisible()
        tour.card.next_button.click()
        assert tour.index == index + 1

    @pytest.mark.parametrize("size", [(960, 620), (1440, 900)])
    def test_the_card_never_covers_what_it_talks_about(self, window, tour, wait_for, size):
        window.resize(*size)
        for index, step in enumerate(STEPS):
            tour.go(index)
            wait_for(lambda: tour._move.state() == tour._move.State.Stopped, "the light")
            for done in (False, True):
                tour.card.set_done(step, done)
                tour._place()
                card = tour.card.geometry()
                assert QRect(0, 0, *size).contains(card), step.title
                assert not card.intersects(tour._light.toRect()), step.title

    def test_what_is_lit_can_be_clicked_and_the_rest_cannot(self, window, tour, wait_for):
        tour.go(3)
        wait_for(lambda: tour._move.state() == tour._move.State.Stopped, "the light")
        covered = tour.mask()
        assert not covered.contains(tour._light.toRect().center())
        assert not covered.contains(tour._canvas_rect().center())
        assert covered.contains(tour.card.geometry().center())
        assert covered.contains(window.menuBar().geometry().center())
        assert covered.contains(window._generate.mapTo(window, window._generate.rect().center()))


class TestComingAndGoing:
    def test_it_comes_once(self, window):
        window._settings.remove("tour_seen")
        window.start_tour_if_new()
        assert window._tour is not None
        window._tour.end(False)
        window.start_tour_if_new()
        assert window._tour is None

    def test_the_job_before_it_comes_back(self, window, wait_for, tmp_path):
        path = make_source_pdf(str(tmp_path / "mine.pdf"), n_pages=3)
        window.load_pdf(path)
        window._store.set("layout.nup", 4)
        window._tab_buttons[2].click()
        before = window._store.values()
        window.start_tour()
        window._tour.begin()
        assert window._files != [path]
        window._tour.go(6)
        window._tour._on_forward()
        window._tour.end(False)
        assert window._files == [path]
        assert window._store.values() == before
        assert window._stack.currentIndex() == 2
        window._undo()
        assert window._store.get("layout.nup") == 2, "undo goes back in the job, not the tour"

    def test_leaving_without_a_file_leaves_nothing_open(self, window):
        window.start_tour()
        window._tour.begin()
        window._tour.end(False)
        assert window._files == [] and window._view.currentWidget() is window._start_page

    def test_the_sample_can_be_kept(self, window):
        recent = list(window._recent)
        window.start_tour()
        window._tour.begin()
        window._tour.go(len(STEPS))
        assert window._tour.farewell.isVisible()
        window._tour.farewell.keep.emit()
        assert [os.path.basename(f) for f in window._files] == ["Laydown sample.pdf"]
        assert window._recent == recent, "the sample is no recent file"


class TestMovingPicture:
    def test_it_shows_what_the_booklet_really_does(self, window, wait_for):
        window.open_sample()
        wait_for(lambda: len(window._canvas._placed) == 4, "the sheets")
        real = tuple(tuple(p.page_number for p in sorted(
            window._canvas._placed[side], key=lambda p: p.trim.x0)) for side in range(4))
        assert real == SIDES
        assert [n for pair in OPENINGS for n in pair if n] == list(range(1, PAGES + 1))

    def test_every_moment_can_be_painted(self, qapp_):
        assert len(page_pictures()) == PAGES
        hero = Hero(236)
        hero.resize(460, 236)
        hero._timer.stop()
        seen = set()
        for i in range(60):
            hero.moment = LENGTH * i / 59
            seen.add(bytes(hero.grab().toImage().bits().asarray(1000)))
        assert hero.grab().toImage().width() > 0


class TestLanguages:
    def test_the_job_survives_a_change_of_language(self, window, wait_for, tmp_path):
        path = make_source_pdf(str(tmp_path / "mine.pdf"), n_pages=8)
        window.load_pdf(path)
        window._store.set("layout.layout_type", LayoutType.BOOKLET)
        window._tab_buttons[1].click()
        wait_for(lambda: settled(window._canvas), "the preview")
        try:
            window.change_language("ar")
            assert window.layoutDirection().name == "RightToLeft"
            assert window._files == [path]
            assert window._store.get("layout.layout_type") is LayoutType.BOOKLET
            assert window._stack.currentIndex() == 1
            wait_for(lambda: settled(window._canvas), "the preview, drawn again")
            assert window._generate.isEnabled()
            window._undo()
            assert window._store.get("layout.layout_type") is LayoutType.NUP
        finally:
            window.change_language("en")
        assert window.layoutDirection().name == "LeftToRight"
        assert window._undo is not None and window._store.can_redo()
