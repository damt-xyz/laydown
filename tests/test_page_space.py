"""
What a PDF reader shows is what gets imposed — however the page says it.

Up to 0.4.7 a page cropped in Acrobat lost most of its artwork: its boxes were measured
from the uncropped page and compared with the cropped one. If it was also rotated, the
job failed. Here every combination of crop, rotation and page origin is imposed and
compared, pixel by pixel, with the page as a reader draws it.
"""

import fitz
import pytest

from laydown.engine.data_model import (
    LayoutSettings, Orientation, PreprocessorStep, PreprocessorType, Project, SheetSettings,
    SourceBox, SourceSettings,
)
from laydown.engine.impose import impose
from laydown.engine.source import prepare
from laydown.engine.utils import pt_to_mm

CROP = (110, 90, 410, 540)   # in the file's own coordinates, from the bottom left


def make_page(path, rotation=0, crop=None, origin=(0, 0), trim=None, inherited=False):
    """
    A page with a different colour in every corner of the crop and more artwork outside.
    """
    ox, oy = origin
    doc = fitz.open()
    page = doc.new_page(width=500, height=700)
    x0, y0, x1, y1 = CROP
    ops = ["0.9 0.9 0.9 rg -50 -50 700 900 re f"]
    for x, y, colour in ((x0, y0, "1 0 0"), (x1 - 60, y0, "0 1 0"),
                         (x0, y1 - 60, "0 0 1"), (x1 - 60, y1 - 60, "1 1 0")):
        ops.append(f"{colour} rg {x} {y} 60 60 re f")
    ops.append(f"0 0 0 rg {x0 + 100} {y0 + 200} 30 90 re f")
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, (f"q 1 0 0 1 {ox} {oy} cm " + " ".join(ops) + " Q").encode())
    doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
    doc.xref_set_key(page.xref, "MediaBox", f"[{ox} {oy} {ox + 500} {oy + 700}]")

    def box(r):
        return f"[{r[0] + ox} {r[1] + oy} {r[2] + ox} {r[3] + oy}]"

    if crop:
        holder = int(doc.xref_get_key(page.xref, "Parent")[1].split()[0]) if inherited else page.xref
        doc.xref_set_key(holder, "CropBox", box(crop))
    if trim:
        doc.xref_set_key(page.xref, "TrimBox", box(trim))
    doc.xref_set_key(page.xref, "Rotate", str(rotation))
    doc.save(path)
    doc.close()
    return path


def as_shown(path):
    with fitz.open(path) as doc:
        return doc[0].get_pixmap(dpi=72, alpha=False), doc[0].rect


def as_imposed(path, out, box=SourceBox.TRIM, steps=()):
    """The page alone on a sheet of its own size, at 100 %."""
    project = Project(source_pdf_path=path, source=SourceSettings(box=box),
                      preprocessors=list(steps))
    with prepare(project) as prepared:
        from laydown.engine.geometry import source_page_box
        size = source_page_box(prepared.facts[0], box)
    project.sheet = SheetSettings(
        preset="Custom", custom_width_mm=pt_to_mm(size.width),
        custom_height_mm=pt_to_mm(size.height),
        orientation=Orientation.LANDSCAPE if size.width > size.height else Orientation.PORTRAIT,
        margin_top_mm=0, margin_bottom_mm=0, margin_left_mm=0, margin_right_mm=0)
    project.layout = LayoutSettings(nup=1)
    impose(project, out)
    with fitz.open(out) as doc:
        return doc[0].get_pixmap(dpi=72, alpha=False)


def assert_same_picture(a, b):
    assert abs(a.width - b.width) <= 1 and abs(a.height - b.height) <= 1, (
        f"{a.width}x{a.height} became {b.width}x{b.height}")
    wrong = [(x, y) for x in range(2, min(a.width, b.width) - 2, 5)
             for y in range(2, min(a.height, b.height) - 2, 5)
             if max(abs(p - q) for p, q in zip(a.pixel(x, y), b.pixel(x, y))) > 40]
    # Antialiased edges may differ; whole areas may not.
    total = (min(a.width, b.width) // 5) * (min(a.height, b.height) // 5)
    assert len(wrong) < total * 0.02, f"{len(wrong)} of {total} samples differ"


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [None, CROP], ids=["uncropped", "cropped"])
@pytest.mark.parametrize("origin", [(0, 0), (40, -25)], ids=["at 0,0", "offset"])
class TestEveryKindOfPage:
    def test_it_is_imposed_as_a_reader_shows_it(self, tmp_path, out_path, rotation, crop, origin):
        src = make_page(str(tmp_path / "p.pdf"), rotation, crop, origin)
        assert_same_picture(as_shown(src)[0], as_imposed(src, out_path()))

    def test_also_after_being_turned_by_a_step(self, tmp_path, out_path, rotation, crop, origin):
        src = make_page(str(tmp_path / "p.pdf"), rotation, crop, origin)
        turned = make_page(str(tmp_path / "t.pdf"), (rotation + 90) % 360, crop, origin)
        step = PreprocessorStep(PreprocessorType.ROTATE_PAGES)
        assert_same_picture(as_shown(turned)[0], as_imposed(src, out_path(), steps=[step]))

    def test_the_trim_box_is_found(self, tmp_path, out_path, rotation, crop, origin):
        trim = (150, 130, 370, 500)
        src = make_page(str(tmp_path / "p.pdf"), rotation, crop, origin, trim=trim)
        only_trim = make_page(str(tmp_path / "t.pdf"), rotation, trim, origin)
        assert_same_picture(as_shown(only_trim)[0], as_imposed(src, out_path()))

    def test_the_media_box_is_everything(self, tmp_path, out_path, rotation, crop, origin):
        src = make_page(str(tmp_path / "p.pdf"), rotation, crop, origin)
        everything = make_page(str(tmp_path / "e.pdf"), rotation, None, origin)
        assert_same_picture(as_shown(everything)[0],
                            as_imposed(src, out_path(), box=SourceBox.MEDIA))

    @pytest.mark.parametrize("kind", [
        PreprocessorType.CLONE_PAGES, PreprocessorType.SCALE_PAGES])
    def test_the_crop_survives_steps_that_copy_pages(
            self, tmp_path, out_path, rotation, crop, origin, kind):
        src = make_page(str(tmp_path / "p.pdf"), rotation, crop, origin, trim=(150, 130, 370, 500))
        step = PreprocessorStep(kind, scale_factor=1.0001)
        assert_same_picture(as_shown(src)[0], as_imposed(
            src, out_path(), box=SourceBox.CROP, steps=[step]))


class TestOddities:
    def test_a_crop_box_set_for_the_whole_document(self, tmp_path, out_path):
        src = make_page(str(tmp_path / "p.pdf"), 90, CROP, inherited=True)
        assert as_shown(src)[1].width == 450
        assert_same_picture(as_shown(src)[0], as_imposed(src, out_path()))

    def test_artwork_hidden_by_the_crop_serves_as_bleed(self, tmp_path):
        # It is real artwork, right where bleed is needed.
        from laydown.engine.preflight import preflight
        src = make_page(str(tmp_path / "p.pdf"), 0, CROP)
        project = Project(source_pdf_path=src, source=SourceSettings(bleed_mm=3))
        project.layout.nup = 1
        with fitz.open(src) as doc:
            assert not [f for f in preflight(project, doc) if "carries" in f.message]

    def test_an_art_box_of_the_files_own_is_ignored(self, tmp_path, out_path):
        # Illustrator writes one around the artwork. It must not pass for the crop.
        src = make_page(str(tmp_path / "p.pdf"))
        with fitz.open(src) as doc:
            doc[0].set_artbox(fitz.Rect(50, 50, 120, 120))
            doc.save(str(tmp_path / "art.pdf"))
        assert_same_picture(as_shown(src)[0], as_imposed(
            str(tmp_path / "art.pdf"), out_path(), box=SourceBox.CROP))
