"""
Ready-made jobs, and the user's own.

A template is a preset that ships with the app: the settings that differ from the
defaults for a job people actually print. The tests impose every one of them.
"""

import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from laydown.engine.data_model import (
    BookletMode, LayoutType, MarkItem, MarkType, NUP_AS_MANY_AS_FIT, Orientation,
    PageScaling,
)

_EXTENSION = ".laydown.json"


@dataclass(frozen=True)
class Template:
    name: str
    note: str
    values: Dict[str, Any] = field(default_factory=dict)


def _sheet(preset: str, orientation=Orientation.LANDSCAPE, margin: float = 5.0) -> dict:
    return {"sheet.preset": preset, "sheet.orientation": orientation,
            **{f"sheet.margin_{side}_mm": margin
               for side in ("top", "bottom", "left", "right")}}


_CROPS = MarkItem(MarkType.CROP_MARKS, crop_length_mm=4.0, crop_offset_mm=3.0)

TEMPLATES: Tuple[Template, ...] = (
    Template(
        "Booklet on A4", "Stapled booklet from an office printer. Folds to A5.",
        {"layout.layout_type": LayoutType.BOOKLET, **_sheet("A4")}),
    Template(
        "Booklet on A3", "Stapled booklet from an office printer. Folds to A4.",
        {"layout.layout_type": LayoutType.BOOKLET, **_sheet("A3")}),
    Template(
        "Booklet on SRA3, for cutting",
        "Stapled A4 booklet with 3 mm bleed, crop and fold marks.",
        {"layout.layout_type": LayoutType.BOOKLET, **_sheet("SRA3", margin=10.0),
         "source.bleed_mm": 3.0,
         "marks": [_CROPS, MarkItem(MarkType.FOLDING_MARKS, fold_line_length_mm=6.0),
                   MarkItem(MarkType.TEXT_LABEL)]}),
    Template(
        "Perfect-bound book on SRA3", "Signatures of 16 pages, gathered and glued.",
        {"layout.layout_type": LayoutType.BOOKLET,
         "layout.booklet_mode": BookletMode.PERFECT_BOUND, "layout.signature_sheets": 4,
         **_sheet("SRA3", margin=10.0), "source.bleed_mm": 3.0,
         "marks": [_CROPS, MarkItem(MarkType.FOLDING_MARKS, fold_line_length_mm=6.0),
                   MarkItem(MarkType.COLLATING_MARKS), MarkItem(MarkType.TEXT_LABEL)]}),
    Template(
        "Cards and postcards, both sides",
        "As many as fit on SRA3. Page 1 is the front, page 2 the back. Missing bleed is made.",
        {"layout.layout_type": LayoutType.STEP_REPEAT, "layout.nup": NUP_AS_MANY_AS_FIT,
         "layout.double_sided": True, "layout.gutter_h_mm": 6.0, "layout.gutter_v_mm": 6.0,
         "source.bleed_mm": 3.0, "source.make_bleed": True, **_sheet("SRA3", margin=10.0),
         "marks": [_CROPS, MarkItem(MarkType.TEXT_LABEL)]}),
    Template(
        "Labels, edge to edge", "As many as fit on SRA3 with no gaps, one cut between two labels.",
        {"layout.layout_type": LayoutType.STEP_REPEAT, "layout.nup": NUP_AS_MANY_AS_FIT,
         **_sheet("SRA3", margin=10.0), "marks": [MarkItem(MarkType.GAP_CROP_MARKS)]}),
    Template(
        "Tickets, cut and stack",
        "Numbered pages run through the pile: cut it, stack the piles, and they are in order.",
        {"layout.layout_type": LayoutType.CUT_STACK, "layout.nup": NUP_AS_MANY_AS_FIT,
         **_sheet("SRA3", margin=10.0), "marks": [MarkItem(MarkType.GAP_CROP_MARKS)]}),
    Template(
        "Handout, 4 slides per page", "For presentations and notes, on A4.",
        {"layout.nup": 4, "layout.scaling": PageScaling.FIT_TO_CELL,
         "layout.gutter_h_mm": 6.0, "layout.gutter_v_mm": 6.0, **_sheet("A4", margin=8.0)}),
)


# ── the user's own presets ───────────────────────────

def saved_presets() -> List[Tuple[str, str]]:
    """[(name, path)] of the presets saved in the app, alphabetically."""
    from laydown.ui.settings import presets_dir  # needs Qt, which the command line avoids

    folder = presets_dir()
    found = [(name[:-len(_EXTENSION)], os.path.join(folder, name))
             for name in os.listdir(folder) if name.endswith(_EXTENSION)]
    return sorted(found, key=lambda entry: entry[0].lower())


def preset_path(name: str) -> str:
    """Where a preset called *name* is kept. Characters no file system likes become '-'."""
    from laydown.ui.settings import presets_dir

    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(" .") or "Preset"
    return os.path.join(presets_dir(), safe[:80] + _EXTENSION)
