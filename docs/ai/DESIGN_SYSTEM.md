# Design system — Laydown

Every colour, radius, size and the whole global stylesheet live in **`laydown/ui/theme.py`**.
Nothing else defines a colour. There are no .qss files and no styling assets.
The visual language follows the Toolcraft study — see `REFERENCE_STUDY.md` §2.

## Tokens (`ui/theme.py`)

Neutrals are written in **OKLCH** and converted to hex at import, because Qt stylesheets
have no `oklch()` or `color-mix()`. Keep editing them in OKLCH: equal lightness steps look
equal there, which is the whole point. `theme.oklch()` and `theme.mix()` do the conversion
(verified exact: `oklch(0.269)` → `#262626`, matching Toolcraft's own literal).

| Token | Use |
|-------|-----|
| `ACCENT` `#D07B24` + `_HOVER`/`_PRESS` | The one accent. Brand orange, kept deliberately (see DECISIONS) |
| `BG` / `SURFACE` / `RAISED` / `INPUT_BG` | Window / settings panel / bars & headers / fields |
| `BORDER`, `BORDER_SOFT` | Hairlines and dividers |
| `FG` / `FG_MUTED` / `FG_FAINT` | Primary / secondary / tertiary text |
| `HOVER_WASH`, `SELECTED_WASH`, `SCROLL_THUMB` | Computed washes — don't hardcode equivalents |
| `DESTRUCTIVE` | Preflight errors only |
| `OVERLAY` `#FF0090` | Preview overlays only. **Never printed** — deliberately outside the palette |

Metrics: radius 2/4/6/8/12 · text 11/12/13/14/16 · spacing 4/6/8/12/16/24 ·
`SECTION_HEADER_H` 36 · `PANEL_W` 340 · `HEADER_H` 56 (toolbar and tab strip end on one line) ·
`FIELD_H` 32 (every field, dropdown and segmented control) · 4px scrollbars, 44px min thumb.

**One axis.** Everything in the panel starts at `PANEL_PAD` (16) and ends at the same distance from the
other side; scroll bars lie over the margin (`QuietScrollArea`) instead of pushing content aside. Two
short related values share a row as equal halves (`Control.half`). `tests/test_window.py::TestAlignment`
measures all of this on the real window.

## Rules
- **One accent.** Everything interactive highlights with `ACCENT`. Magenta is reserved for
  preview overlays; a second accent would break the association.
- **Printed marks are black/grey only** (`engine/marks.py`) — those go to press. The colour
  bar is the sole exception, and it is *meant* to be ink.
- **Hide, never disable.** A control that can't act is removed via `visible_when`, not greyed
  out. See DECISIONS — this is the rule that answers 0.2.0's central defect.
- **Sections name what they edit** (`Booklet`, `Bleed`, `Margins`) — never `Settings`,
  `Options`, `General`. Enforced by `tests/test_capabilities.py`.
- Switch labels never start with "Enable" — the switch already says on/off. Also enforced.
- Segmented controls: full-width, ≤4 options, ≤14 chars each. Enforced. The main choice of a tab uses
  `Tiles` instead: two by two, icon beside label.
- **Reset only shows when there is something to reset**, so it also marks a section that isn't at its defaults.
- **Focus rings are for the keyboard** (`components.KeyboardFocus` sets the `keyboardFocus` property).
- Page numbers in the preview sit on a small badge, centred by the ink of the digits, not the font's line box.
- Icons are **Lucide**, verbatim geometry in `ui/icons.py`, drawn at runtime. No icon files except the
  app icon in `assets/icons/`. Never use a character as an icon (see GOTCHAS on missing glyphs).
- Font: Segoe UI (`theme.FONT_FAMILY`) — the platform stand-in for Toolcraft's Inter.
- The in-app help restates the palette inline but **reads it from `theme`** (`ui/help.py`),
  so tokens only change in one place.
