"""
Every language in the real window: what is cut off, and pictures to look at.

    python tools/look_at_languages.py [folder for the pictures] [language ...]

Measured with the fonts Windows really uses for each script, so the answer is only right
there. The window is not shown.
"""

import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _prepare() -> None:
    os.environ["LAYDOWN_SETTINGS_FILE"] = os.path.join(
        tempfile.mkdtemp(prefix="laydown-look-"), "settings.ini")


def unseen(widget):
    """Drawn by Windows with its own fonts, but never put on the screen."""
    from PyQt6.QtCore import Qt
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    return widget


def cut_off(root) -> list:
    """Texts that need more room than they have."""
    from PyQt6.QtWidgets import (
        QAbstractButton, QComboBox, QLabel, QPushButton, QScrollArea, QToolButton,
    )
    from laydown.ui.components import Elided, Segmented

    found = []

    def report(widget, text, needs, has) -> None:
        found.append(f"{type(widget).__name__} {text!r}: needs {needs}, has {has}")

    for area in root.findChildren(QScrollArea):
        if area.isVisibleTo(root) and area.widget() is not None:
            needs, has = area.widget().minimumSizeHint().width(), area.viewport().width()
            if needs > has:
                found.append(f"the column is {needs} wide and has {has}")

    for widget in root.findChildren((QLabel, QAbstractButton, QComboBox)):
        if not widget.isVisibleTo(root) or isinstance(widget, Elided) or not widget.width():
            continue
        metrics = widget.fontMetrics()
        if isinstance(widget, QComboBox):
            text, room = widget.currentText(), widget.width() - 40
        elif isinstance(widget, QLabel):
            text, room = widget.text(), widget.contentsRect().width() + 1
            if widget.wordWrap():
                needs = widget.heightForWidth(widget.width())
                if text and needs > widget.height() + 2:
                    report(widget, text, f"{needs} high", widget.height())
                longest = max((metrics.horizontalAdvance(w) for w in text.split()), default=0)
                # Chinese and Japanese have no spaces and may break anywhere.
                if longest > room and "<" not in text and not re.search("[\u3040-\u9fff]", text):
                    report(widget, text, longest, room)
                continue
        else:
            text = widget.text().replace("&&", "\0").replace("&", "").replace("\0", "&")
            icon = widget.iconSize().width() if not widget.icon().isNull() else 0
            beside = isinstance(widget, QPushButton) or (
                isinstance(widget, QToolButton)
                and widget.toolButtonStyle().name == "ToolButtonTextBesideIcon")
            inside = isinstance(widget.parent(), Segmented)
            room = widget.width() - (icon + 4 if beside else 0) - (4 if inside else 8)
        needs = metrics.horizontalAdvance(text)
        if text and "<" not in text and needs > room:
            report(widget, text, needs, room)
    return found


def main(argv) -> int:
    _prepare()
    from PyQt6.QtWidgets import QApplication

    from laydown.__main__ import _take_down
    from laydown.engine.data_model import BookletMode, LayoutType, MarkType, PreprocessorType
    from laydown.i18n import LANGUAGES
    from laydown.ui import shop
    from laydown.ui.language import use_language
    from laydown.ui.main_window import MainWindow
    from laydown.ui.tour import STEPS
    from laydown.ui.unlimited import UnlimitedDialog

    pictures = argv[0] if argv else ""
    codes = argv[1:] or [entry.code for entry in LANGUAGES]
    os.environ["LAYDOWN_SHOP"] = "pretend"
    app = QApplication([])

    def settle(seconds: float = 0.15) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.002)

    bad = 0
    for code in codes:
        if use_language(app, code) != code:
            raise SystemExit(f"there is no translation for {code}")
        window = unseen(MainWindow())
        window._settings.setValue("language", code)
        window.resize(1280, 860)
        window.show()
        found = []

        def look(what: str, widget=window) -> None:
            settle()
            for _ in range(3):             # a text changed at the last moment is laid out next
                app.processEvents()
            found.extend(f"{what}: {line}" for line in cut_off(widget))
            if pictures:
                widget.grab().save(os.path.join(pictures, f"{code}-{what}.png"))

        look("start")
        window.open_sample()
        limit = time.monotonic() + 20
        while not window._canvas._pictures and time.monotonic() < limit:
            settle(0.05)
        store = window._store
        look("booklet")
        store.set("layout.booklet_mode", BookletMode.PERFECT_BOUND)
        store.set("layout.creep_enabled", True)
        look("book")
        store.set("layout.layout_type", LayoutType.STEP_REPEAT)
        store.set("layout.double_sided", True)
        look("repeat")
        window._tab_buttons[0].click()
        for kind in PreprocessorType:
            if kind in window._collections["preprocessors"].offered():
                window._collections["preprocessors"].add(kind)
                look("steps")
        window._tab_buttons[2].click()
        look("sheet")
        window._tab_buttons[3].click()
        for kind in MarkType:
            window._collections["marks"].add(kind)
            look("marks")
        window.start_tour(True)
        look("welcome")
        window._tour.begin()
        for index, step in enumerate(STEPS):
            window._tour.go(index)
            settle(0.35)
            window._tour._place()
            look(f"tour{index:02}")
            window._tour.card.set_done(step, True)
            look(f"tour{index:02}done")
        window._tour.go(len(STEPS))
        look("goodbye")
        window._tour.end(True)
        dialog = unseen(UnlimitedDialog(window._limit, window, used_up=True))
        dialog.show()
        settle(0.5)
        look("prices", dialog)
        dialog.close()
        _take_down(window)
        found = sorted(set(found))
        bad += len(found)
        print(f"{code:8} {len(found) or 'ok'}", flush=True)
        for line in found:
            print("    ", line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
