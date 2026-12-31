"""
The reference, generated from the schema.

The 0.2.0 tutorial documented Signatures and Page Creep as working features while the
engine ignored both — a hand-written page describing a hand-written UI, with nothing
keeping the two honest. The control reference is derived from ``ui/schema.SCHEMA``, so it
cannot describe a control that doesn't exist, and the capability test already guarantees
no control describes a setting the engine ignores. How to use the app is the tour's job.
"""

from html import escape
from typing import Iterable, Sequence

from laydown import __version__
from laydown.i18n import is_right_to_left, tr
from laydown.ui import theme as t
from laydown.ui.language import families
from laydown.ui.schema import (
    MARK_CONTROLS, MARK_NOTES, SCHEMA, STEP_CONTROLS, STEP_NAMES, STEP_NOTES, ControlType,
)
from laydown.ui.templates import TEMPLATES

_STYLE = f"""
body {{ padding:16px; color:{t.FG}; background:{t.BG}; }}
h1 {{ color:{t.ACCENT}; }}
h2 {{ color:{t.ACCENT}; margin-top:26px; }}
h3 {{ color:{t.FG}; margin-top:18px; margin-bottom:2px; }}
table {{ border-collapse:collapse; margin:8px 0 16px 0; width:100%; }}
td {{ border:1px solid {t.BORDER}; padding:6px 10px; vertical-align:top; }}
i {{ color:{t.FG_MUTED}; }}
"""


def _table(rows: Iterable[Sequence[str]]) -> str:
    """Two columns; the first is what it is called. Both are already HTML."""
    return "<table>" + "".join(
        f"<tr><td width='32%'><b>{name}</b></td><td>{text}</td></tr>" for name, text in rows
    ) + "</table>"


def _said(text: str) -> str:
    return escape(tr(text), quote=False)


def _control_rows(section):
    for control in section.controls:
        text = _said(control.description)
        if control.options and control.target != "sheet.preset":
            choices = ", ".join(_said(str(option)) for _, option in control.options)
            text = f"{text} <i>{choices}</i>".strip()
        yield _said(control.label or section.title), text


def _item_rows(names, notes, controls):
    """One row per mark or step: what it is for and what can be set."""
    for kind, offered in controls.items():
        labels = ", ".join(_said(c.label) for c in offered)
        yield _said(names[kind]), _said(notes[kind]) + (f" <i>{labels}</i>" if labels else "")


def _settings() -> str:
    blocks = []
    for tab in SCHEMA:
        for section in tab.sections:
            if all(c.type is ControlType.COLLECTION for c in section.controls):
                continue
            blocks.append(f"<h3>{_said(tab.name)} · {_said(section.title)}</h3>"
                          + _table(_control_rows(section)))
    return "".join(blocks)


def tutorials_html() -> str:
    which = _table((
        (_said("Booklet"), _said("For books and brochures that are folded and stapled or glued.")),
        (_said("N-Up"), _said("For handouts with several pages on each sheet.")),
        (_said("Step & Repeat"), _said("For business cards, postcards and labels.")),
        (_said("Cut & Stack"), _said("For tickets, pads and numbered forms.")),
    ))
    keys = _table((
        ("Ctrl+O", _said("Open files")),
        ("Ctrl+Shift+O", _said("Add files after the open ones, or hold Shift while dropping")),
        ("Ctrl+G", _said("Generate PDF")),
        ("Ctrl+P", _said("Print the sheets")),
        ("Ctrl+S", _said("Save these settings")),
        ("Ctrl+Z, Ctrl+Y", _said("Undo and redo")),
        ("Ctrl++, Ctrl+-", _said("Zoom in and out")),
        ("Ctrl+0, Ctrl+9, Ctrl+1",
         ", ".join(map(_said, ("Fit the width", "Fit the whole sheet", "Actual size")))),
        ("Alt+1, Alt+2, Alt+3, Alt+4",
         _said("Show or hide page numbers, cut lines, page tops and the pages themselves")),
        ("F5", _said("Read the file again")),
        ("F7", _said("Preflight")),
        ("Ctrl+W", _said("Close the file")),
    ))
    fonts = ", ".join(f"'{name}'" for name in families())
    direction = " dir='rtl'" if is_right_to_left() else ""
    return f"""<html><head><style>{_STYLE} body {{ font-family:{fonts}; }}</style></head>
<body{direction}>
<h1>Laydown {escape(__version__)}</h1>
<h2>{_said("Which layout?")}</h2>{which}
<h2>{_said("Printing on both sides")}</h2>
<p>{_said("Booklets always use both sides. For other layouts, switch on 'Print both sides'. "
          "'Sheet turns over' has to match your printer. Print one sheet and hold it up to the "
          "light. If the back is not exactly behind the front, choose the other setting.")}</p>
<h2>{_said("Bleed")}</h2>
<p>{_said("Bleed is colour that runs past the edge of the page. If a cut is a little off, there "
          "is still colour and no white line.")}
{_said("If your file has none, 'Make missing bleed' mirrors the edge of the page outwards.")}</p>
<h2>{_said("All settings")}</h2>{_settings()}
<h2>{_said("Page Steps")}</h2>{_table(_item_rows(STEP_NAMES, STEP_NOTES, STEP_CONTROLS))}
<h2>{_said("Printer Marks")}</h2>
{_table(_item_rows({k: k.value for k in MARK_CONTROLS}, MARK_NOTES, MARK_CONTROLS))}
<h2>{_said("Ready-made jobs")}</h2>{_table((_said(x.name), _said(x.note)) for x in TEMPLATES)}
<h2>{_said("Keyboard")}</h2>{keys}
</body></html>
"""
