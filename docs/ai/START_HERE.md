# START HERE — Laydown

## What this is
Laydown — a desktop app for **PDF imposition** (laying out source pages on press sheets
for commercial printing). Python 3.10+, PyQt6 UI, PyMuPDF (fitz) engine. Runs on Windows,
macOS and Linux. Released version **0.4.7**; 0.4.8 is in `dev`. Licence: AGPL-3.0 source
(bundles include PyMuPDF and PyQt6, see `NOTICE`).

## Operational state → `HANDOFF.md`
For what's shipped and what's pending — GitHub releases (0.4.7, all platforms) and the
**Microsoft Store submission** — read `HANDOFF.md` at the repo root. It has the Store identity, the release/signing procedure, and the next steps.

## Current priority
**0.4.8** (`CHANGELOG.md` [Unreleased]): what is left before its release is at the top of `ROADMAP.md`.

**Renamed from PressReady to Laydown at 0.4.0** (Fujifilm ships "Revoria XMF PressReady" in
this exact industry). Releases 0.2.0/0.3.0 on the release page carry the old name — history,
don't rewrite them. Next work: `ROADMAP.md` backlog. All six planned
phases landed (CHANGELOG.md has the detail); the plan was grounded in a study of Imposition
Wizard 3 and Toolcraft — `docs/ai/REFERENCE_STUDY.md`.

Two things to know before changing anything:
- **The UI cannot offer a setting the engine ignores.** `engine/capabilities.py` classifies
  every setting and the tests fail if one escapes. That is the guard against 0.2.0's central
  defect; don't route around it.
- **Settings UI is declared, not written.** Add a schema entry in `ui/schema.py`; don't
  hand-build controls. Marks and page steps too: `MARK_CONTROLS` / `STEP_CONTROLS`.
- **Every text the user sees goes through `tr()`** (`laydown/i18n.py`), written in English. Then run
  `python tools/translations.py update` and fill in what is new; a missing translation fails the tests.
  `docs/development/translations.md`.
- **The window never touches a PDF.** Everything goes through `engine/service.py`, which runs in a
  child process. See DECISIONS, 2026-12-30.

Releasing: tag `vX.Y.Z` and `.github/workflows/release.yml` builds everything and publishes
once all platforms pass (no partial releases). The website deploys from `main`.

## How to run
- **App:** `pip install -e .` then `python -m laydown`
- **Tests:** `pip install -e ".[dev]"` then `pytest` — the full suite, no display needed.
  In WSL use the venv at `~/.venvs/laydown` (see GOTCHAS).
- **Self-check:** `python -m laydown --smoke` — headless, end to end, exits 0/1.
- **Packaging:** `packaging/{windows,linux,macos}/` — each runs on its own OS.

## Layout of the work
- `laydown/engine/` — **no Qt imports**, that's what makes it testable.
  `source.py` (files in, one clean document out; `pages.py` puts every page into one coordinate
  system) → `geometry.py` (the plan: what goes where) →
  `impose.py` (`Job`: draws any one side) → `marks.py`. Beside them `preprocessors.py`,
  `preflight.py`, `inspection.py` (images and fonts), `capabilities.py`, and `service.py`, the
  process the window talks to.
- `laydown/ui/` — `schema.py` (what the panel offers), `panel.py` (renders it), `item_list.py`
  (marks and steps), `preview_panel.py` (the canvas), `render_client.py` (its end of the pipe),
  `main_window.py`, `welcome.py` (start page), `hero.py` (its moving picture), `tour.py`, `printing.py`,
  `language.py`, `shop.py` and `unlimited.py` (Store edition), `templates.py`, `theme.py` (every colour).
- `laydown/cli.py` — the command line; must never import Qt (a test checks).
- `site/` — the Astro website. `packaging/` — the installers.
- Everything else structural: ask CodeGraph (`codegraph explore "..."`), don't crawl.

## Links
- The plan → `ROADMAP.md` · Recent work → `CHANGELOG.md`
- Why it's built this way → `docs/ai/DECISIONS.md`
- What the references taught us → `docs/ai/REFERENCE_STUDY.md`
- Traps → `docs/ai/GOTCHAS.md` · Theme/styling → `docs/ai/DESIGN_SYSTEM.md`
