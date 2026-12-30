<p align="center">
  <a href="https://laydown.damt.xyz/">
    <img src="assets/icons/icon_256x256.png" width="80" height="80" alt="Laydown app icon" />
  </a>
</p>

<h1 align="center">Laydown</h1>

<p align="center">PDF imposition for print: booklets, N-up sheets and printer's marks.</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9NK737K3435N"><strong>Microsoft Store</strong></a> ·
  <a href="https://github.com/damt-xyz/laydown/releases/latest">Download</a> ·
  <a href="https://laydown.damt.xyz/">Website</a> ·
  <a href="docs/README.md">Docs</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.webp" />
    <img src="assets/readme/hero-dark.webp" width="100%" alt="An 8-page PDF laid out by Laydown as a saddle-stitched booklet: the pages move onto two press sheets in folding order, with cut lines and crop marks" />
  </picture>
</p>

Laydown lays PDF pages out on printing sheets. Give it a document, tell it what you are printing on, and it arranges
the pages so they come out right after they are printed, folded and cut: two-up on A3, a saddle-stitched booklet, a
sheet of labels. It runs on your own computer and uploads nothing.

## What you get

- **Pages stay sharp.** Pages are placed as vectors, never turned into pictures. Text stays text.
- **It reads print files properly.** If your PDF has a trim box and bleed, Laydown uses them and can carry the bleed
  past the cut line. Ordinary PDFs work too.
- **The preview is the sheet.** The preview is drawn from the real imposition, and the pink outlines are the cut
  lines the job will use.
- **It speaks up early.** Preflight warns about margins that don't fit, pages being shrunk, missing bleed, soft images
  and fonts that are not embedded, while you can still fix it.
- **Booklets that fold right.** Saddle stitch or perfect binding, page order worked out for you, and creep
  compensation for thicker booklets.
- **Cards, labels and tickets.** As many as fit on the sheet, both sides lined up, with bleed made for files that have
  none.
- **Print, or save a PDF.** Straight to the printer at real size, with the paper set to turn over on the right edge.
- **29 languages** and a two-minute tour that runs in the app itself.
- **Your marks, your way.** Crop, gap crop, registration, fold, perforation and collating marks, a colour bar, text
  labels, and custom marks from any PDF.
- **A command line too.** Impose a PDF, a folder or a hot folder from a script, with the same engine and presets.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/app.png" />
    <img src="assets/readme/app-light.png" width="100%" alt="The Laydown app showing a 16-page booklet imposed on press sheets, with the layout, booklet, creep and gutter settings" />
  </picture>
</p>

## Install

- **[Microsoft Store](https://apps.microsoft.com/detail/9NK737K3435N)** (Windows 10 or 11, 64-bit): signed, updates
  itself, and supports development. It is a one-time purchase after a 15-day free trial, with no subscription.
- **[GitHub release](https://github.com/damt-xyz/laydown/releases/latest)**: free builds of the same open-source app.

| Platform | Download |
|----------|----------|
| Windows 10/11, 64-bit | Portable `.zip` (unzip, run `Laydown.exe`) or `.msix` installer |
| macOS 11+, Apple silicon or Intel | `.dmg` (`arm64` or `x86_64`), drag to Applications |
| Linux, 64-bit (X11 or Wayland) | `.tar.gz` (extract, run `./laydown`) |

The GitHub builds are not code-signed, so Windows and macOS warn on the first run.
[Install and uninstall](docs/user/install.md) covers the warnings, the `.msix` certificate step, first run and
removal.

## How it works

1. Open a PDF: the button, `Ctrl+O`, or drag it onto the window.
2. Pick your sheet size and how many pages go on it.
3. Check the preview. That is your printed sheet.
4. Click **Generate PDF**, or print the sheets straight away.

## Documentation

- [Install and uninstall](docs/user/install.md)
- [Features](docs/user/features.md)
- [Using Laydown](docs/user/how-it-works.md)
- [Command line](docs/user/command-line.md)
- [FAQ](docs/user/faq.md)

[All docs](docs/README.md) has the full list, including building from source.

## Contributing

- Issues and pull requests are welcome.
- You speak one of the languages better than our translation does?
  [Translations](docs/development/translations.md) says how to correct it.
- Every change needs passing tests and a [CHANGELOG](CHANGELOG.md) entry. The engine (`laydown/engine/`) must stay
  free of Qt so it can be tested on its own.
- [Build from source](docs/development/build-from-source.md) has the steps; project conventions are in
  [AGENTS.md](AGENTS.md), and [ROADMAP.md](ROADMAP.md) is what's next.

## Development & AI disclosure

Laydown is designed, directed and maintained by [damt.xyz](https://damt.xyz) with extensive use of generative AI tools, from start to finish: most of the application code and tests, the documentation, packaging and build automation, the website, the store listing and other marketing materials, and ongoing maintenance.

This applies only to how Laydown is made and marketed. At runtime Laydown uses no AI model: it arranges your pages with fixed, deterministic rules on your own computer, and nothing is sent anywhere.

Throughout, a real person steers the work and decides what is released.

## License

Laydown's source code is licensed under the [GNU Affero General Public License v3.0](LICENSE) (`AGPL-3.0-only`; see [NOTICE](NOTICE) and [LICENSING.md](LICENSING.md)).
Prebuilt bundles that package PyMuPDF (GNU AGPL-3.0) and PyQt6 (GNU GPL-3.0) remain subject to those libraries' licenses.

Copyright © 2026 [damt.xyz](https://damt.xyz) and contributors. The license covers the code. It doesn't cover the Laydown and damt.xyz
names and logos, so forks should use their own.

Provided "as is", without warranty. **Check your output before you commit a job to press.**
