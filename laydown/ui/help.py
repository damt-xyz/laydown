"""
In-app help, generated from the schema.

The 0.2.0 tutorial documented Signatures and Page Creep as working features while
the engine ignored both — a hand-written page describing a hand-written UI, with
nothing keeping the two honest. The control reference is now derived from
``ui/schema.SCHEMA``, so it cannot describe a control that doesn't exist, and the
capability test already guarantees no control describes a setting the engine ignores.
"""

from html import escape

from laydown import __version__
from laydown.ui import theme as t
from laydown.ui.schema import (
    MARK_CONTROLS, MARK_NOTES, SCHEMA, STEP_CONTROLS, STEP_NAMES, STEP_NOTES, ControlType,
)
from laydown.ui.templates import TEMPLATES


def _control_rows(section) -> str:
    rows = []
    for control in section.controls:
        if control.type is ControlType.COLLECTION:
            what = "Add, remove and configure items in this list."
        else:
            what = control.description or ""
            if control.options:
                choices = ", ".join(escape(str(text)) for _, text in control.options)
                what = f"{what} <i>Choices: {choices}.</i>" if what else f"Choices: {choices}."
        rows.append(
            f"<tr><td><b>{escape(control.label or section.title)}</b></td><td>{what}</td></tr>"
        )
    return "".join(rows)


def _item_rows(names, notes, controls) -> str:
    """One row per mark or step: what it is for and what can be set."""
    rows = []
    for kind, offered in controls.items():
        labels = ", ".join(c.label.lower() for c in offered)
        extra = f" <i>Set: {escape(labels)}.</i>" if labels else ""
        rows.append(f"<tr><td><b>{escape(names[kind])}</b></td>"
                    f"<td>{escape(notes[kind])}{extra}</td></tr>")
    return "".join(rows)


def _template_rows() -> str:
    return "".join(f"<tr><td><b>{escape(x.name)}</b></td><td>{escape(x.note)}</td></tr>"
                   for x in TEMPLATES)


def _schema_reference() -> str:
    blocks = []
    for tab in SCHEMA:
        blocks.append(f"<h2>{escape(tab.name)}</h2>")
        for section in tab.sections:
            blocks.append(
                f"<h3>{escape(section.title)}</h3>"
                f"<p class='entity'>Controls {escape(section.entity)}.</p>"
                f"<table><tr><th>Setting</th><th>What it does</th></tr>"
                f"{_control_rows(section)}</table>"
            )
    return "".join(blocks)


def tutorials_html() -> str:
    return f"""<html><head><style>
body {{ font-family:'{t.FONT_FAMILY}',sans-serif; padding:16px; color:{t.FG}; background:{t.BG}; }}
h1 {{ color:{t.ACCENT}; border-bottom:2px solid {t.ACCENT}; padding-bottom:6px; }}
h2 {{ color:{t.ACCENT}; margin-top:26px; }}
h3 {{ color:{t.FG}; margin-top:18px; margin-bottom:2px; }}
p.entity {{ color:{t.FG_FAINT}; margin-top:0; font-size:12px; }}
code {{ background:{t.INPUT_BG}; padding:2px 6px; border-radius:3px; color:{t.FG}; }}
table {{ border-collapse:collapse; margin:8px 0 16px 0; width:100%; }}
td, th {{ border:1px solid {t.BORDER}; padding:6px 10px; text-align:left;
          vertical-align:top; }}
th {{ background:{t.RAISED}; color:{t.ACCENT}; }}
i {{ color:{t.FG_MUTED}; }}
.tip {{ background:{t.RAISED}; border-left:3px solid {t.ACCENT}; padding:8px 12px; margin:12px 0; }}
</style></head><body>

<h1>Laydown {escape(__version__)}</h1>
<p>Lay source pages out on press sheets. Imposition is vector — pages are embedded,
never rasterized, so output quality always matches the source.</p>

<h2>Getting started</h2>
<p><b>File → Open</b> (Ctrl+O), or drag files onto the window. PDFs and images both work, and
several files are joined in order. The canvas shows every sheet exactly as it will print.
Click <b style="color:{t.ACCENT}">Generate PDF</b> (Ctrl+G) to export.</p>
<div class="tip"><b>The preview is the output.</b> Sheets are rendered from a real
imposition, and the pink outlines are the cut lines that run actually used, not a
separate drawing that might disagree.</div>
<p>When a file changes on disk, the preview follows by itself.</p>

<h2>Which layout?</h2>
<table>
<tr><th>You are making</th><th>Use</th></tr>
<tr><td>A stapled or glued booklet</td><td>Booklet</td></tr>
<tr><td>A handout with several pages per sheet</td><td>N-Up</td></tr>
<tr><td>Business cards, postcards, labels</td><td>Step &amp; Repeat, as many as fit</td></tr>
<tr><td>Tickets, pads, numbered forms</td><td>Cut &amp; Stack, as many as fit</td></tr>
</table>

<h2>Printing both sides</h2>
<p>Booklets always use both sides. For the other layouts switch on <b>Print both sides</b>.
<b>Sheet turns over</b> has to match your printer: print one sheet, hold it up to the light, and
if the backs do not sit behind their fronts, choose the other one. For a landscape sheet, "flip on
short edge" is left to right and "flip on long edge" is top to bottom.</p>

<h2>Bleed and boxes</h2>
<p>A press-ready PDF marks its finished page with a <b>trim box</b> and paints artwork past
it to a <b>bleed box</b>. Laydown imposes the trim box by default, so what lands on the
cell is the finished page. Files without boxes are unaffected: PDF makes the trim box fall
back to the whole page. Set a <b>bleed</b> under Source to carry artwork past the cut line
so a slightly off cut still lands on ink. If the file has none, <b>Make missing bleed</b>
mirrors the edge of the page outwards.</p>

{_schema_reference()}

<h2>Page steps</h2>
<p>Changes to the pages before they are laid out, done from top to bottom.</p>
<table><tr><th>Step</th><th>What it does</th></tr>
{_item_rows(STEP_NAMES, STEP_NOTES, STEP_CONTROLS)}</table>

<h2>Marks</h2>
<table><tr><th>Mark</th><th>What it is for</th></tr>
{_item_rows({k: k.value for k in MARK_CONTROLS}, MARK_NOTES, MARK_CONTROLS)}</table>

<h2>View overlays</h2>
<table>
<tr><th>Toggle</th><th>Shortcut</th><th>Shows</th></tr>
<tr><td>Page Numbers</td><td>Alt+1</td><td>Which source page sits in each cell</td></tr>
<tr><td>Cut Lines</td><td>Alt+2</td><td>Where each page will be trimmed</td></tr>
<tr><td>Page Tops</td><td>Alt+3</td><td>Which edge is the top — check rotation</td></tr>
<tr><td>Page Content</td><td>Alt+4</td><td>The pages themselves</td></tr>
</table>

<h2>Presets</h2>
<p>The <b>Presets</b> menu starts you off with ready-made jobs, keeps your own (Ctrl+S saves the
current settings), and can bring back the settings of the last PDF you made. File names are
never part of a preset.</p>
<table><tr><th>Ready-made</th><th>What it sets up</th></tr>{_template_rows()}</table>

<h2>Keyboard</h2>
<table>
<tr><td>Ctrl+O</td><td>Open files</td></tr>
<tr><td>Ctrl+Shift+O</td><td>Add files after the open ones (or hold Shift while dropping)</td></tr>
<tr><td>Ctrl+G</td><td>Generate PDF</td></tr>
<tr><td>Ctrl+S</td><td>Save these settings as a preset</td></tr>
<tr><td>Ctrl+Z / Ctrl+Y</td><td>Undo / redo a setting</td></tr>
<tr><td>Ctrl++ / Ctrl+-, Ctrl+wheel</td><td>Zoom in / out</td></tr>
<tr><td>Ctrl+0 / Ctrl+9 / Ctrl+1</td><td>Fit the width / the whole sheet / actual size</td></tr>
<tr><td>Drag, arrows, Page Up / Down</td><td>Move around the sheets</td></tr>
<tr><td>Double-click</td><td>Look closer, and back</td></tr>
<tr><td>F5</td><td>Read the file again</td></tr>
<tr><td>F7</td><td>Preflight in detail</td></tr>
<tr><td>Ctrl+W</td><td>Close the file</td></tr>
<tr><td>F1</td><td>This page</td></tr>
</table>
</body></html>
"""
