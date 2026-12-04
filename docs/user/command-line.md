# Command line

Laydown's engine can run without the interface. The command line never loads Qt, so it works on servers and in
scripts. These commands run from a source install (see [Build from source](../development/build-from-source.md)).

```bash
python -m laydown impose SRC.pdf -o OUT.pdf [--preset P.json] [--set TARGET=VALUE ...] [--force]
python -m laydown preflight SRC.pdf [--preset ...] [--set ...] [--json]
```

- `impose` writes the imposed PDF. `--preset` loads a preset saved from the app; `--set` changes single settings,
  for example `--set layout.scaling=fit`. `--force` exports even when preflight finds an error.
- `preflight` only checks the job and prints the warnings; `--json` gives machine-readable output.

Exit codes: `0` ok, `1` error, `2` blocked by a preflight error.
