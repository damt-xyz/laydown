"""
Everything between the files and the layout: several inputs, images, passwords, the
page steps added in 0.4.8, mirrored bleed, and the artwork inspection.
"""

import fitz
import pytest

from laydown.engine.data_model import (
    LayoutSettings, LayoutType, PreprocessorStep, PreprocessorType, Project, SheetSettings,
    SourceSettings, SplitDirection,
)
from laydown.engine.impose import impose_detailed
from laydown.engine.inspection import inspect_document
from laydown.engine.preflight import Severity, preflight
from laydown.engine.source import (
    PasswordNeeded, open_file, open_source, prepare, prepare_key,
)
from laydown.engine.utils import mm_to_pt, pt_to_mm

from tests.helpers import make_source_pdf, page_token


def tokens(doc):
    """The PGnnn number on every page, None for a page without one."""
    found = []
    for page in doc:
        mine = [w[4] for w in page.get_text("words") if w[4].startswith("PG")]
        found.append(int(mine[0][2:]) if mine else None)
    return found


def stepped(src, *steps):
    return Project(source_pdf_path=src, preprocessors=list(steps))


def png(path, w, h, dpi=None, colour=(200, 30, 30)):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False)
    pix.set_rect(pix.irect, colour)
    if dpi:
        pix.set_dpi(dpi, dpi)
    pix.save(path)
    return path


class TestSeveralFiles:
    def test_pages_follow_in_file_order(self, tmp_path):
        a = make_source_pdf(str(tmp_path / "a.pdf"), n_pages=3)
        b = make_source_pdf(str(tmp_path / "b.pdf"), n_pages=2)
        project = Project(source_pdf_path=a, extra_source_paths=[b])
        with prepare(project) as prepared:
            assert tokens(prepared.doc) == [1, 2, 3, 1, 2]

    def test_boxes_survive_the_merge(self, tmp_path):
        a = make_source_pdf(str(tmp_path / "a.pdf"), n_pages=1)
        b = make_source_pdf(str(tmp_path / "b.pdf"), n_pages=1, trim_inset_mm=10)
        with prepare(Project(source_pdf_path=a, extra_source_paths=[b])) as prepared:
            assert pt_to_mm(prepared.facts[1].trimbox.width) == pytest.approx(190, abs=0.1)
            assert prepared.facts[1].trimbox != prepared.facts[1].rect

    def test_the_files_on_disk_are_never_changed(self, tmp_path):
        import pathlib
        a = make_source_pdf(str(tmp_path / "a.pdf"), n_pages=3)
        before = pathlib.Path(a).read_bytes()
        project = stepped(a, PreprocessorStep(PreprocessorType.INSERT_BLANKS, blank_after="1"),
                          PreprocessorStep(PreprocessorType.ROTATE_PAGES))
        project.extra_source_paths = [a]
        prepare(project).close()
        assert pathlib.Path(a).read_bytes() == before


class TestImages:
    def test_an_image_prints_at_its_own_resolution(self, tmp_path):
        with open_file(png(str(tmp_path / "a.png"), 1240, 1754, dpi=150)) as doc:
            assert pt_to_mm(doc[0].rect.width) == pytest.approx(1240 / 150 * 25.4, abs=0.5)

    def test_an_image_without_one_is_taken_as_300_dpi(self, tmp_path):
        with open_file(png(str(tmp_path / "a.png"), 1240, 1754)) as doc:
            assert pt_to_mm(doc[0].rect.width) == pytest.approx(105, abs=0.5)
            pix = doc[0].get_pixmap()
            assert pix.pixel(pix.width // 2, pix.height // 2) == (200, 30, 30)

    def test_images_and_pdfs_mix(self, tmp_path):
        a = make_source_pdf(str(tmp_path / "a.pdf"), n_pages=1)
        b = png(str(tmp_path / "b.png"), 300, 300)
        with open_source(Project(source_pdf_path=b, extra_source_paths=[a])) as doc:
            assert tokens(doc) == [None, 1]


class TestPasswords:
    @pytest.fixture
    def locked(self, tmp_path):
        path = str(tmp_path / "locked.pdf")
        with fitz.open(make_source_pdf(str(tmp_path / "open.pdf"), n_pages=4)) as doc:
            doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="open", owner_pw="boss")
        return path

    def test_no_password_says_which_file(self, locked):
        with pytest.raises(PasswordNeeded, match="locked.pdf") as caught:
            open_file(locked)
        assert not caught.value.wrong

    def test_a_wrong_password_says_so(self, locked):
        with pytest.raises(PasswordNeeded) as caught:
            open_file(locked, "nope")
        assert caught.value.wrong

    def test_the_error_survives_a_trip_between_processes(self, locked):
        import pickle
        error = pickle.loads(pickle.dumps(PasswordNeeded(locked, wrong=True)))
        assert error.path == locked and error.wrong

    def test_an_unlocked_job_imposes_and_the_output_is_open(self, locked, out_path):
        project = Project(source_pdf_path=locked, source_passwords={locked: "open"})
        project.preprocessors = [PreprocessorStep(PreprocessorType.INSERT_BLANKS, blank_after="1")]
        impose_detailed(project, out_path())
        with fitz.open(out_path()) as doc:
            assert not doc.needs_pass
            assert page_token(1) in doc[0].get_text()

    def test_a_file_locked_only_against_editing_can_be_joined_too(self, tmp_path):
        # Opens without a password, but its contents are still encrypted.
        path = str(tmp_path / "owner.pdf")
        with fitz.open(make_source_pdf(str(tmp_path / "a.pdf"), n_pages=2)) as doc:
            doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="boss")
        other = make_source_pdf(str(tmp_path / "b.pdf"), n_pages=1)
        with prepare(Project(source_pdf_path=other, extra_source_paths=[path])) as prepared:
            assert tokens(prepared.doc) == [1, 1, 2]

    def test_a_locked_file_can_be_joined_with_others(self, locked, tmp_path):
        other = make_source_pdf(str(tmp_path / "b.pdf"), n_pages=1)
        project = Project(source_pdf_path=locked, extra_source_paths=[other],
                          source_passwords={locked: "open"})
        with prepare(project) as prepared:
            assert tokens(prepared.doc) == [1, 2, 3, 4, 1]


class TestSteps:
    def test_split_cuts_spreads_into_pages(self, tmp_path):
        doc = fitz.open()
        for i in (1, 3):
            page = doc.new_page(width=mm_to_pt(420), height=mm_to_pt(297))
            page.insert_text((mm_to_pt(100), 200), page_token(i))
            page.insert_text((mm_to_pt(310), 200), page_token(i + 1))
        src = str(tmp_path / "spreads.pdf")
        doc.save(src)
        with prepare(stepped(src, PreprocessorStep(PreprocessorType.SPLIT_PAGES))) as prepared:
            assert tokens(prepared.doc) == [1, 2, 3, 4]
            assert all(pt_to_mm(f.rect.width) == pytest.approx(210, abs=0.1)
                       for f in prepared.facts)

    def test_split_top_and_bottom_keeps_the_outer_bleed(self, tmp_path):
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=1, trim_inset_mm=10, bleed_mm=3)
        step = PreprocessorStep(PreprocessorType.SPLIT_PAGES,
                                split_direction=SplitDirection.TOP_BOTTOM)
        with prepare(stepped(src, step)) as prepared:
            top = prepared.facts[0]
            assert len(prepared) == 2
            assert pt_to_mm(top.trimbox.height) == pytest.approx(277 / 2, abs=0.1)
            assert pt_to_mm(top.trimbox.x0 - top.rect.x0) == pytest.approx(3, abs=0.1)

    def test_clone_repeats_each_page(self, tmp_path):
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=3)
        with prepare(stepped(src, PreprocessorStep(PreprocessorType.CLONE_PAGES, copies=3))) as p:
            assert tokens(p.doc) == [1, 1, 1, 2, 2, 2, 3, 3, 3]

    def test_cloned_pages_can_still_be_rotated(self, tmp_path):
        # Copies that shared one page object would be turned twice.
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=1)
        steps = (PreprocessorStep(PreprocessorType.CLONE_PAGES, copies=2),
                 PreprocessorStep(PreprocessorType.ROTATE_PAGES))
        with prepare(stepped(src, *steps)) as p:
            assert [pt_to_mm(f.rect.width) for f in p.facts] == pytest.approx([297, 297], abs=.1)

    def test_resize_makes_mixed_pages_one_size(self, tmp_path):
        doc = fitz.open()
        for w, h in ((210, 297), (215.9, 279.4), (105, 148)):
            doc.new_page(width=mm_to_pt(w), height=mm_to_pt(h)).insert_text((50, 50), "PG001")
        src = str(tmp_path / "mixed.pdf")
        doc.save(src)
        step = PreprocessorStep(PreprocessorType.RESIZE_PAGES,
                                resize_width_mm=148, resize_height_mm=210)
        with prepare(stepped(src, step)) as p:
            assert {(round(pt_to_mm(f.rect.width)), round(pt_to_mm(f.rect.height)))
                    for f in p.facts} == {(148, 210)}
            assert tokens(p.doc) == [1, 1, 1]

    @pytest.mark.parametrize("where,expected", [
        ("0", [None, 1, 2, 3]), ("1", [1, None, 2, 3]), ("3", [1, 2, 3, None]),
        ("0, 1,3", [None, 1, None, 2, 3, None]), ("2,2", [1, 2, None, None, 3]), ("", [1, 2, 3]),
    ])
    def test_blanks_go_after_the_original_numbers(self, tmp_path, where, expected):
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=3)
        with prepare(stepped(src, PreprocessorStep(
                PreprocessorType.INSERT_BLANKS, blank_after=where))) as p:
            assert tokens(p.doc) == expected

    @pytest.mark.parametrize("where", ["9", "-1", "one"])
    def test_an_impossible_blank_is_an_error_finding(self, tmp_path, where):
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=3)
        project = stepped(src, PreprocessorStep(PreprocessorType.INSERT_BLANKS, blank_after=where))
        with fitz.open(src) as doc:
            findings = preflight(project, doc)
        assert findings[0].severity is Severity.ERROR and "blank" in findings[0].message.lower()

    def test_inserted_blanks_impose(self, tmp_path, out_path):
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=6, w_mm=148, h_mm=210)
        project = stepped(src, PreprocessorStep(PreprocessorType.INSERT_BLANKS, blank_after="1,5"))
        project.layout = LayoutSettings(layout_type=LayoutType.BOOKLET)
        assert impose_detailed(project, out_path()).sheets == 4


class TestMakeBleed:
    def _quadrants(self, path):
        """An 80 x 50 card whose four corners are four colours, with no bleed."""
        doc = fitz.open()
        page = doc.new_page(width=mm_to_pt(80), height=mm_to_pt(50))
        w, h = page.rect.width / 2, page.rect.height / 2
        for x, y, c in ((0, 0, (1, 0, 0)), (w, 0, (0, 1, 0)),
                        (0, h, (0, 0, 1)), (w, h, (1, 1, 0))):
            page.draw_rect(fitz.Rect(x, y, x + w, y + h), color=None, fill=c)
        doc.save(path)
        return path

    def test_the_edges_continue_past_the_cut(self, tmp_path):
        src = self._quadrants(str(tmp_path / "card.pdf"))
        project = Project(source_pdf_path=src, source=SourceSettings(bleed_mm=3, make_bleed=True))
        with prepare(project) as p:
            facts = p.facts[0]
            assert pt_to_mm(facts.trimbox.width) == pytest.approx(80, abs=0.01)
            assert pt_to_mm(facts.rect.width) == pytest.approx(86, abs=0.01)
            pix = p.doc[0].get_pixmap(dpi=144, alpha=False)
            r, b = pix.width - 4, pix.height - 4
            assert pix.pixel(3, 3) == (255, 0, 0) and pix.pixel(r, 3) == (0, 255, 0)
            assert pix.pixel(3, b) == (0, 0, 255) and pix.pixel(r, b) == (255, 255, 0)

    def test_what_is_mirrored_is_the_edge(self, tmp_path):
        # A dot 1 mm inside the left edge must appear 1 mm outside it.
        doc = fitz.open()
        page = doc.new_page(width=mm_to_pt(80), height=mm_to_pt(50))
        page.draw_circle((mm_to_pt(1), mm_to_pt(20)), 1.2, color=None, fill=(0, 0, 0))
        src = str(tmp_path / "dot.pdf")
        doc.save(src)
        project = Project(source_pdf_path=src, source=SourceSettings(bleed_mm=3, make_bleed=True))
        with prepare(project) as p:
            pix = p.doc[0].get_pixmap(dpi=300, alpha=False)
            at = lambda x, y: pix.pixel(int(x / 25.4 * 300), int(y / 25.4 * 300))
            assert at(4, 23) == (0, 0, 0) and at(2, 23) == (0, 0, 0)
            assert at(3, 23) == (255, 255, 255)

    def test_a_page_with_enough_bleed_is_left_alone(self, tmp_path):
        src = make_source_pdf(str(tmp_path / "s.pdf"), n_pages=2, trim_inset_mm=10, bleed_mm=5)
        project = Project(source_pdf_path=src, source=SourceSettings(bleed_mm=3, make_bleed=True))
        with prepare(project) as p, fitz.open(src) as original:
            assert p.doc[0].read_contents() == original[0].read_contents()

    def test_it_satisfies_preflight(self, tmp_path):
        src = self._quadrants(str(tmp_path / "card.pdf"))
        project = Project(source_pdf_path=src, source=SourceSettings(bleed_mm=3))
        project.layout.nup = 1
        with fitz.open(src) as doc:
            assert any("carries" in f.message for f in preflight(project, doc))
            project.source.make_bleed = True
            assert not any("carries" in f.message for f in preflight(project, doc))


class TestInspection:
    def _findings(self, src, **layout):
        project = Project(source_pdf_path=src)
        project.sheet = SheetSettings(preset="A3")
        project.layout = LayoutSettings(**layout)
        with prepare(project) as prepared:
            return preflight(project, prepared=prepared, inspected=inspect_document(prepared.doc))

    def _photo(self, tmp_path, pixels, on_page=2, pages=3):
        doc = fitz.open()
        for i in range(pages):
            page = doc.new_page(width=mm_to_pt(148), height=mm_to_pt(210))
            if i + 1 == on_page:
                page.insert_image(fitz.Rect(20, 20, 164, 164),  # two inches
                                  filename=png(str(tmp_path / "p.png"), pixels, pixels))
        src = str(tmp_path / "photo.pdf")
        doc.save(src)
        return src

    def test_a_soft_picture_is_named_with_its_page_and_dpi(self, tmp_path):
        findings = self._findings(self._photo(tmp_path, 144))
        soft = [f for f in findings if "Low-resolution" in f.message]
        assert soft and soft[0].severity is Severity.WARNING
        assert "page 2" in soft[0].message and "72 dpi" in soft[0].message

    def test_a_sharp_picture_is_not(self, tmp_path):
        assert not [f for f in self._findings(self._photo(tmp_path, 700))
                    if "Low-resolution" in f.message]

    def test_the_printed_size_is_what_counts(self, tmp_path):
        # 200 dpi at full size, but Fit to cell enlarges an A6 page to over twice that.
        from laydown.engine.data_model import PageScaling
        doc = fitz.open()
        page = doc.new_page(width=mm_to_pt(105), height=mm_to_pt(148))
        page.insert_image(fitz.Rect(20, 20, 92, 92),
                          filename=png(str(tmp_path / "p.png"), 200, 200))
        src = str(tmp_path / "a6.pdf")
        doc.save(src)
        soft = lambda **kw: [f for f in self._findings(src, nup=1, **kw)
                             if "Low-resolution" in f.message]
        assert not soft()
        assert soft(scaling=PageScaling.FIT_TO_CELL)

    def test_rgb_pictures_are_a_note(self, tmp_path):
        rgb = [f for f in self._findings(self._photo(tmp_path, 700)) if "RGB" in f.message]
        assert rgb and rgb[0].severity is Severity.NOTE

    def test_unembedded_fonts_are_named(self, tmp_path):
        findings = self._findings(make_source_pdf(str(tmp_path / "s.pdf"), n_pages=2))
        fonts = [f for f in findings if "not embedded" in f.message]
        assert fonts and "Helvetica" in fonts[0].message

    def test_without_an_inspection_nothing_is_claimed(self, tmp_path):
        project = Project(source_pdf_path=self._photo(tmp_path, 144))
        with prepare(project) as prepared:
            assert not [f for f in preflight(project, prepared=prepared)
                        if "Low-resolution" in f.message]


class TestPrepareKey:
    def test_layout_changes_share_a_prepared_document(self, tmp_path):
        src = make_source_pdf(str(tmp_path / "s.pdf"))
        a, b = Project(source_pdf_path=src), Project(source_pdf_path=src)
        b.layout.nup, b.sheet.preset = 8, "A2"
        assert prepare_key(a) == prepare_key(b)

    def test_steps_and_file_changes_do_not(self, tmp_path):
        import os
        src = make_source_pdf(str(tmp_path / "s.pdf"))
        plain = Project(source_pdf_path=src)
        before = prepare_key(plain)
        assert prepare_key(stepped(src, PreprocessorStep(PreprocessorType.ROTATE_PAGES))) != before
        os.utime(src, (1, 1))
        assert prepare_key(plain) != before


class TestFilesFromTheWild:
    """Found by imposing the PDFs that come with other programs."""

    def test_a_crop_box_that_sticks_out_of_a_rotated_page(self, tmp_path, out_path):
        path = str(tmp_path / "odd.pdf")
        doc = fitz.open()
        page = doc.new_page(width=612, height=792)
        page.insert_text((250, 300), "PG001", fontsize=30)
        doc.xref_set_key(page.xref, "CropBox", "[187.8 28.3 528.1 735.6004]")
        doc.xref_set_key(page.xref, "TrimBox", "[-40 -40 700 900]")
        doc.xref_set_key(page.xref, "Rotate", "270")
        doc.save(path)
        impose_detailed(Project(source_pdf_path=path), out_path())
        with fitz.open(out_path()) as out:
            assert "PG001" in out[0].get_text()

    def test_a_tiny_page_does_not_fill_a_sheet_with_thousands(self, tmp_path):
        import time
        from laydown.engine.geometry import MAX_ACROSS
        from laydown.engine.impose import Job
        path = str(tmp_path / "tiny.pdf")
        doc = fitz.open()
        doc.new_page(width=4, height=4)
        doc.save(path)
        project = Project(source_pdf_path=path)
        project.layout = LayoutSettings(layout_type=LayoutType.STEP_REPEAT, nup=0)
        started = time.perf_counter()
        with prepare(project) as prepared:
            job = Job(project, prepared)
            job.draw_sheet(0, fitz.open())
        assert len(job.plan[0].placements) == MAX_ACROSS ** 2
        assert time.perf_counter() - started < 15

    def test_repeats_land_exactly_where_the_plan_says(self, tmp_path, out_path):
        # After the first, copies are the same drawing shifted. All of them must be there,
        # each in its own place, bleed included.
        src = make_source_pdf(str(tmp_path / "card.pdf"), n_pages=2, w_mm=95, h_mm=65,
                              trim_inset_mm=5, bleed_mm=3)
        project = Project(source_pdf_path=src, source=SourceSettings(bleed_mm=3))
        project.layout = LayoutSettings(layout_type=LayoutType.STEP_REPEAT, nup=0,
                                        double_sided=True, gutter_h_mm=6, gutter_v_mm=6)
        result = impose_detailed(project, out_path())
        with fitz.open(out_path()) as out:
            for side in range(2):
                spots = [fitz.Rect(w[:4]) for w in out[side].get_text("words")
                         if w[4] == page_token(side + 1)]
                assert len(spots) == len(result.placed[side]) > 4
                for page in result.placed[side]:
                    middle = (page.trim.tl + page.trim.br) / 2
                    # The token's middle is a few points off the page's, in whichever
                    # direction the page was turned.
                    near = [r for r in spots if abs((r.x0 + r.x1) / 2 - middle.x) < 9
                            and abs((r.y0 + r.y1) / 2 - middle.y) < 9]
                    assert len(near) == 1
