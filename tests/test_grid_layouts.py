"""
The grid layouts added in 0.4.8: as many as fit, step & repeat, cut & stack, and
printing on both sides.

Everything is checked on the output PDF — which token landed where — because a layout
that is right in the plan and wrong on paper is wrong.
"""

import fitz
import pytest

from laydown.engine.data_model import (
    LayoutSettings, LayoutType, NUP_AS_MANY_AS_FIT, NUP_CUSTOM, Orientation, Project,
    SheetSettings, SheetTurn, SourceSettings,
)
from laydown.engine.geometry import grid_for, layout_grid
from laydown.engine.impose import impose_detailed
from laydown.engine.utils import mm_to_pt, pt_to_mm

from tests.helpers import corner_token, page_token, word_centers


def a_project(src, *, preset="SRA3", orientation=Orientation.LANDSCAPE, margins=(5, 5, 5, 5),
              bleed=0.0, **layout):
    left, right, top, bottom = margins
    project = Project(source_pdf_path=src)
    project.source = SourceSettings(bleed_mm=bleed)
    project.sheet = SheetSettings(
        preset=preset, orientation=orientation, margin_left_mm=left, margin_right_mm=right,
        margin_top_mm=top, margin_bottom_mm=bottom)
    project.layout = LayoutSettings(**layout)
    return project


def imposed(project, path):
    result = impose_detailed(project, path)
    return fitz.open(path), result


def pages_on(doc, side):
    """Every page token on a side, in reading order, repeats included."""
    words = [w for w in doc[side].get_text("words") if w[4].startswith("PG")]
    words.sort(key=lambda w: (round(w[1] / 20), w[0]))
    return [int(w[4][2:]) for w in words]


class TestAsManyAsFit:
    def test_business_cards_fill_the_sheet_at_actual_size(self, source_pdf, out_path):
        # 440 x 310 mm printable: 85 x 55 cards fit 5 x 5 upright, or 8 x 3 on their side.
        src = source_pdf(n_pages=1, w_mm=85, h_mm=55)
        project = a_project(src, nup=NUP_AS_MANY_AS_FIT, layout_type=LayoutType.STEP_REPEAT)
        _, result = imposed(project, out_path())
        placed = result.placed[0]
        assert len(placed) == 25
        for p in placed:
            assert pt_to_mm(p.trim.width) == pytest.approx(85, abs=0.01)
            assert pt_to_mm(p.trim.height) == pytest.approx(55, abs=0.01)
            assert p.scale == pytest.approx(1.0)

    def test_the_block_is_centred_and_packed_at_the_gutter(self, source_pdf):
        project = a_project(source_pdf(w_mm=85, h_mm=55), nup=NUP_AS_MANY_AS_FIT,
                            gutter_h_mm=4, gutter_v_mm=6)
        grid = layout_grid(project, (mm_to_pt(85), mm_to_pt(55)))
        first, last = grid.cells[0], grid.cells[-1]
        assert pt_to_mm(first.x0) == pytest.approx(450 - pt_to_mm(last.x1))
        assert pt_to_mm(first.y0) == pytest.approx(320 - pt_to_mm(last.y1))
        assert pt_to_mm(grid.cells[1].x0 - first.x1) == pytest.approx(4)
        assert pt_to_mm(grid.cells[grid.cols].y0 - first.y1) == pytest.approx(6)

    def test_pages_go_on_their_side_when_more_fit(self, source_pdf, out_path):
        # 100 x 200 on A4 portrait (200 x 287 printable): 2 upright; 200 x 100 turned: 2 — a
        # tie stays upright. 90 x 190 turned gives 3.
        src = source_pdf(n_pages=3, w_mm=90, h_mm=190)
        project = a_project(src, preset="A4", orientation=Orientation.PORTRAIT,
                            nup=NUP_AS_MANY_AS_FIT)
        doc, result = imposed(project, out_path())
        assert len(doc) == 1 and len(result.placed[0]) == 3
        assert all(p.rotate == 90 for p in result.placed[0])
        assert {page_token(i) for i in (1, 2, 3)} <= set(word_centers(doc[0]))

    def test_exact_fits_survive_rounding(self):
        # Four 52.5 mm labels are exactly 210 mm; floating point must not lose one.
        project = a_project("", preset="A4", orientation=Orientation.PORTRAIT,
                            margins=(0, 0, 0, 0), nup=NUP_AS_MANY_AS_FIT)
        grid = layout_grid(project, (mm_to_pt(52.5), mm_to_pt(29.7)))
        assert (grid.cols, grid.rows) == (4, 10)

    def test_a_page_too_big_for_the_sheet_still_prints_once(self, source_pdf, out_path):
        src = source_pdf(n_pages=2, w_mm=600, h_mm=900)
        doc, result = imposed(a_project(src, nup=NUP_AS_MANY_AS_FIT), out_path())
        assert len(doc) == 2 and result.placed[0][0].scale < 1

    def test_mixed_sizes_get_cells_the_largest_page_fits(self, tmp_path, out_path):
        doc = fitz.open()
        for w, h in ((85, 55), (90, 50)):
            doc.new_page(width=mm_to_pt(w), height=mm_to_pt(h)).insert_text((20, 40), "X")
        src = str(tmp_path / "mixed.pdf")
        doc.save(src)
        _, result = imposed(a_project(src, nup=NUP_AS_MANY_AS_FIT), out_path())
        assert all(p.scale == pytest.approx(1.0) for p in result.placed[0])


class TestCustomGrid:
    def test_rows_and_columns_are_used(self):
        assert grid_for(LayoutSettings(nup=NUP_CUSTOM, rows=3, cols=7)) == (7, 3)

    def test_unset_rows_and_columns_mean_one(self):
        assert grid_for(LayoutSettings(nup=NUP_CUSTOM)) == (1, 1)


class TestStepAndRepeat:
    def test_every_page_fills_its_own_sheet(self, source_pdf, out_path):
        src = source_pdf(n_pages=3, w_mm=100, h_mm=70)
        doc, _ = imposed(a_project(src, layout_type=LayoutType.STEP_REPEAT, nup=8), out_path())
        assert [pages_on(doc, i) for i in range(len(doc))] == [[1] * 8, [2] * 8, [3] * 8]

    def test_repeating_does_not_repeat_the_artwork_in_the_file(self, tmp_path, out_path):
        import os
        import random
        rng = random.Random(1)
        source = fitz.open()
        page = source.new_page(width=mm_to_pt(100), height=mm_to_pt(70))
        for _ in range(60):  # enough incompressible text to dwarf the placement overhead
            text = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(400))
            page.insert_text((5, rng.uniform(10, 190)), text, fontsize=2)
        src = str(tmp_path / "heavy.pdf")
        source.save(src, deflate=True)
        one, many = out_path("one.pdf"), out_path("many.pdf")
        impose_detailed(a_project(src, layout_type=LayoutType.STEP_REPEAT, nup=1), one)
        impose_detailed(a_project(src, layout_type=LayoutType.STEP_REPEAT, nup=16), many)
        assert os.path.getsize(one) > 10_000
        assert os.path.getsize(many) < os.path.getsize(one) * 1.5


class TestCutAndStack:
    def test_the_piles_stack_in_page_order(self, source_pdf, out_path):
        src = source_pdf(n_pages=12, w_mm=100, h_mm=70)
        doc, _ = imposed(a_project(src, layout_type=LayoutType.CUT_STACK, nup=4), out_path())
        sheets = [pages_on(doc, i) for i in range(len(doc))]
        assert sheets == [[1, 4, 7, 10], [2, 5, 8, 11], [3, 6, 9, 12]]
        # The point of it: cut the pile, put the stacks on top of each other, done.
        assert [sheet[cell] for cell in range(4) for sheet in sheets] == list(range(1, 13))

    def test_a_short_last_pile_leaves_gaps_not_wrong_pages(self, source_pdf, out_path):
        src = source_pdf(n_pages=10, w_mm=100, h_mm=70)
        doc, _ = imposed(a_project(src, layout_type=LayoutType.CUT_STACK, nup=4), out_path())
        sheets = [pages_on(doc, i) for i in range(len(doc))]
        assert sheets == [[1, 4, 7, 10], [2, 5, 8], [3, 6, 9]]


def through_the_paper(point, sheet_w, sheet_h, turn):
    """Where a point on the back is, looking at the front."""
    if turn is SheetTurn.LEFT_RIGHT:
        return fitz.Point(sheet_w - point.x, point.y)
    return fitz.Point(point.x, sheet_h - point.y)


class TestDoubleSided:
    """Hold the sheet up to the light: page 2 must sit exactly behind page 1."""

    @pytest.mark.parametrize("turn", list(SheetTurn))
    @pytest.mark.parametrize("layout_type,nup", [
        (LayoutType.NUP, 4), (LayoutType.STEP_REPEAT, 6), (LayoutType.CUT_STACK, 4),
        (LayoutType.NUP, NUP_AS_MANY_AS_FIT),
    ])
    def test_every_back_is_behind_its_front(self, source_pdf, out_path, turn, layout_type, nup):
        src = source_pdf(n_pages=16, w_mm=85, h_mm=55)
        project = a_project(src, margins=(5, 25, 8, 14), layout_type=layout_type, nup=nup,
                            double_sided=True, sheet_turn=turn)
        doc, result = imposed(project, out_path())
        w, h = doc[0].rect.width, doc[0].rect.height
        assert len(doc) % 2 == 0
        for side in range(0, len(doc), 2):
            fronts, backs = result.placed[side], result.placed[side + 1]
            assert len(fronts) == len(backs)
            behind = {}
            for back in backs:
                a = through_the_paper(back.trim.tl, w, h, turn)
                b = through_the_paper(back.trim.br, w, h, turn)
                key = fitz.Rect(a, b).normalize()
                behind[tuple(round(v, 2) for v in key)] = back.page_number
            for front in fronts:
                key = tuple(round(v, 2) for v in front.trim)
                assert behind.get(key) == front.page_number + 1, (
                    f"page {front.page_number} does not have its back behind it")

    @pytest.mark.parametrize("turn", list(SheetTurn))
    @pytest.mark.parametrize("size", [(85, 55), (90, 190)])
    def test_both_sides_share_a_head(self, source_pdf, out_path, turn, size):
        # Cut a piece out and turn it like a page: the back must read upright. So the top
        # edges of both sides must be the same physical edge — also for pages that were
        # laid on their side to fit.
        src = source_pdf(n_pages=2, w_mm=size[0], h_mm=size[1])
        project = a_project(src, preset="A4", orientation=Orientation.PORTRAIT,
                            layout_type=LayoutType.STEP_REPEAT, nup=NUP_AS_MANY_AS_FIT,
                            double_sided=True, sheet_turn=turn)
        doc, result = imposed(project, out_path())
        w, h = doc[0].rect.width, doc[0].rect.height

        def top_direction(side, number, see_through):
            words = {x[4]: fitz.Point((x[0] + x[2]) / 2, (x[1] + x[3]) / 2)
                     for x in doc[side].get_text("words", clip=result.placed[side][0].trim)}
            top, bottom = words[corner_token(number, "TL")], words[corner_token(number, "BL")]
            if see_through:
                top, bottom = (through_the_paper(p, w, h, turn) for p in (top, bottom))
            d = top - bottom
            return ("x" if abs(d.x) > abs(d.y) else "y",
                    (d.x if abs(d.x) > abs(d.y) else d.y) > 0)

        assert top_direction(0, 1, False) == top_direction(1, 2, True)

    def test_an_odd_page_count_leaves_a_blank_back(self, source_pdf, out_path):
        src = source_pdf(n_pages=5, w_mm=85, h_mm=55)
        doc, result = imposed(a_project(src, nup=2, double_sided=True), out_path())
        assert [[p.page_number for p in side] for side in result.placed] == [
            [1, 3], [2, 4], [5], []]
        assert len(doc) == 4, "the blank back still has to go through the press"

    def test_sheet_numbers_count_paper_not_sides(self, source_pdf, out_path):
        from laydown.engine.data_model import MarkItem, MarkType
        project = a_project(source_pdf(n_pages=8, w_mm=85, h_mm=55), nup=2, double_sided=True,
                            margins=(10, 10, 10, 10))
        project.marks = [MarkItem(MarkType.TEXT_LABEL)]
        doc, _ = imposed(project, out_path())
        labels = [doc[i].get_text() for i in range(4)]
        assert "Sheet 1 of 2" in labels[0] and "Sheet 1 of 2" in labels[1]
        assert "Front" in labels[0] and "Back" in labels[1]
        assert "Sheet 2 of 2" in labels[2]


class TestBookletTurn:
    @pytest.mark.parametrize("turn", list(SheetTurn))
    def test_the_leaves_match_through_the_paper(self, source_pdf, out_path, turn):
        # A leaf is an odd page with the next even page behind it, whichever way the
        # sheet goes round, and even with unequal margins (which used to misregister).
        src = source_pdf(n_pages=8, w_mm=148, h_mm=210)
        project = a_project(src, preset="A3", margins=(5, 21, 5, 11),
                            layout_type=LayoutType.BOOKLET, sheet_turn=turn)
        doc, result = imposed(project, out_path())
        w, h = doc[0].rect.width, doc[0].rect.height
        for side in range(0, 4, 2):
            for front in result.placed[side]:
                match = [
                    b.page_number for b in result.placed[side + 1]
                    if abs(through_the_paper(b.trim.tl, w, h, turn).x
                           - (front.trim.x1 if turn is SheetTurn.LEFT_RIGHT
                              else front.trim.x0)) < 0.01]
                leaf = {front.page_number, *match}
                assert len(match) == 1 and min(leaf) % 2 == 1 and max(leaf) == min(leaf) + 1

    def test_tumbled_backs_are_upside_down_on_the_plate(self, source_pdf, out_path):
        src = source_pdf(n_pages=4, w_mm=148, h_mm=210)
        doc, result = imposed(a_project(src, preset="A3", layout_type=LayoutType.BOOKLET,
                                        sheet_turn=SheetTurn.TOP_BOTTOM), out_path())
        assert [p.rotate for p in result.placed[0]] == [0, 0]
        assert [p.rotate for p in result.placed[1]] == [180, 180]


class TestBleedInAGrid:
    def test_bleed_uses_the_empty_part_of_its_own_cell(self, tmp_path, out_path):
        # A card much smaller than its cell has bare paper all round. It used to get no
        # bleed at all wherever a neighbour existed, just because the gutter was 0.
        from tests.test_bleed_collision import MM, assert_pixel, colour_source, page_colour
        src = colour_source(str(tmp_path / "s.pdf"), 2, 85, 55, 3.0)
        project = a_project(src, preset="A4", margins=(0, 0, 0, 0), bleed=3.0, nup=2)
        doc, result = imposed(project, out_path())
        left = result.placed[0][0]
        y = (left.trim.y0 + left.trim.y1) / 2
        assert_pixel(doc[0], left.trim.x1 + 2 * MM, y, page_colour(1), "bleed on bare paper")

    @pytest.mark.parametrize("turn", list(SheetTurn))
    def test_bleed_never_reaches_a_neighbour_on_either_side(self, tmp_path, out_path, turn):
        from tests.test_bleed_collision import MM, assert_pixel, colour_source, page_colour
        src = colour_source(str(tmp_path / "s.pdf"), 4, 85, 55, 3.0)
        project = a_project(src, margins=(5, 25, 5, 15), bleed=3.0, nup=NUP_CUSTOM, rows=1,
                            cols=2, double_sided=True, sheet_turn=turn)
        project.layout.nup, project.layout.rows, project.layout.cols = NUP_AS_MANY_AS_FIT, 0, 0
        doc, result = imposed(project, out_path())
        for side in range(2):
            a, b = sorted(result.placed[side], key=lambda p: p.trim.x0)[:2]
            y = (a.trim.y0 + a.trim.y1) / 2
            assert_pixel(doc[side], a.trim.x1 - 1 * MM, y, page_colour(a.page_number), "own ink")
            assert_pixel(doc[side], b.trim.x0 + 1 * MM, y, page_colour(b.page_number), "own ink")


class TestCropMarksKeepOffNeighbours:
    def _cards(self, tmp_path, gutter):
        from laydown.engine.data_model import MarkItem, MarkType
        doc = fitz.open()
        page = doc.new_page(width=mm_to_pt(60), height=mm_to_pt(40))
        page.draw_rect(page.rect, color=None, fill=(1, 1, 0))
        src = str(tmp_path / "plain.pdf")
        doc.save(src)
        project = a_project(src, preset="A4", layout_type=LayoutType.STEP_REPEAT,
                            nup=NUP_AS_MANY_AS_FIT, gutter_h_mm=gutter, gutter_v_mm=gutter,
                            margins=(15, 15, 15, 15))
        project.marks = [MarkItem(MarkType.CROP_MARKS)]  # 3 mm offset + 5 mm long
        return project

    @pytest.mark.parametrize("gutter", [0, 2, 5, 12])
    def test_no_tick_lands_on_a_page(self, tmp_path, out_path, gutter):
        doc, result = imposed(self._cards(tmp_path, gutter), out_path())
        pix = doc[0].get_pixmap(dpi=200, alpha=False)
        s = 200 / 72
        for p in result.placed[0]:
            inside = fitz.IRect(int(p.trim.x0 * s) + 2, int(p.trim.y0 * s) + 2,
                                int(p.trim.x1 * s) - 2, int(p.trim.y1 * s) - 2)
            for x in range(inside.x0, inside.x1, 3):
                assert pix.pixel(x, inside.y0) == (255, 255, 0)
                assert pix.pixel(x, inside.y1) == (255, 255, 0)
            for y in range(inside.y0, inside.y1, 3):
                assert pix.pixel(inside.x0, y) == (255, 255, 0)
                assert pix.pixel(inside.x1, y) == (255, 255, 0)

    def test_the_outer_ticks_are_all_there(self, tmp_path, out_path):
        doc, result = imposed(self._cards(tmp_path, 0), out_path())
        left = min(p.trim.x0 for p in result.placed[0])
        pix = doc[0].get_pixmap(dpi=200, alpha=False)
        x = int((left - mm_to_pt(5)) * 200 / 72)
        for y in {round(v, 1) for p in result.placed[0] for v in (p.trim.y0, p.trim.y1)}:
            row = int(y * 200 / 72)
            assert any(pix.pixel(x, row + d)[0] < 200 for d in (-1, 0, 1)), "tick missing"
