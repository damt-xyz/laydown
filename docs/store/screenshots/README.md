# Store pictures

The eight Microsoft Store pictures (3840x2160), in the same style as Eqho's. What each one shows is in the "Pictures"
section of [`../LISTING.md`](../LISTING.md). The finished ones are in [`../store-pictures/`](../store-pictures/).

| File | What it does |
| --- | --- |
| `parts.py` | Makes the sheets with Laydown's own engine, and takes a picture of the app's window. |
| `slides.html` | All eight pictures as one page: `?s=1` to `?s=8`. Texts, positions and colours are here. |
| `draw.mjs` | Draws `slides.html` in full size with a Chromium browser. |
| `fonts/` | Inter, SIL Open Font License. |

## Draw them again

On Windows, with the app's Python environment and Node with `playwright-core`. `W` is any empty work folder.

```powershell
python docs\store\screenshots\parts.py W
$env:NODE_PATH = "<folder>\node_modules"; $env:BROWSER_CHANNEL = "msedge"
node docs\store\screenshots\draw.mjs W docs\store\store-pictures
```

For a quick look, add `0.5` for the size and the numbers of the pictures: `draw.mjs W out 0.5 1,4`.

## Rules

One headline, one short line, one object. Dark and light take turns. No laptops, no badges, no flags, no names of other
apps, no small texts. Every sheet is a real one, and everything shown must be true in the app.
