"""
Imposition engine — renders a sheet plan into an output PDF.

Uses PyMuPDF show_pdf_page for vector-quality placement (zero rasterization).
Layout decisions live in :mod:`laydown.engine.geometry`; this module only turns
the plan it produces into pages.

:class:`Job` is the engine opened up: a prepared source plus its plan, able to draw any
one sheet. Export draws them all; the preview draws the ones on screen. Both go through
:meth:`Job.draw_sheet`, so what is on screen is what gets printed.
"""

import os
import tempfile
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import fitz

from laydown.engine.data_model import LayoutType, Project
from laydown.engine.geometry import (
    Sheet,
    bleed_caps,
    booklet_page_order,  # re-exported: callers import it from here
    clamped_clip,
    is_auto_grid,
    largest_page,
    layout_grid,
    margins_pt,
    place_page,
    sheet_plan,
    sheet_size_pt,
    source_boxes,
    source_page_box,
)
from laydown.engine.marks import draw_marks
from laydown.engine.preprocessors import append_content
from laydown.engine.source import Prepared, prepare
from laydown.engine.utils import parse_page_range
from laydown.i18n import tr

__all__ = [
    "impose", "impose_detailed", "impose_to_temp", "write_atomically", "is_same_file",
    "booklet_page_order",
    "ImposeResult", "Job", "PlacedPage",
]

#: Above this many objects, comparing them all for duplicates costs more than it saves:
#: MuPDF checks every pair, so a 2000-page book spent 8 s of a 14 s export on it.
_DEDUPLICATE_UP_TO = 12_000


@dataclass(frozen=True)
class PlacedPage:
    """Where one source page actually ended up on a sheet."""
    trim: fitz.Rect      # the cut line on the sheet — not the cell, which may be larger
    page_number: int     # 1-based, in the document as the preprocessors left it
    rotate: int = 0      # how far it was turned, anticlockwise
    scale: float = 1.0   # printed size / original size


@dataclass(frozen=True)
class ImposeResult:
    """
    What an imposition run produced.

    ``placed`` is the geometry the run actually used, handed back so callers that
    need to annotate the output (the preview overlay) can describe *this* run rather
    than recompute an opinion about it and quietly disagree.
    """
    sheets: int
    placed: List[List[PlacedPage]] = field(default_factory=list)


class Job:
    """
    A project bound to its prepared source: planned once, drawn sheet by sheet.

    The prepared source is borrowed, not owned — the preview keeps one across many
    settings changes — so whoever prepared it closes it.
    """

    def __init__(self, project: Project, prepared: Prepared):
        self.project = project
        self.prepared = prepared
        total = len(prepared)
        expr = project.layout.page_range.strip()
        self.page_indices = parse_page_range(expr, total) if expr else list(range(total))
        self.page_size = self._finished_size() if is_auto_grid(project.layout) else None
        self.plan: List[Sheet] = sheet_plan(project, self.page_indices, self.page_size)
        self.sheet_w, self.sheet_h = sheet_size_pt(project)
        paths = project.source_paths()
        name = os.path.basename(paths[0]) if paths else ""
        self.source_name = f"{name} + {len(paths) - 1} more" if len(paths) > 1 else name
        self.layout_info = self._describe_layout()

    def _finished_size(self) -> Optional[Tuple[float, float]]:
        boxes = [source_page_box(self.prepared.facts[i], self.project.source.box)
                 for i in self.page_indices]
        return largest_page([(b.width, b.height) for b in boxes])

    def _describe_layout(self) -> str:
        layout, preset = self.project.layout, self.project.sheet.preset
        if layout.layout_type == LayoutType.BOOKLET:
            return f"Booklet on {preset}"
        count = len(layout_grid(self.project, self.page_size).cells)
        if layout.layout_type == LayoutType.NUP:
            return f"{count}-Up on {preset}"
        return f"{layout.layout_type.value}, {count} per sheet on {preset}"

    def __len__(self) -> int:
        """Printed sides, which is pages in the output."""
        return len(self.plan)

    def place(self, index: int) -> List[Tuple[int, fitz.Rect, fitz.Rect, PlacedPage]]:
        """
        Exactly where each page of a side goes: (page index, clip, target, placed).
        """
        project, sheet = self.project, self.plan[index]
        allow_rotate = project.layout.auto_rotate or sheet.turned_pages
        result = []
        for placement in sheet.placements:
            place, clip = source_boxes(self.prepared.facts[placement.page_index], project.source)

            def fit(area: fitz.Rect):
                return place_page(
                    placement.cell, place, area, allow_rotate=allow_rotate,
                    scaling=project.layout.scaling,
                    turn=placement.turn, sideways=placement.sideways,
                    towards=placement.towards)

            target, trim, rotate = fit(clip)
            # Bleed is welcome on bare paper, but never over a neighbour's live area or
            # across a booklet fold. Each side is capped in sheet space and the clip
            # shrinks to match; the place box stays put, so the trim (and the marks that
            # follow it) do not move. The caps apply with no bleed too: there the clip
            # starts equal to the place box, and a negative fold cap — creep pushed the
            # trim past the fold — is the only thing that can cut in.
            clamped = clamped_clip(
                place, clip, trim, rotate, bleed_caps(project, sheet, placement, trim))
            if clamped != clip:
                clip = clamped
                target, trim, rotate = fit(clip)
            width = place.width if rotate % 180 == 0 else place.height
            result.append((placement.page_index, clip, target, PlacedPage(
                trim=trim, page_number=placement.page_index + 1, rotate=rotate,
                scale=trim.width / width if width else 1.0)))
        return result

    def draw_sheet(self, index: int, out_doc: fitz.Document) -> List[PlacedPage]:
        """Append one finished side to *out_doc*: artwork, then marks."""
        sheet = self.plan[index]
        page = out_doc.new_page(width=self.sheet_w, height=self.sheet_h)
        placed: List[PlacedPage] = []
        # A sheet of cards is one picture many times over. Placing it afresh each time
        # costs more the more there are; after the first, it is only drawn again shifted.
        drawn: Dict[tuple, Tuple[str, fitz.Rect]] = {}
        repeats: List[str] = []
        for page_index, clip, target, info in self.place(index):
            placed.append(info)
            if min(clip.width, clip.height, target.width, target.height) <= 0:
                continue
            key = (page_index, info.rotate, round(target.width, 3), round(target.height, 3),
                   *(round(v, 3) for v in clip))
            if key in drawn:
                name, first = drawn[key]
                repeats.append(f"q 1 0 0 1 {target.x0 - first.x0:.4f} "
                               f"{first.y0 - target.y0:.4f} cm /{name} Do Q")
                continue
            page.show_pdf_page(
                target, self.prepared.doc, page_index,
                clip=clip, rotate=info.rotate, keep_proportion=True, overlay=True,
            )
            # show_pdf_page names the page's forms fzFrm0, fzFrm1 … in order.
            drawn[key] = (f"fzFrm{len(drawn)}", target)
        if repeats:
            append_content(page, " ".join(repeats))

        ml, mr, mt, mb = margins_pt(self.project)
        if sheet.side == "Back":
            ml, mr = mr, ml  # seen from behind
        side = f" — {sheet.side}" if sheet.side else ""
        # Marks follow the trim rects, not the cells: a page whose proportions differ
        # from its cell is letterboxed inside it, and crop marks drawn on the cell would
        # sit off the page edge.
        draw_marks(
            page, self.project.marks, [p.trim for p in placed],
            self.sheet_w, self.sheet_h, ml, mr, mt, mb,
            sheet_num=sheet.number, total_sheets=sheet.total,
            filename=self.source_name,
            layout_info=self.layout_info + side,
            fold_x=sheet.fold_x,
        )
        return placed

    def write(
        self,
        output_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> ImposeResult:
        """Draw every side and save the result."""
        out_doc = fitz.open()
        placed: List[List[PlacedPage]] = []
        try:
            for index in range(len(self.plan)):
                if progress_callback:
                    progress_callback(index, len(self.plan))
                placed.append(self.draw_sheet(index, out_doc))
            if progress_callback:
                progress_callback(len(self.plan), len(self.plan))
            out_doc.set_metadata({
                "title": os.path.splitext(self.source_name)[0],
                "producer": "Laydown", "creator": "Laydown",
            })
            # Object streams stay off: they need PDF 1.5, and older RIPs do not read it.
            small = out_doc.xref_length() <= _DEDUPLICATE_UP_TO
            out_doc.save(output_path, garbage=4 if small else 2, deflate=True)
        finally:
            out_doc.close()
        return ImposeResult(sheets=len(self.plan), placed=placed)


# ──────────────────────────────────────────────────────
#  Imposition entry points
# ──────────────────────────────────────────────────────


def impose(
    project: Project,
    output_path: str,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> int:
    """
    Run the full pipeline: preprocess → plan → place → marks → save.

    Returns the number of output pages (sides) written.
    """
    return impose_detailed(project, output_path, progress_callback).sheets


def impose_detailed(
    project: Project,
    output_path: str,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> ImposeResult:
    """As :func:`impose`, but also reports the placement geometry it used."""
    with prepare(project) as prepared:
        return Job(project, prepared).write(output_path, progress_callback)


def write_atomically(
    job: Job,
    output_path: str,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> ImposeResult:
    """
    Write *job* so that *output_path* is either the finished PDF or untouched.

    Written beside the target first: a job that fails or is cancelled halfway must not
    leave a broken file where a good one was. Refuses to overwrite any of its inputs.
    """
    target = os.path.abspath(output_path)
    if any(is_same_file(target, source) for source in job.project.source_paths()):
        raise ValueError(tr("Cannot overwrite the source PDF — choose a different output file"))
    folder = os.path.dirname(target)
    if not os.path.isdir(folder):
        raise FileNotFoundError(tr("Directory does not exist: {folder}", folder=folder))
    handle, temporary = tempfile.mkstemp(
        prefix=f".{os.path.basename(target)}.", suffix=".tmp", dir=folder)
    os.close(handle)
    try:
        result = job.write(temporary, progress_callback)
        os.replace(temporary, target)
        return result
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


def is_same_file(a: str, b: str) -> bool:
    """True when both paths point at the same file, however they are written."""
    if not a or not b:
        return False
    try:
        return (os.path.normcase(os.path.realpath(a))
                == os.path.normcase(os.path.realpath(b)))
    except OSError:
        return False


def impose_to_temp(
    project: Project,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Tuple[str, ImposeResult]:
    """
    Impose to a temporary file and return (tmp_path, result).

    Caller is responsible for deleting the temp file.
    """
    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    tmp_path = tmp.name
    tmp.close()
    try:
        return tmp_path, impose_detailed(project, tmp_path, progress_callback)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
