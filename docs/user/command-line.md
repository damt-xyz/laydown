# Command line

Laydown's engine can run without the interface. The command line never loads Qt, so it works on servers and in
scripts.

- **Windows download:** use `laydown-cli.exe`, next to `Laydown.exe`.
- **From source:** use `python -m laydown` (see [Build from source](../development/build-from-source.md)).

The examples below say `laydown` for either.

## One job

```bash
laydown impose menu.pdf -o menu-sheets.pdf --template "booklet on a4"
laydown impose front.pdf back.pdf -o cards.pdf --template cards --set sheet.preset=A3
laydown impose book.pdf -o book-sheets.pdf --preset mybook.laydown.json
```

Several sources are joined in order. Settings come from three places, each overriding the one before:

1. `--template NAME`: a ready-made job. `laydown templates` lists them; the start of a name is enough.
2. `--preset FILE`: a preset saved from the app.
3. `--set TARGET=VALUE`: one setting, as often as you like. `laydown settings` lists them all with their values.

| Option | |
|--------|---|
| `--force` | Write the file even when preflight finds an error |
| `--password` | For locked PDFs |

## A folder of files

```bash
laydown batch incoming -o imposed --template "handout"
laydown batch incoming -o imposed --template "handout" --watch
```

Each file becomes one PDF in the output folder, named after its source with `-imposed` added (`--suffix` changes
that). Files whose result is already newer than the source are skipped, unless you add `--overwrite`. One file that
fails does not stop the others.

With `--watch` it keeps running as a hot folder: files are imposed as they arrive, once they have finished copying.
Stop it with Ctrl+C.

## Checking only

```bash
laydown preflight menu.pdf --template "booklet on a4"
laydown preflight menu.pdf --json
```

## Exit codes

`0` ok, `1` error (for `batch`: at least one file failed), `2` stopped by a preflight error.
