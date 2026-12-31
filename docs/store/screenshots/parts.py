"""
Draws what the Store pictures are made of, into a work folder. See README.md.

    python docs/store/screenshots/parts.py <work folder>

Every sheet is a real one: made by the app's own engine from the sample and from a business
card, then turned into a picture.
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]

import fitz  # noqa: E402

from laydown.engine.data_model import (  # noqa: E402
    LayoutType, MarkItem, MarkType, NUP_AS_MANY_AS_FIT, NUP_CUSTOM, Orientation, Project,
)
from laydown.engine.impose import impose  # noqa: E402
from laydown.engine.utils import mm_to_pt as mm  # noqa: E402
from laydown.sample import write_sample  # noqa: E402

NIGHT, SEA, FOAM, CREAM, ORANGE, RUST = (
    tuple(int(code[i:i + 2], 16) / 255 for i in (0, 2, 4))
    for code in ("17324A", "2F6F8F", "A9CFD3", "F6EDDD", "D9822B", "B4502A"))


def business_card(path: str) -> str:
    """90 x 50 mm with 3 mm of bleed, for a potter who does not exist."""
    doc = fitz.open()
    page = doc.new_page(width=mm(96), height=mm(56))
    for name, file in (("B", "Inter-Bold.otf"), ("M", "Inter-Medium.otf")):
        page.insert_font(fontname=name, fontfile=os.path.join(HERE, "fonts", file))
    page.draw_rect(page.rect, color=None, fill=CREAM)
    for radius, colour in ((34, FOAM), (26, SEA), (18, NIGHT), (10, ORANGE)):
        page.draw_circle(fitz.Point(mm(96), mm(56)), mm(radius), color=None, fill=colour)
    page.insert_text(fitz.Point(mm(10), mm(17)), "Nora Blum", fontname="B", fontsize=17,
                     color=NIGHT)
    page.insert_text(fitz.Point(mm(10), mm(23)), "Bowls, cups and plates", fontname="M",
                     fontsize=8.5, color=SEA)
    page.insert_text(fitz.Point(mm(10), mm(46)), "Open on Saturdays", fontname="M",
                     fontsize=7.5, color=RUST)
    page.set_trimbox(fitz.Rect(mm(3), mm(3), mm(93), mm(53)))
    page.set_bleedbox(page.rect)
    doc.save(path, garbage=3, deflate=True)
    return path


def sheet(work: str, name: str, source: str, dpi: int = 170, sides=(0,), clip=None,
          **settings) -> None:
    project = Project(source_pdf_path=source)
    project.sheet.orientation = Orientation.LANDSCAPE
    project.source.bleed_mm = 3
    for target, value in settings.items():
        owner = project
        *path, last = target.split("__")
        for part in path:
            owner = getattr(owner, part)
        setattr(owner, last, value)
    out = os.path.join(work, f"{name}.pdf")
    impose(project, out)
    with fitz.open(out) as made:
        for side in sides:
            page = made[side]
            area = page.rect if clip is None else fitz.Rect(*(mm(v) for v in clip))
            page.get_pixmap(dpi=dpi, clip=area).save(
                os.path.join(work, f"{name}{side + 1 if len(sides) > 1 else ''}.png"))


def app_window(work: str) -> None:
    from look_at_languages import _prepare, unseen
    _prepare()
    os.environ["QT_SCALE_FACTOR"] = "2"
    from PyQt6.QtWidgets import QApplication

    from laydown.__main__ import _take_down
    from laydown.ui.language import use_language
    from laydown.ui.main_window import MainWindow

    app = QApplication([])
    use_language(app, "en")
    window = unseen(MainWindow())
    window.resize(1500, 900)
    window.show()
    window.open_sample()
    window._store.set("sheet.preset", "SRA3")
    window._store.set("marks", [MarkItem(MarkType.CROP_MARKS)])
    end = time.monotonic() + 6
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    window.grab().save(os.path.join(work, "window.png"))
    _take_down(window)


def main(work: str) -> None:
    os.makedirs(work, exist_ok=True)
    sample = write_sample(os.path.join(work, "sample.pdf"))
    card = business_card(os.path.join(work, "card.pdf"))
    with fitz.open(sample) as doc:
        for index, page in enumerate(doc, start=1):
            page.get_pixmap(dpi=170, clip=page.trimbox).save(
                os.path.join(work, f"page{index}.png"))
    crops = [MarkItem(MarkType.CROP_MARKS)]
    booklet = dict(layout__layout_type=LayoutType.BOOKLET, sheet__preset="SRA3", marks=crops)
    sheet(work, "booklet", sample, sides=(0, 1, 2, 3), **booklet)
    sheet(work, "corner", sample, dpi=900, sides=(3,), clip=(37, 14, 147, 76), **booklet)
    many = dict(layout__nup=NUP_AS_MANY_AS_FIT, layout__gutter_h_mm=6, layout__gutter_v_mm=6,
                sheet__preset="SRA3", marks=crops)
    # On the upright sheet the cards stand the right way up.
    sheet(work, "cards", card, dpi=230, sheet__orientation=Orientation.PORTRAIT,
          layout__layout_type=LayoutType.STEP_REPEAT, **many)
    sheet(work, "cards-wide", card, dpi=90, **{
        **many, "layout__layout_type": LayoutType.STEP_REPEAT, "layout__nup": NUP_CUSTOM,
        "layout__cols": 4, "layout__rows": 5})
    sheet(work, "tickets", sample, dpi=90, layout__layout_type=LayoutType.CUT_STACK,
          layout__nup=NUP_AS_MANY_AS_FIT, sheet__preset="A3", source__bleed_mm=0)
    sheet(work, "handout", sample, dpi=90, layout__nup=4, sheet__preset="A4",
          layout__gutter_h_mm=6, layout__gutter_v_mm=6, source__bleed_mm=0)
    app_window(work)


if __name__ == "__main__":
    main(sys.argv[1])
