# Build from source

You need Python 3.10 or later. Any platform works.

## Run from source

```bash
git clone https://github.com/damt-xyz/laydown.git
cd laydown
pip install -e .
python -m laydown
```

## Tests and checks

```bash
pip install -e ".[dev]"
pytest                          # the full suite, no display needed
python -m laydown --smoke       # end-to-end check, exits 0 or 1
```

The engine (`laydown/engine/`) doesn't import Qt, so it is testable on its own. Every setting the UI offers has to be
one the engine actually honours, or the test suite fails. That's deliberate; the story behind it is in
[docs/ai/DECISIONS.md](../ai/DECISIONS.md).

The headless [command line](../user/command-line.md) never loads Qt either.

## Release builds

Release builds are made by `.github/workflows/release.yml` with PyInstaller, one job per platform; each job runs the
tests and the smoke check before packaging. The packaging scripts are in `packaging/`.

## Project notes

Start at [AGENTS.md](../../AGENTS.md), then [docs/ai/START_HERE.md](../ai/START_HERE.md).
[ROADMAP.md](../../ROADMAP.md) is what's next; [CHANGELOG.md](../../CHANGELOG.md) is what happened.
