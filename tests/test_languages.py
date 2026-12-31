"""
The translations: complete, with every placeholder, and only claimed where they exist.
"""

import os
import pathlib
import re
import sys

import pytest

from laydown import i18n
from laydown.i18n import BY_CODE, LANGUAGES, best_match, number, series, set_language, tr, trn

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import translations  # noqa: E402

CODES = [entry.code for entry in LANGUAGES if entry.code != "en"]


@pytest.fixture(autouse=True)
def back_to_english():
    yield
    set_language("en")


@pytest.mark.parametrize("code", CODES)
class TestEveryLanguage:
    def test_it_is_complete_and_sound(self, code):
        assert translations.check(code) == []

    def test_numbers_find_their_form(self, code):
        set_language(code)
        for n in (0, 1, 2, 3, 5, 11, 21, 22, 100, 101, 102, 1234):
            text = trn("{n} sheet", "{n} sheets", n)
            assert text and "{" not in text and text not in ("{n} sheet", "{n} sheets")
            if n > 4:
                assert number(n) in text


class TestLooking:
    def test_english_needs_no_file(self):
        assert set_language("en") == "en"
        assert tr("Files") == "Files"
        assert trn("{n} sheet", "{n} sheets", 1) == "1 sheet"
        assert trn("{n} sheet", "{n} sheets", 1200) == "1,200 sheets"

    def test_an_unknown_language_is_english(self):
        assert set_language("tlh") == "en"

    def test_one_word_two_meanings(self):
        set_language("de")
        assert tr("Back") != tr("Back", "side of the sheet")

    def test_a_slip_in_a_translation_is_no_crash(self, monkeypatch):
        broken = i18n.Catalogue({"Remove {name}": ("Weg mit {nmae}",)}, lambda n: 0)
        monkeypatch.setattr(i18n, "_catalogue", broken)
        assert tr("Remove {name}", name="a.pdf") == "Remove a.pdf"

    def test_numbers_the_way_they_are_written(self):
        assert number(1234.5, 1) == "1,234.5"
        set_language("cs")
        assert number(1234.5, 1) == "1\u00a0234,5"

    def test_lists(self):
        assert series(["1"]) == "1" and series([1, 4, 9]) == "1, 4 and 9"


@pytest.mark.parametrize("asked,got", [
    (["cs-CZ"], "cs"), (["de-AT", "en-GB"], "de"), (["pt-PT"], "pt"), (["zh-Hans-CN"], "zh"),
    (["sr-Latn-RS"], "sr"), (["sr-Cyrl-RS"], "sr"), (["cnr-ME"], "sr"), (["bs-Latn-BA"], "hr"),
    (["fi-FI", "sk-SK"], "sk"), (["fi-FI"], "en"), ([], "en"), (["mk_MK"], "mk")])
def test_the_system_language_is_understood(asked, got):
    assert best_match(asked) == got


def test_the_store_package_claims_what_there_is():
    manifest = (ROOT / "AppxManifest.xml").read_text(encoding="utf-8")
    tags = re.findall(r'<Resource Language="([^"]+)"', manifest)
    assert tags[0] == "en-us", "the first one is the default"
    assert sorted(best_match([tag]) for tag in tags) == sorted(BY_CODE)


def test_the_files_are_packaged():
    assert 'laydown/locale/*.po' in (ROOT / "Laydown.spec").read_text(encoding="utf-8")
    assert os.path.isdir(i18n.LOCALE_DIR)


def test_the_list_of_languages_loads_no_fonts_until_it_is_opened(qapp_):
    # 28 names in their own scripts: measuring them pulls 400 MB of fonts into memory.
    from PyQt6.QtCore import Qt
    from laydown.ui.tour import LanguageBox
    box = LanguageBox()
    assert box.count() == len(LANGUAGES) and box.currentData() == "en"
    fonts = [box.itemData(i, Qt.ItemDataRole.FontRole) for i in range(box.count())]
    assert fonts == [None] * len(LANGUAGES)
    box.showPopup()
    assert box.itemData(box.findData("zh"), Qt.ItemDataRole.FontRole) is not None
    box.hidePopup()
