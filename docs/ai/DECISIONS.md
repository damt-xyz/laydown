# Decisions — durable "why" choices

- **Python + PyQt6 + PyMuPDF for v2** (over the v1 codebase). v1 is archived; the repo's
  history has it under `_legacy/v1` (later removed from git; a copy may linger on disk).
- **Vector imposition via `show_pdf_page`** — pages are embedded as XObjects, never
  rasterized, so output quality always equals source quality. This is the core product
  promise; nothing in the pipeline may rasterize page content.
- **Engine/UI split with a shared dataclass model** (`laydown/engine/data_model.py`).
  The engine imports no Qt. UI tabs each expose a `get_*()` that assembles the `Project`.
  Rationale: headless testability + the engine could later back a CLI/batch mode.
- **Preview = the real imposition** — every sheet on screen is drawn by the same `Job.draw_sheet`
  that export uses, so the preview is the actual output, not a simulation. Overlays are painted
  from the placement that call reports, never from geometry worked out a second time.
- **MSIX + portable ZIP, no third-party installer** — packaging uses only the free Windows
  10 SDK (`makeappx`, `signtool`) via `build_msix.ps1`. Inno Setup was removed.
- **AGPL-3.0-only** license (relicensed after 0.2.0; see LICENSING.md).
- **mm in the model, points in the engine** — all user-facing/model dimensions are mm;
  conversion to PDF points happens at the engine boundary (`utils.mm_to_pt`).

## 2026-07-14 — after the Imposition Wizard / Toolcraft reference study

- **Keep PyQt6 + PyMuPDF; port Toolcraft's design language, don't adopt its stack.** Toolcraft is
  React/Vite/Tailwind. Laydown's value is the PyMuPDF vector engine and MSIX desktop packaging;
  a web rewrite would discard a shipped 0.2.0 to gain styling. What transfers is the *schema-driven
  panel* idea and the visual system, recreated in Qt (`ROADMAP.md` Phases 3–4).
- **A control that the engine doesn't honour must not exist in the UI** — Toolcraft's
  `visibleWhen`-never-`disabled` law. Enforced by an engine capability registry plus a test, not by
  discipline (Phase 3). This is the direct answer to the v2 defect where the Layout tab collected
  creep/signatures/booklet modes that `impose.py` ignored.
- **Imposition Wizard is a domain reference, not a feature target.** Its enum surface is what
  Laydown's UI transcribed and then failed to implement. Take its domain model and its
  one-engine-many-front-ends architecture; skip Shuffle (deprecated in IW itself), the 30+ barcode
  symbologies, and the licensing machinery. See `REFERENCE_STUDY.md`.
- **Brand accent stays orange (`#D07B24`)** rather than Toolcraft's blue — it's already in the app
  icon and MSIX tiles. "Similar to Toolcraft" means its neutrals, density and control anatomy, not
  its identity.
- **Evaluation before features** — the bench harness lands before any change to imposition output
  (recipe §5). `tests/` was empty through 0.2.0; every layout improvement after this is measured.

## 2026-07-16 — the rename

- **PressReady → Laydown at 0.4.0.** Fujifilm ships "Revoria XMF PressReady" — a prepress
  workflow product that pre-flights, *imposes* and gangs jobs, i.e. the same field. "Laydown"
  is genuine pressroom vocabulary for the imposition arrangement itself, and searches found no
  software using it (GitHub and PyPI names were free; "Impoze", "Octavo" — a direct competitor
  imposition app — "Sheetwise" and "Perfector" were all taken). Chosen by Daniel over Frisket
  and Foldo.
- Consequences accepted knowingly: new MSIX identity (`LaydownTeam.Laydown`) and a **new
  signing certificate** (subject must match Publisher), so old PressReady installs don't
  upgrade and the old cert trust doesn't carry over; the GitHub Pages URL moved (no redirect);
  repo URL redirects via GitHub. Old releases keep their PressReady artifact names — renaming
  published binaries would lie about what they are.

## 2026-12-30 — 0.4.8, the preview service

- **All PDF work happens in a child process** (`engine/service.py`), one per window, over a
  `multiprocessing` pipe. PyMuPDF holds the interpreter lock while it works, so a QThread froze the
  window for as long as a page took to draw, and a file that crashed MuPDF took the app with it.
  Export and preflight use the same process because it already has the document open.
- **The window says what it wants now; the service does one small thing at a time** and looks at the
  pipe in between. There is no queue to cancel: a new list replaces the old one. The `acked` count in
  `want` keeps pictures that are still in the pipe from being drawn twice.
- **The prepared document is kept across settings changes** (`source.prepare_key`). Layout, sheet and
  mark changes reuse it; only files, page steps and made bleed need a new one.
- **A setting that is not visible does not act** (`schema.effective`). Its value is kept, so switching
  layouts and back loses nothing, but the job sees the default.
- **Job settings start at their defaults on every launch.** Window, unit and view are remembered; creep
  left on from last week's book is not. "Settings of the Last PDF Made" (Presets) brings them back.
- **Double-sided output describes the finished piece.** Backs are planned as if the sheet turned like a
  page; for a sheet that tumbles, the whole side is turned by 180 degrees. Pages laid on their side go
  the other way round on the back (270, not 90), or front and back would be head to foot.
- **"As many as fit" makes cells the size of the page**; every other grid divides the printable area.
- **Missing bleed is mirrored, not stretched**: reflecting keeps the artwork at its size and vector. The
  copies tuck 0.04 mm under the page so no pale line shows at the cut.
- **No object streams in the output** (`use_objstms`), though they are smaller: they need PDF 1.5, and
  older RIPs do not read it.

## 2026-12-30 — languages, tour, printing, Store edition

- **Plain .po files read by 60 lines of our own**, no Qt Linguist and no compiled catalogues. The engine words its findings
  too and must not import Qt, and a translator can edit a .po file with anything. English is the key.
- **The schema stays English.** `panel.py` translates while it builds; `tools/translations.py` collects from the declared
  data, so a new setting cannot be forgotten.
- **A change of language rebuilds the window** instead of retranslating it: hundreds of texts, and for Arabic and Urdu the
  layout too. Files, settings and undo stay.
- **Fonts are named per script** (`language.py`). Left alone, Windows searches every installed font for the first Chinese or
  Hindi letter: seconds on a designer's PC.
- **The tour covers the window with a mask that has holes**, rather than sending events around: what is lit is the real
  control, and what is covered cannot be clicked. Its card stays in the settings column so the preview is always free.
- **The sample has no words**, because it would need 29 versions. Its pictures cross facing pages.
- **A booklet page goes to the fold, not to the middle of its half** (`Placement.towards`).
- **Printing sends pictures at up to 400 dpi**, drawn by the preview service one side at a time. Vector output through the
  printer driver would need a second renderer; a PDF for a print shop is what Generate PDF is for.
- **The Store decides nothing by default.** Only a clear "not paid" limits anything; every error, and every other build,
  is unlimited. A job is its file paths, so correcting a file and making it again is free.
