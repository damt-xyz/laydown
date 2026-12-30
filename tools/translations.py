"""
The texts of the app and their translations.

    python tools/translations.py update     collect every text; add new ones to each .po file
    python tools/translations.py check      list what is missing or broken
    python tools/translations.py todo de    the untranslated texts of a language, as JSON
    python tools/translations.py fill de answers.json    put translations in, if they are sound

Texts in the code are found by reading it: every ``tr("…")`` and ``trn("…", "…")``. Texts
that are data (settings, marks, steps, ready-made jobs, the tour) are collected from where
they are declared, so nobody has to remember to mark them.
"""

import ast
import json
import os
import re
import string
import sys
from typing import Dict, List, NamedTuple, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from laydown.i18n import BY_CODE, LANGUAGES, LOCALE_DIR, plural_rule, read_po  # noqa: E402

PLURALS = {
    **dict.fromkeys(("id", "ja", "ko", "zh"), "nplurals=1; plural=0;"),
    **dict.fromkeys(("bg", "bn", "de", "el", "es", "hi", "it", "nl", "sq", "tr", "ur"),
                    "nplurals=2; plural=n != 1;"),
    **dict.fromkeys(("fr", "pt"), "nplurals=2; plural=n > 1;"),
    "mk": "nplurals=2; plural=(n%10==1 && n%100!=11) ? 0 : 1;",
    **dict.fromkeys(("ru", "uk", "sr", "hr"),
                    "nplurals=3; plural=(n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && "
                    "(n%100<12 || n%100>14) ? 1 : 2);"),
    **dict.fromkeys(("cs", "sk"), "nplurals=3; plural=(n==1) ? 0 : (n>=2 && n<=4) ? 1 : 2;"),
    "pl": "nplurals=3; plural=(n==1 ? 0 : n%10>=2 && n%10<=4 && (n%100<12 || n%100>14) ? 1 : 2);",
    "ro": "nplurals=3; plural=(n==1 ? 0 : (n==0 || (n%100>0 && n%100<20)) ? 1 : 2);",
    "sl": "nplurals=4; plural=(n%100==1 ? 0 : n%100==2 ? 1 : n%100==3 || n%100==4 ? 2 : 3);",
    "ar": "nplurals=6; plural=(n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : n%100>=3 && n%100<=10 ? 3 : "
          "n%100>=11 ? 4 : 5);",
}


class Text(NamedTuple):
    context: str
    text: str
    plural: str = ""


# ── collecting ───────────────────────────────────────

def _from_code() -> Dict[Text, List[str]]:
    found: Dict[Text, List[str]] = {}
    for folder, _, names in sorted(os.walk(os.path.join(ROOT, "laydown"))):
        for name in sorted(names):
            if not name.endswith(".py") or name == "i18n.py":
                continue
            path = os.path.join(folder, name)
            where = os.path.relpath(path, ROOT).replace(os.sep, "/")
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id in ("tr", "trn", "_said")):
                    continue
                if not node.args or not isinstance(node.args[0], ast.Constant):
                    continue               # a variable: declared as data, see below
                words = [a.value for a in node.args
                         if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if node.func.id == "trn":
                    key = Text("", words[0], words[1])
                else:
                    key = Text(words[1] if len(words) > 1 else "", words[0])
                found.setdefault(key, []).append(f"{where}:{node.lineno}")
    for text in ("{first} and {last}",):
        found[Text("", text)] = ["laydown/i18n.py"]
    found[Text("list", ", ")] = ["laydown/i18n.py"]
    return found


def _from_data() -> Dict[Text, List[str]]:
    from laydown.engine.data_model import SHEET_PRESETS_MM
    from laydown.ui import schema, tour
    from laydown.ui.language import QT_TEXTS
    from laydown.ui.templates import TEMPLATES

    found: Dict[Text, List[str]] = {}

    def add(text: str, where: str, context: str = "") -> None:
        # Paper sizes, numbers and angles are the same everywhere.
        if text and text not in SHEET_PRESETS_MM and re.search(r"[A-Za-z]{2}", text):
            found.setdefault(Text(context, text), []).append(where)

    def add_control(control, where: str) -> None:
        add(control.label, f"{where}: the name of a setting")
        add(control.description, f"{where}, {control.label or 'the choice'}: explanation")
        add(control.placeholder, f"{where}, {control.label}: grey hint in the empty field")
        for _, option in control.options:
            add(str(option), f"{where}, {control.label or 'the choice'}: one of the choices")

    for tab in schema.SCHEMA:
        add(tab.name, "a tab of the settings (very short)")
        for section in tab.sections:
            where = f"{tab.name} > {section.title}"
            add(section.title, f"{tab.name}: a heading")
            for control in section.controls:
                add_control(control, where)
    for kind, controls in schema.MARK_CONTROLS.items():
        add(kind.value, "a kind of printer's mark")
        add(schema.MARK_NOTES[kind], f"what the mark '{kind.value}' is for")
        for control in controls:
            add_control(control, f"mark '{kind.value}'")
    for kind, controls in schema.STEP_CONTROLS.items():
        add(schema.STEP_NAMES[kind], "a change made to the pages before they are laid out")
        add(schema.STEP_NOTES[kind], f"what '{schema.STEP_NAMES[kind]}' does")
        for control in controls:
            add_control(control, f"page step '{schema.STEP_NAMES[kind]}'")
    for template in TEMPLATES:
        add(template.name, "a ready-made job in the Presets menu")
        add(template.note, f"explains the ready-made job '{template.name}'")
    for name in tour.CHAPTERS:
        add(name, "a part of the tour")
    for step in tour.STEPS:
        add(step.title, "tour: heading of a step")
        add(step.text, f"tour, '{step.title}'")
        add(step.task, f"tour, '{step.title}': what to do now")
        add(step.result, f"tour, '{step.title}': shown once it is done")
    for text in QT_TEXTS:
        add(text, "a button or the menu of a text field")
    for side in ("Front", "Back"):
        add(side, "which side of a printed sheet", "side of the sheet")
    return found


def collect() -> Dict[Text, List[str]]:
    texts = _from_code()
    for key, where in _from_data().items():
        texts.setdefault(key, []).extend(w for w in where if w not in texts.get(key, ()))
    return dict(sorted(texts.items(), key=lambda item: (item[0].text.lower(), item[0].context)))


# ── writing ──────────────────────────────────────────

def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def _block(key: Text, forms: Tuple[str, ...], notes: List[str]) -> str:
    lines = [f"#. {note}" if ".py" not in note else f"#: {note.rsplit(':', 1)[0]}"
             for note in notes]
    lines = list(dict.fromkeys(lines))[:4]
    if key.context:
        lines.append(f"msgctxt {_quote(key.context)}")
    lines.append(f"msgid {_quote(key.text)}")
    if key.plural:
        lines.append(f"msgid_plural {_quote(key.plural)}")
        lines += [f"msgstr[{i}] {_quote(form)}" for i, form in enumerate(forms)]
    else:
        lines.append(f"msgstr {_quote(forms[0])}")
    return "\n".join(lines) + "\n"


def _path(code: str) -> str:
    return os.path.join(LOCALE_DIR, f"{code}.po" if code else "laydown.pot")


def write(code: str, texts: Dict[Text, List[str]], known: Dict[Text, Tuple[str, ...]]) -> int:
    rule = PLURALS.get(code, "nplurals=2; plural=n != 1;")
    count = int(re.search(r"nplurals=(\d+)", rule).group(1))
    language = BY_CODE[code].english if code else "every language: the texts to translate"
    head = (f"# Laydown, {language}\n# Copyright 2026 damt.xyz and contributors. "
            f"AGPL-3.0-only.\n"
            'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
            f'"Language: {code}\\n"\n"Plural-Forms: {rule}\\n"\n')
    blocks, missing = [], 0
    for key, where in texts.items():
        forms = known.get(key) or ("",) * (count if key.plural else 1)
        missing += not all(forms)
        blocks.append(_block(key, forms, where))
    os.makedirs(LOCALE_DIR, exist_ok=True)
    with open(_path(code), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(head + "\n" + "\n".join(blocks))
    return missing


def known(code: str) -> Dict[Text, Tuple[str, ...]]:
    if not os.path.exists(_path(code)):
        return {}
    return {Text(e.context, e.text, e.plural): e.forms for e in read_po(_path(code)) if e.text}


# ── checking ─────────────────────────────────────────

def _placeholders(text: str) -> set:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def problems(code: str, key: Text, forms: Tuple[str, ...], count: int) -> List[str]:
    """What is wrong with a translation. An empty list is a sound one."""
    wrong = []
    if len(forms) != (count if key.plural else 1):
        return [f"{len(forms)} forms instead of {count if key.plural else 1}"]
    for index, form in enumerate(forms):
        if not form.strip() and key.text.strip():
            return ["not translated"]
        try:
            has = _placeholders(form)
        except ValueError as exc:
            wrong.append(f"broken placeholder: {exc}")
            continue
        wants = _placeholders(key.plural or key.text)
        # "one page" needs no number, where a form means exactly one or two.
        spare = {"n"} if key.plural and index < count - 1 else set()
        if has - wants or wants - has - spare:
            wrong.append(f"placeholders {sorted(has)} instead of {sorted(wants)}")
        if ("&" in key.text.replace("&&", "")) and re.search(r"&\w", key.text) \
                and "&" not in form:
            wrong.append("the & for the keyboard is missing")
        if key.text.endswith("…") != form.rstrip().endswith(("…", "...", "⋯")):
            wrong.append("the … at the end")
        if "\n" in form and "\n" not in key.text:
            wrong.append("a line break")
        if re.search(r"<\w", form) and "<" not in key.text:
            wrong.append("a tag")
    return wrong


def check(code: str) -> List[str]:
    entries = read_po(_path(code))
    count, _ = plural_rule(entries)
    texts, have = collect(), known(code)
    report = [f"no entry for: {key.text!r}" for key in texts if key not in have]
    report += [f"no longer used: {key.text!r}" for key in have if key not in texts]
    for key in texts:
        if key in have:
            report += [f"{key.text[:60]!r}: {p}" for p in problems(code, key, have[key], count)]
    return report


# ── the commands ─────────────────────────────────────

def _codes(given: List[str]) -> List[str]:
    return given or [entry.code for entry in LANGUAGES if entry.code != "en"]


def main(argv: List[str]) -> int:
    command, *rest = argv or ["check"]
    if command == "update":
        texts = collect()
        write("", texts, {})
        for code in _codes(rest):
            missing = write(code, texts, known(code))
            print(f"{code:8} {len(texts) - missing} of {len(texts)}")
        return 0
    if command == "todo":
        texts, have = collect(), known(rest[0])
        count = int(re.search(r"nplurals=(\d+)", PLURALS[rest[0]]).group(1))
        todo = [dict(id=i, text=key.text, **({"plural": key.plural} if key.plural else {}),
                     **({"context": key.context} if key.context else {}), where=where[-1])
                for i, (key, where) in enumerate(texts.items())
                if problems(rest[0], key, have.get(key, ("",)), count)]
        print(json.dumps(todo, ensure_ascii=False, indent=0))
        return 0
    if command == "fill":
        code, path = rest
        texts, have = collect(), known(code)
        keys = list(texts)
        count = int(re.search(r"nplurals=(\d+)", PLURALS[code]).group(1))
        with open(path, encoding="utf-8") as handle:
            answers = json.load(handle)
        refused = 0
        for number, answer in answers.items():
            key = keys[int(number)]
            forms = tuple(answer) if isinstance(answer, list) else (answer,)
            wrong = problems(code, key, forms, count)
            if wrong:
                refused += 1
                print(f"{code} {number} {key.text[:50]!r}: {'; '.join(wrong)}")
            else:
                have[key] = forms
        missing = write(code, texts, have)
        print(f"{code}: {len(answers) - refused} taken, {refused} refused, {missing} missing")
        return 0
    bad = 0
    for code in _codes(rest):
        report = check(code)
        bad += len(report)
        print(f"{code:8} {'ok' if not report else len(report)}")
        for line in report[:8]:
            print("   ", line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
