# Licensing

## Project source license

**Laydown**'s original source code and documentation are released under the [**Apache License, Version 2.0 (Apache-2.0)**](https://www.apache.org/licenses/LICENSE-2.0). The full legal text is in [`LICENSE`](LICENSE). Attribution and third-party notices are in [`NOTICE`](NOTICE).

SPDX identifier: **Apache-2.0** (see `pyproject.toml`).

## Copyright

```
Copyright 2026 Daniel Mitev
Public attribution: Daniel Mevit (@danielmevit)
```

## Prebuilt binaries & third-party runtime dependencies

Runtime dependencies (**PyQt6**, **PyMuPDF**, Qt, and others) remain under **their own** licenses:
- **PyMuPDF** is licensed under **GNU AGPL-3.0** (unless used under a commercial Artifex license).
- **PyQt6** is licensed under **GNU GPL-3.0** (unless used under a commercial Riverbank license).

Because prebuilt Laydown executables and installer bundles package **PyMuPDF** and **PyQt6**, those distributed bundles remain subject to **GNU AGPL-3.0** and **GNU GPL-3.0** compliance obligations for the bundled libraries. When installing from source via `pip`, refer to each dependency's package metadata and upstream license text.

## No warranty; use at your own risk

The software is provided **"as is"**, without warranty of any kind (express or implied), to the extent permitted by applicable law. **You use Laydown at your own risk.** The authors and contributors are not liable for any damage or loss arising from use, including incorrect imposition, misprinted jobs, or corrupted files. The complete disclaimer of warranty and limitation of liability is in the [`LICENSE`](LICENSE) file (Apache License 2.0 sections 7 and 8).

## Legacy code

The `_legacy/v1/` tree is archived historical code; unless otherwise marked in a file, it is under the same **Apache-2.0** license as the rest of this repository.
