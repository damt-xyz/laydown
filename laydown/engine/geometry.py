"""
Placement geometry — the single answer to "what goes where on which sheet".

Both the imposition engine and the preview overlay need this. They used to work it
out separately, which meant the magenta overlay could quietly disagree with the
printed result; everything now plans through :func:`sheet_plan`.

Two rects matter for every placed page and they are not the same:

* **place box** — the box that is fitted to the cell. Normally the TrimBox: the
  finished, cut page. This is what crop marks must mark.
* **clip box** — the area actually drawn, which is the place box plus any bleed.
  It deliberately spills outside the cell so a slightly-off cut still hits ink.

All rects are PDF points in PyMuPDF's top-left coordinate space.
"""

from dataclasses import dataclass, replace
from typing import List, Optional, Sequence, Tuple
import math

import fitz

from laydown.engine.data_model import (
    BookletMode,
    LayoutSettings,
    LayoutType,
    NUP_AS_MANY_AS_FIT,
    NUP_CUSTOM,
    PageScaling,
    Project,
    SheetTurn,
    SourceBox,
    SourceSettings,
)
from laydown.engine.utils import mm_to_pt
from laydown.i18n import tr


# ── sheet-level geometry ─────────────────────────────

def sheet_size_pt(project: Project) -> Tuple[float, float]:
    """(width, height) of the press sheet in points."""
    w_mm, h_mm = project.sheet.sheet_size_mm()
    return mm_to_pt(w_mm), mm_to_pt(h_mm)


def margins_pt(project: Project) -> Tuple[float, float, float, float]:
    """(left, right, top, bottom) margins in points."""
    s = project.sheet
    return (
        mm_to_pt(s.margin_left_mm),
        mm_to_pt(s.margin_right_mm),
        mm_to_pt(s.margin_top_mm),
        mm_to_pt(s.margin_bottom_mm),
    )


# Convenience grids for the plain "N pages per sheet" choice. Anything not listed
# here is expressed by setting rows/cols directly.
_NUP_GRIDS = {1: (1, 1), 2: (2, 1), 4: (2, 2), 6: (3, 2), 8: (4, 2), 9: (3, 3), 16: (4, 4)}


def grid_for(layout) -> Tuple[int, int]:
    """(cols, rows) for an N-Up layout."""
    if layout.rows and layout.cols:
        if layout.rows < 1 or layout.cols < 1:
            raise ValueError(
                f"rows and cols must be at least 1, got {layout.rows}×{layout.cols}")
        return layout.cols, layout.rows
    if layout.nup == NUP_CUSTOM:
        return max(1, layout.cols), max(1, layout.rows)
    try:
        return _NUP_GRIDS[layout.nup]
    except KeyError:
        raise ValueError(
            f"nup must be one of {sorted(_NUP_GRIDS)} (or set rows/cols explicitly, or "
            f"{NUP_AS_MANY_AS_FIT} for as many as fit), "
            f"got {layout.nup}"
        ) from None


def cell_grid(project: Project, cols: int, rows: int) -> List[fitz.Rect]:
    """The cols×rows cells of a sheet, in reading order."""
    sheet_w, sheet_h = sheet_size_pt(project)
    ml, mr, mt, mb = margins_pt(project)
    gh = mm_to_pt(project.layout.gutter_h_mm)
    gv = mm_to_pt(project.layout.gutter_v_mm)

    cell_w = (sheet_w - ml - mr - (cols - 1) * gh) / cols
    cell_h = (sheet_h - mt - mb - (rows - 1) * gv) / rows
    if cell_w <= 0 or cell_h <= 0:
        raise ValueError(tr("Margins/gutters too large for sheet size"))

    cells = []
    for i in range(cols * rows):
        col, row = i % cols, i // cols
        x0 = ml + col * (cell_w + gh)
        y0 = mt + row * (cell_h + gv)
        cells.append(fitz.Rect(x0, y0, x0 + cell_w, y0 + cell_h))
    return cells


@dataclass(frozen=True)
class Grid:
    """The cells of a grid layout, and whether its pages lie on their side."""
    cols: int
    rows: int
    cells: List[fitz.Rect]
    turned: bool = False


def is_auto_grid(layout: LayoutSettings) -> bool:
    """Whether the grid is worked out from the page size ("as many as fit")."""
    return (layout.layout_type != LayoutType.BOOKLET
            and layout.nup == NUP_AS_MANY_AS_FIT
            and not (layout.rows and layout.cols))


#: Most rows or columns an automatic grid makes. A stray page a few points wide would
#: otherwise be laid out a hundred thousand times on one sheet.
MAX_ACROSS = 50


def _count_across(space: float, size: float, gap: float) -> int:
    if size <= 0:
        return 0
    # The epsilon forgives rounding in the source: four 52.5 mm labels do fit 210 mm.
    return min(MAX_ACROSS, max(0, int(math.floor((space + gap) / (size + gap) + 1e-3))))


def layout_grid(
    project: Project,
    page_size: Optional[Tuple[float, float]] = None,
) -> Grid:
    """
    The grid a sheet is divided into.

    A named or custom grid splits the printable area evenly. "As many as fit" works
    the other way round: cells are exactly the size of the page, packed at the gutter
    distance and centred on the printable area, upright or on their side — whichever
    holds more. That is how cards and labels are ganged, so one cut serves two pieces.

    *page_size* is the finished page in points; only the automatic grid needs it.
    """
    layout = project.layout
    if not is_auto_grid(layout):
        cols, rows = grid_for(layout)
        return Grid(cols, rows, cell_grid(project, cols, rows))

    area = cell_grid(project, 1, 1)[0]  # the printable area; raises if there is none
    if not page_size:
        return Grid(1, 1, [area])

    gh, gv = mm_to_pt(layout.gutter_h_mm), mm_to_pt(layout.gutter_v_mm)
    pw, ph = page_size
    upright = (_count_across(area.width, pw, gh), _count_across(area.height, ph, gv))
    sideways = (_count_across(area.width, ph, gh), _count_across(area.height, pw, gv))
    turned = sideways[0] * sideways[1] > upright[0] * upright[1]
    cols, rows = sideways if turned else upright
    if cols * rows == 0:
        # Bigger than the sheet either way: one page, shrunk to fit like any other.
        return Grid(1, 1, [area])

    w, h = (ph, pw) if turned else (pw, ph)
    x0 = area.x0 + (area.width - cols * w - (cols - 1) * gh) / 2
    y0 = area.y0 + (area.height - rows * h - (rows - 1) * gv) / 2
    cells = [
        fitz.Rect(x0 + c * (w + gh), y0 + r * (h + gv),
                  x0 + c * (w + gh) + w, y0 + r * (h + gv) + h)
        for r in range(rows) for c in range(cols)
    ]
    return Grid(cols, rows, cells, turned)


# ── source boxes ─────────────────────────────────────

def _raw_box(page, which: SourceBox) -> fitz.Rect:
    """
    The requested box in ``page.rect``'s space, where the page is actually seen.

    For :class:`~laydown.engine.pages.PageFacts` it already is. PyMuPDF's own getters
    report unrotated coordinates measured from the media box, so for a bare fitz.Page the
    crop's corner has to be taken off and the rotation put on.
    """
    if which == SourceBox.MEDIA:
        box = page.mediabox
    elif which == SourceBox.CROP:
        box = page.cropbox
    elif which == SourceBox.BLEED:
        box = page.bleedbox
    else:
        box = page.trimbox
    if getattr(page, "normalised", False):
        return box

    if which == SourceBox.MEDIA:
        box = fitz.Rect(box.x0, 0, box.x1, box.height)
    corner = page.cropbox.tl
    return (box + (-corner.x, -corner.y, -corner.x, -corner.y)) * page.rotation_matrix


def source_page_box(page, which: SourceBox) -> fitz.Rect:
    """The box that gets imposed, clipped to the page; the whole page if it is unusable."""
    box = _raw_box(page, which) & page.rect
    return fitz.Rect(page.rect) if box.is_empty else box


def source_boxes(page, source: SourceSettings) -> Tuple[fitz.Rect, fitz.Rect]:
    """
    Return (place_box, clip_box) for *page* (a fitz.Page, or its PageFacts).

    PDF defines TrimBox/BleedBox to default to the CropBox, and PyMuPDF honours that,
    so asking for the TrimBox of a plain PDF that has none simply yields the whole
    page — which is why TrimBox is a safe default rather than a risky one.
    """
    box = source_page_box(page, source.box)
    if source.bleed_mm <= 0:
        return box, box

    b = mm_to_pt(source.bleed_mm)
    clip = fitz.Rect(box.x0 - b, box.y0 - b, box.x1 + b, box.y1 + b) & page.rect
    if clip.is_empty:
        return box, box
    return box, clip


# ── fitting a page into a cell ───────────────────────

def fitted_rect(
    cell: fitz.Rect,
    width: float,
    height: float,
    max_scale: float = math.inf,
    towards: int = 0,
) -> fitz.Rect:
    """Where a width×height box lands inside *cell*, fitted and centred.

    *towards* puts it against the left (-1) or right (1) side instead: the pages of a
    booklet meet at the fold, however much paper is left over around them.

    *max_scale* caps how far the box may be *enlarged* to fill the cell: 1.0
    keeps it at actual size, shrinking only when it doesn't fit, while the
    default of no cap fills the cell in both directions.
    """
    scale = min(cell.width / width, cell.height / height, max_scale)
    w, h = width * scale, height * scale
    x0 = cell.x0 + (cell.width - w) * (1 + towards) / 2
    y0 = cell.y0 + (cell.height - h) / 2
    return fitz.Rect(x0, y0, x0 + w, y0 + h)


def _sides_on_sheet(sides, rotate: int):
    """
    Per-side values of a source page (left, top, right, bottom), as they fall on the
    sheet once the page is turned by *rotate*.

    show_pdf_page's quarter turn sends the source's top edge to the left of the sheet
    and its right edge to the top (verified against output, not assumed), so each
    quarter turn shifts the four sides along by one.
    """
    k = (rotate // 90) % 4
    return tuple(sides[k:]) + tuple(sides[:k])


def _sides_on_source(sides, rotate: int):
    """The inverse of :func:`_sides_on_sheet`."""
    return _sides_on_sheet(sides, 360 - rotate)


def place_page(
    cell: fitz.Rect,
    place: fitz.Rect,
    clip: fitz.Rect,
    allow_rotate: bool = False,
    scaling: PageScaling = PageScaling.ACTUAL_SIZE,
    turn: int = 0,
    sideways: int = 90,
    towards: int = 0,
) -> Tuple[fitz.Rect, fitz.Rect, int]:
    """
    Work out where to draw so that *place* lands inside the cell.

    Returns (target, trim, rotate):

    * *target* — the rect to hand ``show_pdf_page``. It is sized for the clip, so
      bleed deliberately spills outside the cell.
    * *trim* — where the place box ends up on the sheet. This is what crop marks
      must follow: a page whose proportions don't match its cell is letterboxed
      inside it, and marking the cell instead is how you get crop marks that miss
      the paper.
    * *rotate* — 0 or *sideways* (the quarter turn for a page laid on its side: 90,
      or 270 on the back of a sheet so both sides share a head), plus *turn* (0 or
      180: the back of a tumbled sheet is imposed upside down). With *allow_rotate*, a page is turned a quarter turn
      when that fills its cell better (Fit to cell) or when it avoids or reduces
      shrinking (Actual size, which prefers upright on a tie), which is what lets
      landscape artwork sit on a portrait sheet without the operator
      pre-rotating the file.
    * *scaling* — how the page is sized, from ``layout.scaling`` (default ACTUAL_SIZE).
    """
    if scaling is None:
        scaling = PageScaling.ACTUAL_SIZE
    actual = scaling == PageScaling.ACTUAL_SIZE

    rotate = 0
    if allow_rotate:
        upright = min(cell.width / place.width, cell.height / place.height)
        turned = min(cell.width / place.height, cell.height / place.width)
        if actual:
            # Turning must pay its way: a page is turned only when that avoids
            # or reduces shrinking, so one that already fits upright stays put.
            upright, turned = min(upright, 1.0), min(turned, 1.0)
        if turned > upright:
            rotate = sideways

    pw, ph = (place.width, place.height) if rotate == 0 else (place.height, place.width)
    trim = fitted_rect(cell, pw, ph, 1.0 if actual else math.inf, towards)
    rotate = (rotate + turn) % 360
    if clip == place:
        return trim, trim, rotate

    scale = trim.width / pw
    # Bleed margins around the place box, in source space, then as the sheet sees them.
    left, top, right, bottom = _sides_on_sheet((
        place.x0 - clip.x0, place.y0 - clip.y0,
        clip.x1 - place.x1, clip.y1 - place.y1), rotate)

    target = fitz.Rect(
        trim.x0 - left * scale, trim.y0 - top * scale,
        trim.x1 + right * scale, trim.y1 + bottom * scale,
    )
    return target, trim, rotate


def target_rect(
    cell: fitz.Rect,
    place: fitz.Rect,
    clip: fitz.Rect,
    scaling: PageScaling = PageScaling.ACTUAL_SIZE,
) -> Tuple[fitz.Rect, fitz.Rect]:
    """(target, trim) without rotation. Thin wrapper kept for callers that never turn pages."""
    target, trim, _ = place_page(cell, place, clip, allow_rotate=False, scaling=scaling)
    return target, trim


def clamped_clip(
    place: fitz.Rect,
    clip: fitz.Rect,
    trim: fitz.Rect,
    rotate: int,
    caps: Tuple[float, float, float, float],
) -> fitz.Rect:
    """
    The clip with each side's bleed reduced to its cap, still in source space.

    *caps* is (left, top, right, bottom) in **sheet** points, the same order
    :func:`place_page` expands the target. A side keeps its current margin
    unless the cap is smaller; a negative cap therefore cuts into the place
    box, which is how a crept page is clipped at a fold. The place box itself
    never moves, so the trim rect — and the crop marks that follow it — are
    unaffected.

    This also runs with no bleed, where the clip starts equal to the place
    box: every margin is zero, so only a negative cap (creep past the fold)
    changes anything.
    """
    if all(c == math.inf for c in caps):
        return clip

    pw = place.width if rotate % 180 == 0 else place.height
    scale = trim.width / pw
    margins = _sides_on_sheet((
        place.x0 - clip.x0, place.y0 - clip.y0,
        clip.x1 - place.x1, clip.y1 - place.y1), rotate)
    left, top, right, bottom = _sides_on_source(tuple(
        min(margin * scale, cap) / scale for margin, cap in zip(margins, caps)), rotate)
    return fitz.Rect(
        place.x0 - left, place.y0 - top, place.x1 + right, place.y1 + bottom)


# ── page ordering ────────────────────────────────────

def _saddle_positions(m: int) -> List[Tuple[int, int]]:
    """
    Nesting order for *m* slots (a multiple of 4), as (left, right) slot positions.

    Facing slots always sum to m-1 — that is what makes a folded signature read in
    order once it is nested and stapled through the fold.
    """
    result = []
    lo, hi = 0, m - 1
    while lo < hi:
        result.append((hi, lo))
        lo += 1
        hi -= 1
        result.append((lo, hi))
        lo += 1
        hi -= 1
    return result


def padded_slots(n: int, fillers_in_middle: bool = False) -> List[int]:
    """
    Page slots for a booklet of *n* pages, padded to a multiple of four with -1.

    A folded sheet always carries four pages, so a booklet's length is rounded up.
    By default the blanks land at the end (a blank back cover). fillers_in_middle
    puts them in the centre instead, which keeps the back cover printed. Blanks go
    in the centre in pairs only: an odd blank there would push every later page to
    the other side of the spread. The odd one sits just before the back cover, so
    every interior page keeps its left/right side.
    """
    padded = ((n + 3) // 4) * 4
    blanks = padded - n
    slots = list(range(n))
    if not blanks:
        return slots
    if fillers_in_middle:
        pairs, odd = blanks - blanks % 2, blanks % 2
        mid = max(1, n // 2)  # page 0 is the front cover — it always comes first
        slots = slots[:mid] + [-1] * pairs + slots[mid:]
        if odd:
            # A one-page document has no separate back cover; pad the end.
            at = len(slots) - 1 if n > 1 else len(slots)
            slots.insert(at, -1)
        return slots
    return slots + [-1] * blanks


def signature_groups(n: int, layout) -> List[List[int]]:
    """
    Split the padded slots into signatures — the units that get folded together.

    Saddle stitch nests the whole document as one signature. Perfect binding folds
    fixed-size signatures separately and gathers them, so each is nested on its own.
    """
    slots = padded_slots(n, layout.fillers_in_middle)
    if layout.booklet_mode != BookletMode.PERFECT_BOUND:
        return [slots]

    sheets = max(1, int(layout.signature_sheets or 1))
    per_signature = sheets * 4
    groups = [slots[i:i + per_signature] for i in range(0, len(slots), per_signature)]
    for group in groups:
        while len(group) % 4:
            group.append(-1)
    return groups


def booklet_page_order(
    n: int,
    layout=None,
) -> List[Tuple[int, int]]:
    """
    Booklet page ordering: (left, right) page indices per printed side; -1 = blank.

    With no *layout* this is a plain saddle stitch, which is what the simple
    invariants (every page once, facing pages sum to a constant) are checked against.
    """
    if layout is None:
        layout = LayoutSettings(layout_type=LayoutType.BOOKLET)

    order: List[Tuple[int, int]] = []
    for group in signature_groups(n, layout):
        for a, b in _saddle_positions(len(group)):
            left, right = group[a], group[b]
            if layout.right_to_left:
                left, right = right, left
            order.append((left, right))
    return order


def creep_shift_pt(layout, depth: int, sheets_in_signature: int) -> float:
    """
    How far this sheet's pages move towards the spine, in points.

    Nested sheets push out at the fore-edge, and trimming the folded stack flush
    takes more off the inner leaves. Compensation walks linearly from the outermost
    sheet's shift to the innermost one's.
    """
    if not layout.creep_enabled:
        return 0.0
    if sheets_in_signature <= 1:
        return mm_to_pt(layout.creep_inner_mm)
    t = depth / (sheets_in_signature - 1)
    return mm_to_pt(layout.creep_outer_mm + (layout.creep_inner_mm - layout.creep_outer_mm) * t)


# ── the plan ─────────────────────────────────────────

_NO_LIMIT = (math.inf, math.inf, math.inf, math.inf)


@dataclass(frozen=True)
class Placement:
    """One source page in one cell of one sheet."""
    cell: fitz.Rect
    page_index: int  # index into the source document; -1 = deliberately blank
    turn: int = 0    # 0, or 180 on the back of a tumbled sheet
    # The quarter turn used if the page is laid on its side. Backs go the other way
    # round: seen through the paper, 90 on both sides would put them head to foot.
    sideways: int = 90
    # How far past each side of the *cell* (left, top, right, bottom) ink may go before
    # it lands on a neighbour, in points. Infinite where there is only bare paper.
    room: Tuple[float, float, float, float] = _NO_LIMIT
    # The side of the cell the page goes to: -1 left, 1 right, 0 centred. Set in booklets,
    # where a page has to reach the fold or the finished book has a white strip inside.
    towards: int = 0


@dataclass(frozen=True)
class Sheet:
    """One printed side of the output."""
    placements: List[Placement]
    number: int                      # physical sheet, 1-based
    total: int                       # physical sheets in the job
    side: str = ""                   # "", "Front" or "Back"
    fold_x: Optional[float] = None   # x of the fold line, booklet only
    turned_pages: bool = False       # an automatic grid laid the pages on their side

    @property
    def cells(self) -> List[fitz.Rect]:
        return [p.cell for p in self.placements]


def sheet_plan(
    project: Project,
    page_indices: List[int],
    page_size: Optional[Tuple[float, float]] = None,
) -> List[Sheet]:
    """
    Plan the whole job: which source page goes in which cell of which sheet.

    The one place layout decisions are made. The imposition engine renders this
    plan; the preview draws its overlays from the same plan, so they cannot drift.
    *page_size* (points) is the finished page, needed for "as many as fit".
    """
    if project.layout.layout_type == LayoutType.BOOKLET:
        return _plan_booklet(project, page_indices)
    return _plan_grid(project, page_indices, page_size)


def largest_page(sizes: Sequence[Tuple[float, float]]) -> Optional[Tuple[float, float]]:
    """The page size an automatic grid is built for: one every page fits into."""
    if not sizes:
        return None
    return max(w for w, _ in sizes), max(h for _, h in sizes)


def _back_side(sheet: Sheet, sheet_w: float, sheet_h: float, turn: SheetTurn) -> Sheet:
    """
    A side planned as if the sheet turned left to right, adapted to how it really turns.

    Tumbling a sheet shows its back upside down compared with turning it like a page, so
    the whole side — cells, artwork, fold and the room for bleed — goes round half a turn.
    """
    if turn != SheetTurn.TOP_BOTTOM:
        return sheet
    placements = [
        replace(
            p,
            cell=fitz.Rect(sheet_w - p.cell.x1, sheet_h - p.cell.y1,
                           sheet_w - p.cell.x0, sheet_h - p.cell.y0),
            turn=(p.turn + 180) % 360,
            room=(p.room[2], p.room[3], p.room[0], p.room[1]),
            towards=-p.towards,
        )
        for p in sheet.placements
    ]
    fold_x = None if sheet.fold_x is None else sheet_w - sheet.fold_x
    return replace(sheet, placements=placements, fold_x=fold_x)


def _grid_room(grid: Grid, index: int, gh: float, gv: float):
    """Bleed may reach the middle of a gutter; the outer sides face bare paper."""
    col, row = index % grid.cols, index // grid.cols
    return (
        gh / 2 if col > 0 else math.inf,
        gv / 2 if row > 0 else math.inf,
        gh / 2 if col < grid.cols - 1 else math.inf,
        gv / 2 if row < grid.rows - 1 else math.inf,
    )


def _plan_grid(
    project: Project,
    page_indices: List[int],
    page_size: Optional[Tuple[float, float]],
) -> List[Sheet]:
    """
    N-Up, Step & Repeat and Cut & Stack: the same grid, dealt out differently.

    Everything is counted in *leaves* — what one cell holds once the sheet is cut: one
    page, or two when the job is double-sided. The three layouts differ only in which
    leaf a given cell of a given sheet gets.
    """
    layout = project.layout
    grid = layout_grid(project, page_size)
    per_sheet = len(grid.cells)
    sheet_w, sheet_h = sheet_size_pt(project)
    gh, gv = mm_to_pt(layout.gutter_h_mm), mm_to_pt(layout.gutter_v_mm)

    n = len(page_indices)
    pages_per_leaf = 2 if layout.double_sided else 1
    leaves = max(1, -(-n // pages_per_leaf))
    if layout.layout_type == LayoutType.STEP_REPEAT:
        num_sheets = leaves
    else:
        num_sheets = -(-leaves // per_sheet)

    def leaf_at(sheet: int, cell: int) -> int:
        if layout.layout_type == LayoutType.STEP_REPEAT:
            return sheet
        if layout.layout_type == LayoutType.CUT_STACK:
            return cell * num_sheets + sheet
        return sheet * per_sheet + cell

    rooms = [_grid_room(grid, i, gh, gv) for i in range(per_sheet)]
    sheets: List[Sheet] = []
    for si in range(num_sheets):
        for back in ((False, True) if layout.double_sided else (False,)):
            placements = []
            for ci in range(per_sheet):
                leaf = leaf_at(si, ci)
                page = leaf * pages_per_leaf + (1 if back else 0)
                if leaf >= leaves or page >= n:
                    continue
                cell, room = grid.cells[ci], rooms[ci]
                if back:
                    # Behind its own front: mirrored across the sheet, margins included.
                    cell = fitz.Rect(sheet_w - cell.x1, cell.y0, sheet_w - cell.x0, cell.y1)
                    room = (room[2], room[1], room[0], room[3])
                placements.append(Placement(
                    cell, page_indices[page], room=room, sideways=270 if back else 90))
            sheet = Sheet(
                placements=placements, number=si + 1, total=num_sheets,
                side=("Back" if back else "Front") if layout.double_sided else "",
                turned_pages=grid.turned,
            )
            if back:
                sheet = _back_side(sheet, sheet_w, sheet_h, layout.sheet_turn)
            sheets.append(sheet)
    return sheets


def _shifted(cell: fitz.Rect, dx: float) -> fitz.Rect:
    return fitz.Rect(cell.x0 + dx, cell.y0, cell.x1 + dx, cell.y1)


def _plan_booklet(project: Project, page_indices: List[int]) -> List[Sheet]:
    layout = project.layout
    cells = cell_grid(project, 2, 1)
    sheet_w, sheet_h = sheet_size_pt(project)
    gh = mm_to_pt(layout.gutter_h_mm)
    fold_x = cells[0].x1 + gh / 2 if gh else cells[0].x1

    groups = signature_groups(len(page_indices), layout)
    total_sheets = sum(len(_saddle_positions(len(g))) // 2 for g in groups)

    sheets: List[Sheet] = []
    sheet_no = 0
    for group in groups:
        positions = _saddle_positions(len(group))
        sheets_in_signature = len(positions) // 2

        for si, (a, b) in enumerate(positions):
            depth = si // 2  # 0 = outermost sheet of this signature
            back = si % 2 == 1
            if not back:
                sheet_no += 1

            # Creep moves each page towards the spine, which is the fold between the
            # two cells: the left page moves right, the right page moves left.
            shift = creep_shift_pt(layout, depth, sheets_in_signature)
            left_cell = _shifted(cells[0], shift)
            right_cell = _shifted(cells[1], -shift)
            side_fold_x = fold_x
            if back:
                # Seen from behind, the sheet is mirrored — unequal left and right
                # margins swap over. Without this the two sides fold in different places.
                left_cell, right_cell = (
                    fitz.Rect(sheet_w - c.x1, c.y0, sheet_w - c.x0, c.y1)
                    for c in (right_cell, left_cell))
                side_fold_x = sheet_w - fold_x

            left, right = group[a], group[b]
            if layout.right_to_left:
                left, right = right, left

            placements = []
            if left >= 0:
                placements.append(Placement(left_cell, page_indices[left], towards=1))
            if right >= 0:
                placements.append(Placement(right_cell, page_indices[right], towards=-1))

            sheet = Sheet(
                placements=placements,
                number=sheet_no,
                total=total_sheets,
                side="Back" if back else "Front",
                fold_x=side_fold_x,
            )
            if back:
                sheet = _back_side(sheet, sheet_w, sheet_h, layout.sheet_turn)
            sheets.append(sheet)
    return sheets


# ── keeping bleed off the neighbours ────────────────

def bleed_caps(
    project: Project,
    sheet: Sheet,
    placement: Placement,
    trim: fitz.Rect,
) -> Tuple[float, float, float, float]:
    """
    Per-side ceiling on how far a placed page's ink may spill past its trim:
    (left, top, right, bottom) in sheet points, ``math.inf`` for no ceiling.

    Bleed is welcome wherever it lands on bare paper — past a sheet edge, into a
    margin, or into the empty part of its own cell — but it must never print over a
    neighbour's live area or across a booklet fold: the neighbour is cut there, so
    stray ink would show on the finished piece. A side facing another cell therefore
    stops at the middle of the gutter, and a booklet's spine side at half the gutter
    and at the fold itself. The fold cap goes negative when creep has pushed the trim
    past the fold; the caller then clips into the page, which is how crept content is
    kept off the facing page.
    """
    inf = math.inf
    cell = placement.cell
    if sheet.fold_x is not None:
        spine = mm_to_pt(project.layout.gutter_h_mm) / 2
        if (cell.x0 + cell.x1) / 2 < sheet.fold_x:  # left page: spine on its right
            return (inf, inf, min(spine, sheet.fold_x - trim.x1), inf)
        return (min(spine, trim.x0 - sheet.fold_x), inf, inf, inf)

    left, top, right, bottom = placement.room
    return (
        trim.x0 - cell.x0 + left,
        trim.y0 - cell.y0 + top,
        cell.x1 - trim.x1 + right,
        cell.y1 - trim.y1 + bottom,
    )
