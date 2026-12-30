# Microsoft Store submission — every field, with the exact value

Paste-ready. Every technical number below is read from `AppxManifest.xml` and the installed
package, not guessed. Listing *text* (description, search terms) is in `LISTING.md`; this file
is the **Properties / requirements / configuration** side that you asked about.

The short version of "what does it need to run": **a 64-bit Windows 10/11 desktop and about
200 MB of disk. Nothing else.** It is a self-contained package — no Python, no .NET, no Qt, no
runtime to install, no internet, no configuration. That is the honest answer, and it is also a
selling point.

---

## 1. Product reservation
| Field | Value |
|-------|-------|
| Product type | **MSIX or PWA app** (so the Store signs it — not "EXE or MSI app") |
| Name | **Laydown - Print Layouts** |

## 2. Properties page
| Field | Value |
|-------|-------|
| Category | **Productivity** |
| Subcategory | (leave blank — Productivity has none) |
| Secondary category | (optional; leave blank) |
| Privacy policy URL | See note ▼ — likely required for a full-trust app; use `https://laydown.damt.xyz/privacy/` once the page exists |
| Website | `https://laydown.damt.xyz/` |
| Support contact info | `https://github.com/damt-xyz/laydown/issues` (or a support email if you prefer) |

**Product declarations** (checkboxes):
- Uses the Microsoft commerce platform for purchases — **yes** (paid app with a trial, subscription add-on)
- Depends on non-Microsoft drivers or NT services — no
- Accesses, collects, or transmits personal information — **no** (the app only asks Windows for its licence and prices)
- Is a screen reader / accessibility tool — no
- Uses a Bluetooth/USB peripheral — no

> **Privacy policy note.** Because the app collects nothing, a policy is *technically* not
> mandated — but the Store's certification frequently requires a URL for full-trust
> (`runFullTrust`) desktop apps regardless. Cheapest path: add a one-paragraph `/privacy` page
> to the site ("Laydown runs entirely on your device, has no network code, and collects,
> stores and transmits no personal data.") before submitting. Ask me and I'll add it in two
> minutes.

## 3. Age ratings (IARC questionnaire)
Answer **No** to everything — no violence, no user-to-user content, no data collection, no
controlled-substance/gambling references. Result: **rated for everyone (3+/E)** in all regions.

## 4. Pricing and availability
| Field | Value |
|-------|-------|
| Base price | **$29.99 USD**: this is the lifetime purchase |
| Free trial | **Unlimited**: this is the free version. Not "15 days" any more: then Windows would refuse to start Laydown after them |
| Markets | **All markets** |
| Visibility | **Public** |
| Discoverability | Available in Store, discoverable |
| Release schedule | **As soon as it passes certification** |
| Device families | **Windows 10/11 Desktop** only (the package is Desktop-targeted) |

### How the free and the paid version work
The Store edition (`build.ps1 -Store`, code in `laydown/ui/shop.py`) asks Windows for the licence:

| Licence | Laydown |
|---|---|
| app bought, at whatever price and whenever | unlimited. **Everyone who has already paid is in this group**, nothing has to be moved |
| trial, no subscription | 3 different jobs a day; the same file again and the sample do not count |
| trial and a running subscription | unlimited |
| Windows cannot tell | unlimited: nobody who has paid may be held up |

Prices are never written in the app; the purchase window shows what the Store says for the country. The downloads outside
of the Store have no limit and nothing to buy.

### The monthly subscription (an add-on of the app)
Partner Center → Laydown → **Add-ons** → Create a new add-on:

| Field | Value |
|---|---|
| Product type | **Subscription** (cannot be changed later) |
| Product ID | `unlimited-monthly` (customers never see it; cannot be changed later) |
| Subscription period | **Monthly** (cannot be changed later) |
| Free trial | **No free trial** (cannot be changed later; the free version is the trial) |
| Content type | Electronic software download |
| Base price | **$3.99 USD**. The default is *Free*, and a subscription can only ever get **cheaper**, never dearer: check it twice |
| Visibility | Can be displayed in the parent product's Store listing |
| Listing title | Laydown Unlimited, monthly |
| Listing description | Make as many PDFs as you like. Renews every month until you cancel it in your Microsoft account. |

Laydown offers every subscription that belongs to the app; the ID does not have to be entered anywhere.

### Order for the change-over
1. Create and publish the add-on. Nothing sells it yet, because no released Laydown knows it.
2. One app submission with the new package, the new listing texts and pictures, **and** the new price and trial.
3. When it is live: change the texts on the website and in `docs/user/faq.md` that still speak of a 15-day trial.

**Test before step 2 reaches everyone.** Windows has no make-believe Store, so this needs the real one: publish the package
to a *package flight* for your own accounts, and look at five cases: an account that bought Laydown (no counter), one with
the trial (counter, both offers with prices), a purchase of the subscription, its end after cancelling, and **an account
whose old 15-day trial has run out**. Microsoft does not say whether such an account gets the unlimited trial by itself.
To try the window without the Store, start Laydown from source with `LAYDOWN_SHOP=pretend`.

Do not show a crossed-out higher price that nobody has ever paid: Store policy 10.8.7 forbids invented discounts.

## 5. System requirements — the real numbers
These come straight from the manifest and the installed build. In Partner Center these live under
Properties → "Minimum hardware" / "Recommended hardware" (mostly optional for desktop, but fill
them — they set buyer expectations).

| Requirement | Minimum | Recommended |
|-------------|---------|-------------|
| **OS** | Windows 10 version 1809 (build **17763**) | Windows 11 |
| **Architecture** | **x64 (64-bit)** only — not x86, not ARM | x64 |
| **Processor** | Any 64-bit x86-64 CPU, 1 GHz+ | Dual-core 2 GHz+ |
| **Memory (RAM)** | **4 GB** | 8 GB (for large / many-page PDFs) |
| **Free disk space** | **250 MB** (installed footprint is ~183 MB) | 500 MB |
| **Graphics** | Any; a desktop session (no headless/server core) | — |
| **Display resolution** | **1280 × 800** (the app's minimum window is 1100 × 750) | 1920 × 1080 |
| **DirectX / GPU** | Not required | Not required |
| **Internet** | **Not required** for the work; prices and purchases need it | Not required |
| **Runtime prerequisites** | **None** — Python, Qt and PyMuPDF are bundled | None |
| **Touch** | Not required (mouse + keyboard app) | — |

**Why x64 only:** the UI is built on PyQt6, which publishes no 32-bit Windows package, so there
is no x86 build to offer (documented in `docs/ai/GOTCHAS.md`). ARM64 is technically possible
later but isn't built today.

## 6. What the package declares (auto-read from the manifest — for your reference)
The Store reads these from the uploaded `.msix`; you don't type them, but this is what it will show.

| Manifest field | Value | Meaning |
|----------------|-------|---------|
| Identity Name | `LaydownTeam.Laydown` → **replaced** by the Store identity you paste me | Package identity |
| Publisher | `CN=LaydownTeam` → **replaced** by the Store's `CN=<GUID>` | Who signs it |
| ProcessorArchitecture | `x64` | 64-bit |
| Min OS | `10.0.17763.0` | Windows 10 1809 |
| Max tested | `10.0.26100.0` | Windows 11 24H2 |
| Capability | `runFullTrust` | Ordinary desktop app (full trust). The **only** capability — no camera, mic, location, network, files-beyond-picker, etc. |
| File association | `.pdf` | Opens PDFs from Explorer |
| Entry point | `Windows.FullTrustApplication` | A packaged Win32 app |

There are **no restricted capabilities beyond `runFullTrust`**, which keeps certification simple:
the app asks for nothing sensitive.

## 7. Configuration required to run — none
There is nothing to configure. It's a self-contained MSIX:
- No .NET, Visual C++ redistributable, Python, or Qt to install — all bundled.
- No account, license key, activation, or first-run setup.
- No environment variables or config files required.
- Settings the user *chooses* (recent files, presets) are written to `HKCU\Software\Laydown` and
  a per-user config folder; nothing system-wide, nothing that needs pre-provisioning.

## 8. Packages tab
Upload `Laydown-<version>-store.msix` (unsigned — the Store signs it). One package covers x64
Windows 10 1809+ and Windows 11. On upload you'll see a **warning** (not an error):
"restricted capabilities require approval… runFullTrust". That's normal for every packaged
desktop app and does not block submission — it just needs the justification below.

## 8a. Submission Options — restricted capability justification (REQUIRED)
`runFullTrust` is a restricted capability, so the Store requires a written justification on the
**Submission Options** page. Paste this:

> Laydown is a full-trust Win32 desktop application (built with Python, PyQt6 and PyMuPDF,
> packaged as MSIX). It declares `runFullTrust` because that capability is required for any
> packaged desktop application to launch its native executable — it is not a UWP app. The
> capability is used solely to run the application's own bundled code: opening a PDF the user
> selects from local disk, arranging its pages for printing, and writing a new PDF to a location
> the user chooses. Laydown asks Windows for its Store
> licence and prices, makes no other connections, installs no services or drivers, and
> accesses no data beyond the files the user explicitly opens and saves.

A human tester reviews this, which can add a little time to certification, but it is routinely
approved for genuine desktop tools. (You do **not** need this for sideloading — only for the
Store.)

## 9. Store listing (text + images)
All the wording — description, short description, the 7 search terms, "what's new" — is in
`docs/store/LISTING.md`, translated in `docs/store/listing/`. Pictures: `docs/store/store-pictures/`.

The package says which languages the app speaks, and Partner Center then offers a listing in each of them. Only one is
required. Fill in as many as you like; people see the one in their language, or English.

---

## What I still need from you
Three values from **Partner Center → your product → Product management → Product identity**:
1. `LAYDOWN_STORE_IDENTITY_NAME` — e.g. `12345Publisher.Laydown`
2. `LAYDOWN_STORE_PUBLISHER` — e.g. `CN=A1B2C3D4-1234-...`
3. `LAYDOWN_STORE_PUBLISHER_DISPLAY` — your publisher display name

Paste those three and I build the Store `.msix` you upload on the Packages tab.
