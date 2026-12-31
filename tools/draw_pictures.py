"""
Draws the pictures of the sample's pages that the start page and the tour animate.

    python tools/draw_pictures.py

Run it after changing laydown/sample.py. The window itself never opens a PDF, so it needs
them as pictures: one strip, page 1 to 8 from left to right, trimmed.
"""

import os
import sys
import tempfile

import fitz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from laydown.sample import PAGES, TRIM_H, TRIM_W, write_sample  # noqa: E402

WIDTH = 296   # of one page, in pixels: twice what the largest place on screen needs


def main() -> None:
    height = round(WIDTH * TRIM_H / TRIM_W)
    strip = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, WIDTH * PAGES, height), False)
    with tempfile.TemporaryDirectory() as folder:
        with fitz.open(write_sample(os.path.join(folder, "sample.pdf"))) as doc:
            for index, page in enumerate(doc):
                scale = WIDTH / page.trimbox.width
                picture = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=page.trimbox)
                picture.set_origin(index * WIDTH, 0)
                strip.copy(picture, fitz.IRect(index * WIDTH, 0, (index + 1) * WIDTH, height))
    target = os.path.join(ROOT, "laydown", "pictures", "pages.png")
    strip.save(target)
    print(f"{target}: {strip.width} x {strip.height}, {os.path.getsize(target) // 1024} KB")


if __name__ == "__main__":
    main()
