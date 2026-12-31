# Laydown: handoff

**For whoever continues, person or AI. You need nothing but this file to start.** It says what Laydown is, what is
finished, what to do next, and the rules. Last updated: 2026-12-31, version 0.4.8.

---

## 0. Where things stand right now

The first box without a tick is where to continue. The owner said **yes** to all of these on 2026-12-31.

- [x] Languages, tour, printing and the Store version merged into `dev` (pull request #2)
- [x] Store upload folder with texts, pictures and steps: `C:\Vibe Coding\laydown\store-upload-0.4.8`
- [x] Pull request #3 (`release/0.4.8` into `dev`): tests green, then merge
- [x] Pull request from `dev` into `main`, merge (this also publishes the website)
- [ ] Tag `v0.4.8` is set on `main`; the release appears by itself once all four builds are done (section 5)
- [ ] Release notes: what is new, and the two bugs of 0.4.7 (section 7)
- [x] Store package built from `v0.4.8`, checked, and in folder 1 of the upload folder
- [ ] **Owner:** upload to the Microsoft Store (section 3, step 1)

---

## 1. In one minute

- **Laydown** is a desktop program that lays the pages of a PDF out on printing sheets: booklets, business cards, labels,
  tickets, handouts. Python, PyQt6 for the window, PyMuPDF for the PDFs. Windows, macOS, Linux.
- **Two channels.** GitHub releases: free, no limit, nothing to buy. Microsoft Store: paid.
- **Finished:** 0.4.8 is released on GitHub. The Store package, texts and pictures for 0.4.8 are ready in a folder.
- **Not finished:** the Store still has the old version, with the old price. The owner has to upload it (section 3).

| Thing | Where |
|---|---|
| Code | <https://github.com/damt-xyz/laydown>, on the owner's PC in `C:\Vibe Coding\laydown\repo` |
| Python environment | `C:\Vibe Coding\laydown\venv` |
| **Store upload folder** | `C:\Vibe Coding\laydown\store-upload-0.4.8` (package, 8 pictures, texts, steps) |
| Releases | <https://github.com/damt-xyz/laydown/releases> |
| Store page | <https://apps.microsoft.com/detail/9NK737K3435N> |
| Website | <https://laydown.damt.xyz/>, made from `site/` (Astro), published by itself when `main` changes |
| What changed, per version | `CHANGELOG.md` |
| Plans and ideas | `ROADMAP.md` |

---

## 2. Rules of the owner

1. **Never merge, release, or push to `main` without a clear yes from the owner.** "Maybe" is not a yes.
2. Work on a branch, then a pull request into `dev`. `main` only gets `dev`, for a release.
3. Commit as `damt.xyz and contributors <dev@damt.xyz>`. No personal names or e-mail addresses in the code or commits.
4. Never post the CLA sign-off comment for the owner.
5. `certs/` holds the private signing keys. It is not in git, and must never get there or anywhere else.
6. Store texts: no links to the code, no names of other programs, no invented discounts.
7. Layout must be exact: one axis, equal gaps, equal heights. Measure it, then show before and after pictures.
8. Talk to the owner in short, plain sentences. Say honestly what was not tested.

---

## 3. What to do next, in this order

### Step 1 (owner): put 0.4.8 into the Microsoft Store
Open `C:\Vibe Coding\laydown\store-upload-0.4.8\START HERE.txt` and follow it. It has every field with the text to paste.
The steps are: create the monthly add-on, then one update with package, price, texts and pictures. An AI cannot do
this: it needs the owner's Partner Center login.

What changes in the Store:

| | Today (0.4.7) | With 0.4.8 |
|---|---|---|
| Free | trial, 15 days | 3 PDFs a day, for ever (Partner Center: free trial **Unlimited**) |
| Lifetime | $9.99 | $29.99 |
| Monthly | none | $3.99, a subscription add-on |

Everyone who already bought Laydown stays unlimited; nothing has to be moved. How the program decides that:
`docs/store/SUBMISSION.md`, section 4, and `laydown/ui/shop.py`.

### Step 2 (owner): look at it before everyone gets it
A real purchase was **never tested**, because Windows has no pretend Store. Best is a package flight for the owner's own
account first. Five cases to look at: bought before (no counter), free (counter and two prices), subscribing, a
subscription that ended, and **an account whose 15-day trial ran out**. Microsoft does not say whether that last one
gets the new free version by itself.

### Step 3 (AI): once the new Store version is live, correct the texts about the price
These still say "15-day trial, buy once, no subscription", which is right only until then:
- `README.md`, section Install
- `docs/user/faq.md` (first answer) and `docs/user/install.md` (first section)
- `site/src/i18n/en.json`: `meta.description`, `hero.trial`, `start.title`, `start.body`, `faq.a1`

The privacy page is already right for both versions.

### Step 4 (AI): smaller things
- The website's feature list does not show what is new in 0.4.8 (cards and labels, tickets, printing, 29 languages, the
  tour) and still has pictures of the old window.
- **Translations:** 28 languages made by AI and checked by machine only. A native speaker should read them, first of all
  the Balkan languages, Czech and Slovak. How to correct one: `docs/development/translations.md`.
- **A booklet on a real printer that prints both sides** was never tried. Printing was checked with "Microsoft Print to PDF".
- The Store listing exists in English only. Partner Center takes one per language.
- winget, and the ideas in `ROADMAP.md`.

---

## 4. How to run and test

In PowerShell, in `C:\Vibe Coding\laydown\repo`:

```powershell
..\venv\Scripts\python.exe -m laydown            # start the app
..\venv\Scripts\python.exe -m pytest -q -n 4     # all tests, about 45 seconds
..\venv\Scripts\python.exe -m laydown --smoke    # self-check, end to end
$env:LAYDOWN_SHOP = "pretend"                    # then start the app: the Store version with a make-believe shop
..\venv\Scripts\python.exe tools\translations.py check
```

More than 4 test workers can use up the memory of the owner's PC. GitHub runs all tests on Windows, macOS and Linux for
every pull request (`.github/workflows/test.yml`).

On another computer: Python 3.11, then `pip install -e ".[dev]"`.

---

## 5. How to release (after the owner's yes)

1. On a branch: the version in `laydown/__init__.py` (the only place), the heading in `CHANGELOG.md`, section 1 here.
2. Pull request into `dev`, tests green, merge. Then a pull request from `dev` into `main`, merge. `main` is protected: the
   merge is refused until the check "CLAAssistant" is done, about 10 seconds. Look that it really says *merged*.
3. Dry run, publishes nothing: `gh workflow run release.yml -R damt-xyz/laydown --ref main`. All four builds must be green.
4. Check that `main` has the new version (`git show origin/main:laydown/__init__.py`), then tag it:
   ```bash
   git tag -a vX.Y.Z -m "Laydown X.Y.Z" && git push origin vX.Y.Z
   ```
   `release.yml` builds Windows, macOS (two) and Linux and publishes only if all four worked.
5. Add what is new to the release notes: `gh release edit vX.Y.Z -R damt-xyz/laydown --notes-file notes.md`.

**Store package.** Unsigned, because Microsoft signs it. All four values matter: without `display_name` Partner Center
refuses the package (that happened with 0.4.6).

```bash
gh workflow run store.yml -R damt-xyz/laydown --ref main \
  -f identity_name="Mevit.Laydown" \
  -f publisher="CN=FC84DC20-8F99-4304-B4A8-3C0DA3D25EF4" \
  -f publisher_display="damt.xyz" \
  -f display_name="Laydown - Print Layouts"
gh run download <run id> -R damt-xyz/laydown -n laydown-store-msix
```

`publisher_display` must be exactly the publisher display name of the account. The store page still showed "Mevit" on
2026-12-31; if Partner Center refuses "damt.xyz", build again with "Mevit".

Upload it **once** in Partner Center and wait. 0.4.7 got stuck because it was uploaded again while the first was still
being checked.

**Signing.** The MSIX on GitHub is signed with the project's own certificate (`CN=LaydownTeam`, valid until 2031), from the
repository secrets `LAYDOWN_CERT_PFX_B64` and `LAYDOWN_CERT_PASSWORD`; the backup is in `certs/`. It must stay the same
certificate, or everybody has to trust a new one.

---

## 6. How the code is built

| Part | What it does |
|---|---|
| `laydown/engine/` | All PDF work. **Never imports Qt** (a test checks it) |
| `laydown/engine/service.py` | Draws the preview and exports in a process of its own, so a broken PDF cannot take the window down |
| `laydown/ui/schema.py` | Every setting is declared here; the panel builds itself from it. Never build controls by hand |
| `laydown/engine/capabilities.py` | Says what the engine can do. A setting the engine ignores fails the tests |
| `laydown/ui/main_window.py`, `preview_panel.py` | The window and the preview |
| `laydown/ui/tour.py` | The tour; its steps are the list `STEPS` |
| `laydown/ui/shop.py`, `unlimited.py` | Only in the Store version: the 3 a day, the prices, the purchase |
| `laydown/i18n.py`, `laydown/locale/` | Languages. Every text goes through `tr("English text")` |
| `packaging/`, `site/` | Installers, website |

New text in the window: write it in English inside `tr()`, run `tools\translations.py update`, fill in the new lines. A
missing translation fails the tests.

**Read next:** `AGENTS.md` (working rules), `docs/ai/START_HERE.md` (orientation), `docs/ai/GOTCHAS.md` (**traps that already
cost time, read it before you debug**), `docs/ai/DECISIONS.md` (why things are the way they are).

---

## 7. Good to know

- **Two bugs of 0.4.7 and earlier gave wrong prints:** pages cropped in another program lost artwork, and small booklet
  pages left a white strip at the fold. Both are fixed in 0.4.8.
- "3 a day" counts different jobs. The same file again and the built-in sample do not count. If Windows cannot say
  whether somebody paid, there is no limit: nobody who paid may be held up.
- The program was called PressReady up to 0.3.0. Old releases keep that name.
- There is no 32-bit Windows version, because PyQt6 has none.
- **Pictures:** the Store pictures are drawn by `docs/store/screenshots/` (see its README). The README pictures are
  the window at 1200 x 735 on a plain background.
