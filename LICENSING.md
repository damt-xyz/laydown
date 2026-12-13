# Licensing

## Project source license

**Laydown**'s original source code and documentation are released under the [**GNU Affero General Public License, Version 3.0 (AGPL-3.0-only)**](https://www.gnu.org/licenses/agpl-3.0.html). The full legal text is in [`LICENSE`](LICENSE). Attribution and third-party notices are in [`NOTICE`](NOTICE).

SPDX identifier: **AGPL-3.0-only** (see `pyproject.toml`).

External pull requests require signing the [damt.xyz Contributor License Agreement (CLA.md)](https://github.com/damt-xyz/.github/blob/main/CLA.md).

## Copyright

```
Copyright 2026 damt.xyz and contributors
```

## Prebuilt binaries & third-party runtime dependencies

Runtime dependencies (**PyQt6**, **PyMuPDF**, Qt, and others) remain under **their own** licenses:
- **PyMuPDF** is licensed under **GNU AGPL-3.0** (unless used under a commercial Artifex license).
- **PyQt6** is licensed under **GNU GPL-3.0** (unless used under a commercial Riverbank license).

Because prebuilt Laydown executables and installer bundles package **PyMuPDF** and **PyQt6**, those distributed bundles remain subject to **GNU AGPL-3.0** and **GNU GPL-3.0** compliance obligations for the bundled libraries. When installing from source via `pip`, refer to each dependency's package metadata and upstream license text.

## No warranty; use at your own risk

The software is provided **"as is"**, without warranty of any kind (express or implied), to the extent permitted by applicable law. **You use Laydown at your own risk.** The authors and contributors are not liable for any damage or loss arising from use, including incorrect imposition, misprinted jobs, or corrupted files. The complete disclaimer of warranty and limitation of liability is in the [`LICENSE`](LICENSE) file (GNU AGPL-3.0 sections 15 and 16).

## Legacy code

The `_legacy/v1/` tree is archived historical code; unless otherwise marked in a file, it is under the same **AGPL-3.0-only** license as the rest of this repository.
