"""
The language the app speaks.

The code is written in English, and the English text is the key: ``tr("Open files…")``
looks it up in ``laydown/locale/<language>.po`` and falls back to itself. Texts that are
data rather than code (the settings schema, the ready-made jobs) stay plain English where
they are declared and go through ``tr`` where they are shown.

There is no Qt in here, because the engine words its findings through the same functions.
``tools/translations.py`` collects the texts, and ``tests/test_languages.py`` holds every
translation to the original's placeholders.
"""

import gettext
import os
import re
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple


class Language(NamedTuple):
    code: str        # the file name, and what the settings remember
    name: str        # in the language itself, as it is listed
    english: str
    qt: str = ""     # what Qt calls it, where that differs


LANGUAGES: Tuple[Language, ...] = (
    Language("en", "English", "English"),
    Language("ar", "العربية", "Arabic"),
    Language("bg", "Български", "Bulgarian"),
    Language("bn", "বাংলা", "Bengali"),
    Language("bs", "Bosanski", "Bosnian"),
    Language("cs", "Čeština", "Czech"),
    Language("de", "Deutsch", "German"),
    Language("el", "Ελληνικά", "Greek"),
    Language("es", "Español", "Spanish"),
    Language("fr", "Français", "French"),
    Language("hi", "हिन्दी", "Hindi"),
    Language("hr", "Hrvatski", "Croatian"),
    Language("id", "Bahasa Indonesia", "Indonesian"),
    Language("it", "Italiano", "Italian"),
    Language("ja", "日本語", "Japanese"),
    Language("ko", "한국어", "Korean"),
    Language("mk", "Македонски", "Macedonian"),
    Language("pt", "Português", "Portuguese", "pt_BR"),
    Language("ro", "Română", "Romanian"),
    Language("ru", "Русский", "Russian"),
    Language("sk", "Slovenčina", "Slovak"),
    Language("sl", "Slovenščina", "Slovenian"),
    Language("sq", "Shqip", "Albanian"),
    Language("sr", "Српски", "Serbian (Cyrillic)", "sr_Cyrl_RS"),
    Language("sr-Latn", "Srpski", "Serbian (Latin)", "sr_Latn_RS"),
    Language("tr", "Türkçe", "Turkish"),
    Language("ur", "اردو", "Urdu"),
    Language("zh", "简体中文", "Chinese (Simplified)", "zh_CN"),
)

BY_CODE: Dict[str, Language] = {language.code: language for language in LANGUAGES}

RIGHT_TO_LEFT = frozenset({"ar", "ur"})

#: These write 3.5, not 3,5. Their digits are kept Western too: they sit next to file
#: names, page numbers and paper sizes that are.
_DECIMAL_POINT = frozenset({"en", "ar", "bn", "hi", "ja", "ko", "ur", "zh"})

LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locale")

_CONTEXT = "\x04"   # as in gettext: the context, this, the text


class Catalogue(NamedTuple):
    texts: Dict[str, Tuple[str, ...]]
    plural: object                       # n -> which form


class Entry(NamedTuple):
    """One text of a .po file."""
    context: str
    text: str
    plural: str
    forms: Tuple[str, ...]
    notes: Tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return f"{self.context}{_CONTEXT}{self.text}" if self.context else self.text


# ── reading .po files ────────────────────────────────

_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


def _unquote(quoted: str) -> str:
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), quoted[1:-1])


def read_po(path: str) -> List[Entry]:
    """The entries of a .po file. The header is the one whose text is empty."""
    entries: List[Entry] = []
    fields: Dict[str, str] = {}
    notes: List[str] = []
    current = ""

    def finish() -> None:
        if "msgid" in fields:
            forms = [value for name, value in sorted(fields.items())
                     if name.startswith("msgstr")]
            entries.append(Entry(fields.get("msgctxt", ""), fields["msgid"],
                                 fields.get("msgid_plural", ""), tuple(forms), tuple(notes)))
        fields.clear()
        notes.clear()

    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                finish()
            elif line.startswith("#"):
                notes.append(line)
            elif line.startswith('"'):
                fields[current] += _unquote(line)
            else:
                current, _, quoted = line.partition(" ")
                fields[current] = _unquote(quoted.strip())
    finish()
    return entries


def plural_rule(entries: Iterable[Entry]):
    """(how many forms, n -> form) from the header."""
    header = next((e.forms[0] for e in entries if not e.text and e.forms), "")
    found = re.search(r"nplurals\s*=\s*(\d+)\s*;\s*plural\s*=\s*([^;\n]+)", header)
    if not found:
        return 2, lambda n: int(n != 1)
    return int(found.group(1)), gettext.c2py(found.group(2))


def load(code: str) -> Catalogue:
    entries = read_po(os.path.join(LOCALE_DIR, f"{code}.po"))
    _, rule = plural_rule(entries)
    return Catalogue(
        {e.key: e.forms for e in entries if e.text and e.forms and all(e.forms)}, rule)


# ── the language in use ──────────────────────────────

_ENGLISH = Catalogue({}, lambda n: int(n != 1))
_code = "en"
_catalogue = _ENGLISH


def set_language(code: str) -> str:
    """Speak *code* from now on. One that cannot be read is English. Returns what it is."""
    global _code, _catalogue
    _code, _catalogue = "en", _ENGLISH
    if code in BY_CODE and code != "en":
        try:
            _code, _catalogue = code, load(code)
        except (OSError, ValueError, KeyError, IndexError):
            _code, _catalogue = "en", _ENGLISH
    return _code


def language() -> str:
    return _code


def is_right_to_left() -> bool:
    return _code in RIGHT_TO_LEFT


def best_match(tags: Iterable[str]) -> str:
    """The language for a system that asks for *tags*, like ``['de-AT', 'en-GB']``."""
    for tag in tags:
        parts = tag.replace("_", "-").split("-")
        base, rest = parts[0].lower(), {p.lower() for p in parts[1:]}
        if base == "sr":
            # Montenegro writes Latin; so does anyone who says so.
            return "sr-Latn" if rest & {"latn", "me"} else "sr"
        base = {"cnr": "sr-Latn", "sh": "sr-Latn", "in": "id"}.get(base, base)
        if base in BY_CODE:
            return base
    return "en"


# ── texts ────────────────────────────────────────────

def _fill(text: str, original: str, values: dict) -> str:
    if not values:
        return text
    try:
        return text.format(**values)
    except (KeyError, IndexError, ValueError):   # a slip in a translation is no crash
        return original.format(**values)


def tr(text: str, context: str = "", **values) -> str:
    """
    *text* in the language in use, with ``{name}`` filled in from *values*.

    *context* tells apart what English says with one word: "Back" is a button and also
    the other side of the sheet.
    """
    if not text:
        return ""
    forms = _catalogue.texts.get(f"{context}{_CONTEXT}{text}" if context else text)
    return _fill(forms[0] if forms else text, text, values)


def trn(one: str, many: str, n: int, **values) -> str:
    """Like :func:`tr`, for a text that depends on a number. ``{n}`` is that number."""
    values["n"] = number(n)
    original = one if n == 1 else many
    forms = _catalogue.texts.get(one)
    if not forms:
        return original.format(**values)
    return _fill(forms[min(_catalogue.plural(abs(n)), len(forms) - 1)], original, values)


def number(value: float, decimals: int = 0) -> str:
    """A number the way the language writes it: 1,234.5 or 1 234,5."""
    text = f"{value:,.{decimals}f}"
    if _code in _DECIMAL_POINT:
        return text
    return text.translate({ord(","): "\u00a0", ord("."): ","})


def short(value: float) -> str:
    """A measurement without needless zeros: 3, 2.5."""
    text = f"{value:g}"
    return text if _code in _DECIMAL_POINT else text.replace(".", ",")


def series(items: Iterable[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    items = [str(item) for item in items]
    if len(items) < 2:
        return "".join(items)
    return tr("{first} and {last}", first=tr(", ", "list").join(items[:-1]), last=items[-1])


def uses_decimal_point(code: Optional[str] = None) -> bool:
    return (code or _code) in _DECIMAL_POINT
