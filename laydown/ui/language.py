"""
The window's side of the language: which one to start in, the direction it reads, the
fonts it needs, and the few texts Qt brings along itself.
"""

from typing import List, Tuple

from PyQt6.QtCore import QLocale, Qt, QTranslator
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

from laydown import i18n
from laydown.i18n import BY_CODE, tr
from laydown.ui import theme as t
from laydown.ui.settings import app_settings

KEY = "language"

#: Buttons and field menus that Qt draws and words. Its own translations cover half of our
#: languages, so these go through the same files as everything else.
QT_TEXTS: Tuple[str, ...] = (
    "OK", "Cancel", "Close", "&Yes", "&No", "&Undo", "&Redo", "Cu&t", "&Copy", "&Paste",
    "Delete", "Select All", "Copy &Link Location", "&Step up", "Step &down",
)

#: Named, so that Windows does not search every installed font for the letters: that takes
#: seconds on a PC with thousands of them. Windows, then macOS, then the usual Linux font.
_FONTS = {
    "ja": ("Yu Gothic UI", "Hiragino Sans", "Noto Sans CJK JP"),
    "zh": ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC"),
    "ko": ("Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans CJK KR"),
    "hi": ("Nirmala UI", "Kohinoor Devanagari", "Noto Sans Devanagari"),
    "bn": ("Nirmala UI", "Kohinoor Bangla", "Noto Sans Bengali"),
}


def families(code: str = "") -> List[str]:
    return [t.FONT_FAMILY, *_FONTS.get(code or i18n.language(), ())]


class _QtTexts(QTranslator):
    """Answers Qt's own questions from our catalogue."""

    def isEmpty(self) -> bool:
        return False

    def translate(self, _context, source, _disambiguation=None, _n=-1):
        return tr(source) if source in QT_TEXTS else None


def system_language() -> str:
    return i18n.best_match(QLocale.system().uiLanguages())


def chosen_language() -> str:
    """What the settings say, or an empty text for "the same as the system"."""
    code = str(app_settings().value(KEY, "") or "")
    return code if code in BY_CODE else ""


def use_language(app: QApplication, code: str = "") -> str:
    """Put the whole application into *code*, or into the language that is due."""
    code = i18n.set_language(code or chosen_language() or system_language())
    language = BY_CODE[code]
    # Numbers: the fields use Qt's locale, so 2,5 can be typed where people write it so.
    locale = QLocale("en" if i18n.uses_decimal_point(code) else language.qt or code)
    locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
    QLocale.setDefault(locale)
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.is_right_to_left()
                           else Qt.LayoutDirection.LeftToRight)
    font = QFont()
    font.setFamilies(families(code))
    font.setPointSize(9)
    app.setFont(font)
    if not getattr(app, "_laydown_qt_texts", None):
        app._laydown_qt_texts = _QtTexts(app)
        app.installTranslator(app._laydown_qt_texts)
    if getattr(app, "_laydown_dressed", False):
        app.setStyleSheet(t.stylesheet())
    return code
