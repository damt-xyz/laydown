"""
Headless command-line interface for Laydown.

Imposes and preflights PDFs without loading Qt: one job, a folder of them, or a hot
folder that is watched. Exit codes: 0 done, 1 error, 2 stopped by a preflight error.
"""

import argparse
import copy
import json
import os
import sys
import time
import traceback
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple

from laydown.engine.capabilities import assign
from laydown.engine.data_model import NUP_AS_MANY_AS_FIT, NUP_CUSTOM, Project
from laydown.engine.impose import Job, is_same_file, write_atomically
from laydown.engine.inspection import inspect_document
from laydown.engine.preflight import Finding, Severity, locked_finding, preflight, step_finding
from laydown.engine.source import PasswordNeeded, is_supported, prepare
from laydown.ui.presets import load_preset
from laydown.ui.schema import all_controls, all_sections, defaults, effective, is_visible
from laydown.ui.templates import TEMPLATES

#: Words for the two values of layout.nup that are choices, not counts.
_NUP_WORDS = {"fit": NUP_AS_MANY_AS_FIT, "custom": NUP_CUSTOM}


class CLIUsageError(Exception):
    """Raised for command-line syntax and usage errors."""
    pass


class CLIArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises CLIUsageError on bad options rather than sys.exit(2)."""

    def error(self, message: str) -> None:
        raise CLIUsageError(message)

    def exit(self, status: int = 0, message: Optional[str] = None) -> None:
        if message:
            sys.stderr.write(message)
        raise SystemExit(status)


def format_finding_human(finding: Finding) -> str:
    """Format a single finding for human-readable output."""
    line = f"{finding.severity.value}: {finding.message}"
    if finding.detail:
        line += f"\n  {finding.detail}"
    return line


def coerce_setting(target: str, raw_value: str, defaults_map: Dict[str, Any]) -> Any:
    """
    Coerce raw_value according to the target's default type.

    Allowed types in schema defaults: bool, int, float, str, Enum.
    """
    if target not in defaults_map:
        raise ValueError(f"Unknown setting target: {target!r}")

    default_val = defaults_map[target]

    if isinstance(default_val, bool):
        val = raw_value.strip().lower()
        if val in ("true", "1", "yes"):
            return True
        elif val in ("false", "0", "no"):
            return False
        raise ValueError(
            f"Invalid value for {target!r}: {raw_value!r}. "
            "Allowed values: true, false, 1, 0, yes, no"
        )
    elif isinstance(default_val, int):
        if target == "layout.nup" and raw_value.strip().lower() in _NUP_WORDS:
            return _NUP_WORDS[raw_value.strip().lower()]
        try:
            return int(raw_value.strip())
        except ValueError:
            raise ValueError(
                f"Invalid value for {target!r}: {raw_value!r}. Expected an integer."
            )
    elif isinstance(default_val, float):
        try:
            return float(raw_value.strip())
        except ValueError:
            raise ValueError(
                f"Invalid value for {target!r}: {raw_value!r}. Expected a float."
            )
    elif isinstance(default_val, Enum):
        enum_cls = type(default_val)
        val_clean = raw_value.strip()
        val_lower = val_clean.lower()
        # Case-insensitive member name match
        for member in enum_cls:
            if member.name.lower() == val_lower:
                return member
        # Case-insensitive or exact value match
        for member in enum_cls:
            if str(member.value).lower() == val_lower:
                return member
        # The start of a name is enough if it can only be one of them: "fit", "booklet".
        starts = [m for m in enum_cls if m.name.lower().startswith(val_lower)
                  or str(m.value).lower().startswith(val_lower)]
        if val_lower and len(starts) == 1:
            return starts[0]
        allowed = [m.name for m in enum_cls] + [str(m.value) for m in enum_cls]
        seen = set()
        allowed_unique = [x for x in allowed if not (x in seen or seen.add(x))]
        raise ValueError(
            f"Invalid value for {target!r}: {raw_value!r}. "
            f"Allowed values: {', '.join(allowed_unique)}"
        )
    elif isinstance(default_val, str):
        return raw_value

    return raw_value


def find_template(name: str) -> Dict[str, Any]:
    """The settings of a built-in template, by its name or the start of it."""
    wanted = name.strip().lower()
    matches = [t for t in TEMPLATES if t.name.lower() == wanted] or [
        t for t in TEMPLATES if t.name.lower().startswith(wanted)]
    if len(matches) != 1:
        names = "; ".join(t.name for t in (matches or TEMPLATES))
        raise ValueError(f"{'Several templates match' if matches else 'No template called'} "
                         f"{name!r}. Choose from: {names}")
    return matches[0].values


def build_project(
    src_path: str,
    preset_path: Optional[str] = None,
    set_args: Optional[List[str]] = None,
    template: Optional[str] = None,
    more_sources: Sequence[str] = (),
    password: str = "",
) -> Project:
    """Build a Project from defaults, then a template or preset, then --set overrides."""
    values = defaults()
    values["preprocessors"] = []
    values["marks"] = []

    if template:
        values.update(find_template(template))
    if preset_path:
        values.update(load_preset(preset_path))

    given = []
    defaults_map = defaults()
    for item in set_args or ():
        if "=" not in item:
            raise ValueError(f"Invalid --set format {item!r}: expected TARGET=VALUE")
        target, raw_value = item.split("=", 1)
        target = target.strip()
        values[target] = coerce_setting(target, raw_value, defaults_map)
        given.append(target)
    if {"layout.rows", "layout.cols"} & set(given) and "layout.nup" not in given:
        values["layout.nup"] = NUP_CUSTOM  # nobody sets rows for any other reason
    _warn_about_idle_settings(values, given)

    project = Project()
    for target, value in effective(values).items():
        assign(project, target, copy.deepcopy(value))
    project.source_pdf_path = src_path
    project.extra_source_paths = list(more_sources)
    if password:
        project.source_passwords = {p: password for p in project.source_paths()}
    return project


def _warn_about_idle_settings(values: Dict[str, Any], given: List[str]) -> None:
    """A setting that does nothing with the others as they are deserves a word."""
    for section in all_sections():
        for control in section.controls:
            if control.target in given and not (
                    is_visible(section, values) and is_visible(control, values)):
                sys.stderr.write(
                    f"warning: {control.target} has no effect with these settings\n")


# ── arguments ────────────────────────────────────────


def _add_job_options(parser: argparse.ArgumentParser) -> None:
    """How the pages are laid out: the same for every command."""
    parser.add_argument("--template", metavar="NAME",
                        help="start from a built-in job (see 'laydown templates')")
    parser.add_argument("--preset", metavar="FILE", help="start from a preset saved in the app")
    parser.add_argument("--set", action="append", default=[], metavar="TARGET=VALUE",
                        help="change one setting (see 'laydown settings'); repeat as needed")
    parser.add_argument("--password", default="", help="password for locked PDFs")


def _build_parser() -> CLIArgumentParser:
    parser = CLIArgumentParser(
        prog="laydown",
        description="Laydown: lay PDF pages out on printing sheets, without the window.",
    )
    commands = parser.add_subparsers(dest="subcommand", required=True)

    impose_p = commands.add_parser("impose", help="impose one job")
    impose_p.add_argument("src", nargs="+", help="PDFs or images; several are joined in order")
    impose_p.add_argument("-o", "--output", required=True, help="the PDF to write")
    impose_p.add_argument("--force", action="store_true",
                          help="carry on even if preflight finds errors")
    _add_job_options(impose_p)

    batch_p = commands.add_parser(
        "batch", help="impose many files with the same settings, or watch a folder")
    batch_p.add_argument("inputs", nargs="+", help="files, or folders of them")
    batch_p.add_argument("-o", "--output", required=True, metavar="FOLDER",
                         help="folder to write to; created if missing")
    batch_p.add_argument("--suffix", default="-imposed", help="added to each file name")
    batch_p.add_argument("--overwrite", action="store_true",
                         help="make files again that are newer than their source")
    batch_p.add_argument("--watch", action="store_true",
                         help="keep running and impose files as they arrive (Ctrl+C stops)")
    batch_p.add_argument("--every", type=float, default=2.0, metavar="SECONDS",
                         help="how often --watch looks (default 2)")
    batch_p.add_argument("--force", action="store_true",
                         help="carry on even if preflight finds errors")
    _add_job_options(batch_p)

    pf_p = commands.add_parser("preflight", help="check a job without writing anything")
    pf_p.add_argument("src", nargs="+", help="PDFs or images; several are joined in order")
    pf_p.add_argument("--json", action="store_true", help="findings as a JSON list")
    _add_job_options(pf_p)

    commands.add_parser("templates", help="list the built-in jobs")
    commands.add_parser("settings", help="list what --set can change")
    return parser


# ── commands ─────────────────────────────────────────


def _project_from(args: argparse.Namespace, sources: Sequence[str]) -> Project:
    for path in sources:
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Source file not found: {path}")
    return build_project(
        sources[0], preset_path=args.preset, set_args=args.set, template=args.template,
        more_sources=sources[1:], password=args.password)


def _check(project: Project) -> Tuple[List[Finding], Optional[Any]]:
    """(findings, the prepared source or None). The caller closes the source."""
    try:
        prepared = prepare(project)
    except PasswordNeeded:
        return preflight(project) + [locked_finding()], None
    except ValueError as exc:
        return preflight(project) + [step_finding(exc)], None
    except Exception as exc:
        raise RuntimeError(f"Failed to read source PDF {project.source_pdf_path}: {exc}") from exc
    try:
        return preflight(project, prepared=prepared,
                         inspected=inspect_document(prepared.doc)), prepared
    except BaseException:
        prepared.close()
        raise


def _has_errors(findings: Sequence[Finding]) -> bool:
    return any(f.severity is Severity.ERROR for f in findings)


def _impose_one(project: Project, out_path: str, force: bool) -> Tuple[int, List[Finding]]:
    """(sides written, findings). Zero sides means preflight stopped it."""
    if any(is_same_file(out_path, source) for source in project.source_paths()):
        raise ValueError(f"Output path cannot be identical to source path: {out_path}")
    findings, prepared = _check(project)
    try:
        if _has_errors(findings) and not force:
            return 0, findings
        if prepared is None:
            prepared = prepare(project)  # raises, with the reason
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        return write_atomically(Job(project, prepared), out_path).sheets, findings
    finally:
        if prepared is not None:
            prepared.close()


def run_impose(args: argparse.Namespace) -> int:
    project = _project_from(args, args.src)
    sides, findings = _impose_one(project, args.output, args.force)
    if not sides:
        for finding in findings:
            print(format_finding_human(finding))
        return 2
    print(f"Wrote {sides} sheet(s) to {args.output}")
    return 0


def run_preflight(args: argparse.Namespace) -> int:
    findings, prepared = _check(_project_from(args, args.src))
    if prepared is not None:
        prepared.close()
    if args.json:
        print(json.dumps(
            [{"severity": f.severity.value, "message": f.message, "detail": f.detail}
             for f in findings], indent=2))
    else:
        for finding in findings:
            print(format_finding_human(finding))
    return 2 if _has_errors(findings) else 0


def _batch_inputs(inputs: Sequence[str]) -> List[str]:
    """Every file the inputs name, folders opened one level deep."""
    found = []
    for entry in inputs:
        if os.path.isdir(entry):
            found += [os.path.join(entry, name) for name in sorted(os.listdir(entry), key=str.lower)
                      if is_supported(name) and not name.startswith((".", "~"))]
        elif os.path.isfile(entry):
            found.append(entry)
        else:
            raise FileNotFoundError(f"Not found: {entry}")
    return [p for p in found if os.path.isfile(p)]


def _batch_output(source: str, folder: str, suffix: str) -> str:
    return os.path.join(folder, os.path.splitext(os.path.basename(source))[0] + suffix + ".pdf")


def _is_done(source: str, target: str) -> bool:
    try:
        return os.path.getmtime(target) >= os.path.getmtime(source)
    except OSError:
        return False


def run_batch(args: argparse.Namespace) -> int:
    folder = os.path.abspath(args.output)
    os.makedirs(folder, exist_ok=True)
    if any(is_same_file(entry, folder) for entry in args.inputs) and not args.suffix:
        raise ValueError("With the same folder for input and output, --suffix is needed")

    failed = done = 0
    attempted: Dict[str, tuple] = {}   # source -> its stamp when last tried
    sizes: Dict[str, tuple] = {}       # source -> its stamp at the last look

    def stamp(path: str) -> tuple:
        info = os.stat(path)
        return info.st_mtime_ns, info.st_size

    def outputs_here(path: str) -> bool:
        """Our own results, when reading and writing the same folder."""
        return bool(args.suffix) and is_same_file(os.path.dirname(path) or ".", folder) and (
            os.path.splitext(path)[0].endswith(args.suffix))

    def go(source: str) -> None:
        nonlocal failed, done
        target = _batch_output(source, folder, args.suffix)
        name = os.path.basename(source)
        try:
            project = _project_from(args, [source])
            sides, findings = _impose_one(project, target, args.force)
        except Exception as exc:
            failed += 1
            print(f"FAILED  {name}: {exc}", flush=True)
            return
        if not sides:
            failed += 1
            worst = next(f for f in findings if f.severity is Severity.ERROR)
            print(f"FAILED  {name}: {worst.message}", flush=True)
            return
        done += 1
        warnings = sum(f.severity is Severity.WARNING for f in findings)
        note = f"  ({warnings} warning{'s' if warnings != 1 else ''})" if warnings else ""
        print(f"ok      {name} -> {os.path.basename(target)}, {sides} sheet(s){note}", flush=True)

    if args.watch:
        print(f"Watching {', '.join(args.inputs)}. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            for source in _batch_inputs(args.inputs):
                if outputs_here(source):
                    continue
                try:
                    now = stamp(source)
                except OSError:
                    continue
                if args.watch:
                    # Still being copied in if it changed since the last look.
                    settled = sizes.get(source) == now
                    sizes[source] = now
                    if not settled or attempted.get(source) == now:
                        continue
                if _is_done(source, _batch_output(source, folder, args.suffix)) and not (
                        args.overwrite and source not in attempted):
                    attempted[source] = now
                    continue
                attempted[source] = now
                go(source)
            if not args.watch:
                break
            time.sleep(max(0.1, args.every))
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    print(f"{done} done, {failed} failed.", flush=True)
    return 1 if failed else 0


def run_templates(_args: argparse.Namespace) -> int:
    for template in TEMPLATES:
        print(f"{template.name}\n    {template.note}")
    return 0


def run_settings(_args: argparse.Namespace) -> int:
    for control in all_controls():
        if control.target in ("marks", "preprocessors"):
            continue
        default = control.default
        if isinstance(default, Enum):
            choices = " | ".join(value.name.lower() for value, _ in control.options)
            shown = default.name.lower()
        elif isinstance(default, bool):
            choices, shown = "true | false", str(default).lower()
        elif control.target == "layout.nup":
            choices, shown = "fit | custom | " + " | ".join(
                str(v) for v, _ in control.options if v > 0), str(default)
        elif control.options:
            choices, shown = " | ".join(str(v) for v, _ in control.options), str(default)
        else:
            choices = {float: "a number", int: "a whole number"}.get(type(default), "text")
            shown = f"{default}" if default != "" else "empty"
        print(f"{control.target:28s} {choices}  [{shown}]")
    return 0


_COMMANDS = {
    "impose": run_impose, "batch": run_batch, "preflight": run_preflight,
    "templates": run_templates, "settings": run_settings,
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    for stream in (sys.stdout, sys.stderr):
        # A redirected Windows console is not UTF-8, and one page name with an accent in
        # it must not end a batch halfway.
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass
    try:
        args = _build_parser().parse_args(argv)
        return _COMMANDS[args.subcommand](args)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except Exception as exc:
        if os.environ.get("LAYDOWN_DEBUG") == "1":
            traceback.print_exc()
        else:
            sys.stderr.write(f"error: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
