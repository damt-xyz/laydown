"""
The tour: Laydown explained inside Laydown.

It opens the sample and walks through the four tabs. Each step lights up one real control,
says in a sentence what it is for and asks to use it; the preview shows what that did, and
the step says what to look at. Everything outside the light is covered, so a stray click
cannot lead away from it. "Show me" does the step for those who would rather watch.

Whatever was open before comes back afterwards.
"""

from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import (
    QEasingCurve, QEvent, QPoint, QRect, QRectF, Qt, QTimer, QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRegion
from PyQt6.QtWidgets import (
    QAbstractButton, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from laydown.engine.data_model import LayoutType, MarkType, NUP_AS_MANY_AS_FIT
from laydown.i18n import LANGUAGES, language, tr
from laydown.ui import theme as t
from laydown.ui.components import fit_height, icon_button
from laydown.ui.hero import Hero, wants_motion
from laydown.ui.icons import lucide
from laydown.ui.language import families

CHAPTERS = ("Source", "Layout", "Sheet", "Marks", "Finish")

_CARD_W = t.PANEL_W - 2 * t.SPACE_4
_PAD = 6                    # between a control and the edge of the light around it
_DIM = QColor(6, 6, 8, 178)


@dataclass(frozen=True)
class Step:
    """
    One stop. Everything that depends on the window is a function of it, so the steps can
    be read as a list and tested without anybody clicking.
    """
    chapter: int
    title: str
    text: str
    target: Callable                              # window -> the widget, or a rectangle in it
    task: str = ""                                # what to do; without one there is only "Next"
    result: str = ""                              # what just happened, once it is done
    done: Optional[Callable] = None               # window, what `begin` returned -> bool
    show: Optional[Callable] = None               # window: do it for them
    begin: Optional[Callable] = None              # window: set the scene
    look: Optional[Callable] = None               # canvas -> False if it is not ready yet


# ── finding things in the window ─────────────────────

def _field(target: str):
    """The control for a setting, with its label."""
    def find(window):
        for tab in window._tabs:
            for section in tab.sections:
                for control, row in section._rows:
                    if control.target == target:
                        return row
        raise KeyError(target)
    return find


def _menu(name: str):
    def find(window) -> Optional[QRect]:
        bar = window.menuBar()
        if bar.isNativeMenuBar():
            return None
        box = bar.actionGeometry(getattr(window, name).menuAction())
        return QRect(bar.mapTo(window, box.topLeft()), box.size())
    return find


def _set(**values):
    """Settings as keyword arguments: layout__nup=2 is layout.nup."""
    def apply(window) -> None:
        for name, value in values.items():
            window._store.set(name.replace("__", "."), value)
    return apply


def _is(target: str, value):
    return lambda window, _start: window._store.get(target) == value


def _add_crop_marks(window) -> None:
    editor = window._collections["marks"]
    if not any(m.mark_type is MarkType.CROP_MARKS for m in editor.items()):
        editor.add(MarkType.CROP_MARKS)


def _has_crop_marks(window, _start) -> bool:
    return any(m.mark_type is MarkType.CROP_MARKS and m.enabled
               for m in window._store.get("marks") or [])


STEPS: Tuple[Step, ...] = (
    Step(
        0, "Your files",
        "Open a PDF or pictures here, or drop them on the window. This sample has 8 pages. "
        "If you add more files, their pages follow in order.",
        lambda w: w._files_panel,
        begin=_set(layout__layout_type=LayoutType.NUP, layout__nup=2, source__bleed_mm=0.0)),
    Step(
        0, "Bleed",
        "Bleed is colour that runs past the edge of the page. If a cut is a little off, there "
        "is still colour and no white line.",
        _field("source.bleed_mm"),
        task="Set Bleed to 3 mm.",
        result="Look at the pink line in the preview: that is the cut. The colour now runs "
               "3 mm past it. The pink line is not printed.",
        begin=_set(source__bleed_mm=0.0),
        done=lambda w, _: (w._store.get("source.bleed_mm") or 0) >= 2.5,
        show=_set(source__bleed_mm=3.0),
        look=lambda canvas: canvas.look_at_corner(0.16)),
    Step(
        0, "Page steps",
        "These change the pages before they go on the sheet: turn them, split spreads, repeat "
        "them, add blank pages or change the order. You don't need them for most jobs.",
        lambda w: w._collections["preprocessors"]),
    Step(
        1, "Make a booklet",
        "This is the most important choice: how the pages go on the sheet. Right now they are "
        "in reading order, two on each sheet.",
        _field("layout.layout_type"),
        task="Click Booklet.",
        result="Now page 8 is next to page 1. That is right: print the sheets, fold them in "
               "the middle, and all pages are in order. Look how the halves of the sun meet.",
        begin=_set(layout__layout_type=LayoutType.NUP, layout__nup=2),
        done=_is("layout.layout_type", LayoutType.BOOKLET),
        show=_set(layout__layout_type=LayoutType.BOOKLET)),
    Step(
        1, "Cards and labels",
        "Step & Repeat fills the whole sheet with copies of one page. Use it for business "
        "cards, postcards and labels.",
        _field("layout.layout_type"),
        task="Click Step & Repeat.",
        result="Every sheet now carries one page, many times.",
        done=_is("layout.layout_type", LayoutType.STEP_REPEAT),
        show=_set(layout__layout_type=LayoutType.STEP_REPEAT)),
    Step(
        1, "How many on one sheet",
        "Choose a number, or let Laydown work out how many pages have room on the paper.",
        _field("layout.nup"),
        task="Choose As many as fit.",
        result="The pages are packed close together. At the bottom you can see how much of "
               "the paper is used.",
        begin=lambda w: (_set(layout__layout_type=LayoutType.STEP_REPEAT)(w),
                         w._store.get("layout.nup") == NUP_AS_MANY_AS_FIT
                         and _set(layout__nup=2)(w)),
        done=_is("layout.nup", NUP_AS_MANY_AS_FIT),
        show=_set(layout__nup=NUP_AS_MANY_AS_FIT)),
    Step(
        2, "The paper",
        "Choose the paper you print on. The preview always shows it in the right proportions.",
        _field("sheet.preset"),
        task="Choose SRA3.",
        result="Print shops often use SRA3. It is a little larger than A3, so there is room "
               "around the pages for cutting.",
        begin=_set(layout__layout_type=LayoutType.BOOKLET, sheet__preset="A3"),
        done=_is("sheet.preset", "SRA3"),
        show=_set(sheet__preset="SRA3")),
    Step(
        3, "Lines for cutting",
        "Marks are printed around the pages. They show where to cut and where to fold.",
        lambda w: w._collections["marks"].add_button,
        task="Click Add a mark and choose Crop Marks.",
        result="The small lines at the corners show where to cut. They are outside the page, "
               "so they are gone after cutting.",
        begin=lambda w: _set(marks=[])(w),
        done=_has_crop_marks,
        show=_add_crop_marks,
        look=lambda canvas: canvas.look_at_corner(0.16)),
    Step(
        4, "Look closer",
        "The preview is exactly what gets printed. Hold Ctrl and turn the mouse wheel to zoom, "
        "and drag to move around.",
        lambda w: w._canvas,
        task="Double-click a page.",
        result="Double-click again to see the whole sheet.",
        begin=lambda w: w._canvas.get_zoom_percent(),
        done=lambda w, start: abs(w._canvas.get_zoom_percent() - start) > 8,
        show=lambda w: w._canvas.look_at(1, 0.3, 0.45, 0.5)),
    Step(
        4, "Ready-made jobs",
        "Booklets, cards, labels, tickets and handouts are already set up in this menu. You "
        "can save your own settings here too.",
        _menu("_presets_menu"),
        task="Open Presets and choose a job.",
        result="All settings changed at once. Ctrl+Z brings the previous ones back.",
        begin=lambda w: w._store.values(),
        done=lambda w, start: w._store.values() != start,
        show=lambda w: w._presets_menu.actions()[0].trigger()),
    Step(
        4, "Make the PDF",
        "This button writes a new PDF for the printer. Your own file is not changed. The button "
        "next to it prints right away. If something will go wrong in print, a line above the "
        "preview tells you first.",
        lambda w: w._generate),
)


# ── the card ─────────────────────────────────────────

class _Chapters(QWidget):
    """Five short bars: which part of the tour this is. Click one to go there."""

    chosen = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(t.SPACE_1)
        self.bars: List[QPushButton] = []
        for index, name in enumerate(CHAPTERS):
            bar = QPushButton()
            bar.setAccessibleName(tr(name))
            bar.setToolTip(tr(name))
            bar.setCursor(Qt.CursorShape.PointingHandCursor)
            bar.setFixedHeight(14)
            bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            bar.clicked.connect(lambda _=False, i=index: self.chosen.emit(i))
            self.bars.append(bar)
            row.addWidget(bar, 1)

    def set_current(self, chapter: int) -> None:
        for index, bar in enumerate(self.bars):
            colour = t.ACCENT if index <= chapter else t.BORDER
            bar.setStyleSheet(
                f"QPushButton {{ border: 5px solid transparent; border-left-width: 0;"
                f" border-right-width: 0; background: {colour}; background-clip: padding;"
                f" padding: 0; min-height: 4px; max-height: 4px; border-radius: 0; }}"
                f"QPushButton:hover, QPushButton[keyboardFocus=\"true\"]"
                f" {{ background: {t.FG_MUTED}; background-clip: padding; }}")


class TourCard(QFrame):
    back = pyqtSignal()
    forward = pyqtSignal()
    leave = pyqtSignal()
    chapter = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tourcard")
        self.setFixedWidth(_CARD_W)
        self.setStyleSheet(
            f"#tourcard {{ background: {t.RAISED}; border: 1px solid {t.BORDER};"
            f" border-radius: {t.RADIUS_LG}px; }}")
        column = QVBoxLayout(self)
        column.setContentsMargins(t.SPACE_5, t.SPACE_3, t.SPACE_5, t.SPACE_5)
        column.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(t.SPACE_4)
        self.chapters = _Chapters()
        self.chapters.chosen.connect(self.chapter)
        top.addWidget(self.chapters, 1)
        self.close_button = icon_button("close", tr("End the tour"))
        self.close_button.clicked.connect(self.leave)
        top.addWidget(self.close_button)
        column.addLayout(top)
        column.addSpacing(t.SPACE_2)

        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"font-size: {t.TEXT_LG}px; font-weight: 600;")
        column.addWidget(self.title)
        column.addSpacing(t.SPACE_2)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(self.text)

        self.task_box = QFrame()
        self.task_box.setObjectName("task")
        task = QHBoxLayout(self.task_box)
        task.setContentsMargins(t.SPACE_4, t.SPACE_3, t.SPACE_4, t.SPACE_3)
        task.setSpacing(t.SPACE_3)
        self.tick = QLabel()
        self.tick.setFixedSize(18, 18)
        task.addWidget(self.tick, 0, Qt.AlignmentFlag.AlignTop)
        self.task = QLabel()
        self.task.setWordWrap(True)
        task.addWidget(self.task, 1)
        self._task_gap = QWidget()
        self._task_gap.setFixedHeight(t.SPACE_4)
        column.addWidget(self._task_gap)
        column.addWidget(self.task_box)
        column.addSpacing(t.SPACE_5)

        buttons = QHBoxLayout()
        buttons.setSpacing(t.SPACE_3)
        self.back_button = QPushButton(tr("Back"))
        self.back_button.clicked.connect(self.back)
        self.skip_button = QPushButton(tr("Skip"))
        self.next_button = QPushButton()
        self.next_button.setProperty("accent", True)
        self.next_button.clicked.connect(self.forward)
        for button in (self.back_button, self.skip_button, self.next_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(32)
        buttons.addWidget(self.back_button)
        buttons.addStretch(1)
        buttons.addWidget(self.skip_button)
        buttons.addWidget(self.next_button)
        column.addLayout(buttons)

    def show_step(self, step: Step, first: bool, last: bool) -> None:
        self.chapters.set_current(step.chapter)
        self.title.setText(tr(step.title))
        self.text.setText(tr(step.text))
        self.back_button.setVisible(not first)
        self.set_done(step, step.done is None, last)

    def set_done(self, step: Step, done: bool, last: bool = False) -> None:
        has_task = bool(step.task)
        for widget in (self.task_box, self._task_gap):
            widget.setVisible(has_task)
        self.skip_button.setVisible(has_task and not done)
        self.next_button.setText(
            tr("Finish") if last else tr("Next") if done or not has_task else tr("Show me"))
        if has_task:
            colour = t.ACCENT if done else t.FG_FAINT
            self.tick.setPixmap(
                lucide("check" if done else "circle", 18, colour).pixmap(18, 18))
            self.task.setText(tr(step.result) if done and step.result else tr(step.task))
            self.task.setStyleSheet(
                f"font-size: {t.TEXT_SM}px;" + ("" if done else " font-weight: 600;"))
            self.task_box.setStyleSheet(
                f"#task {{ background: {t.SURFACE}; border: 1px solid"
                f" {t.ACCENT if done else t.BORDER}; border-radius: {t.RADIUS_MD}px; }}")
        fit_height(self)


class WelcomeCard(QFrame):
    """The first thing anybody sees: what this is, and in which language."""

    start = pyqtSignal()
    leave = pyqtSignal()
    language_chosen = pyqtSignal(str)

    WIDTH = 460

    def __init__(self, first_run: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("welcome")
        self.setFixedWidth(self.WIDTH)
        self.setStyleSheet(
            f"#welcome {{ background: {t.RAISED}; border: 1px solid {t.BORDER};"
            f" border-radius: {t.RADIUS_XL}px; }}")
        column = QVBoxLayout(self)
        column.setContentsMargins(t.SPACE_6, t.SPACE_6, t.SPACE_6, t.SPACE_6)
        column.setSpacing(0)
        self.hero = Hero(208, loop=True)
        column.addWidget(self.hero)
        column.addSpacing(t.SPACE_5)
        title = QLabel(tr("Welcome to Laydown") if first_run else tr("Tour of the app"))
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        title.setWordWrap(True)
        column.addWidget(title)
        column.addSpacing(t.SPACE_2)
        text = QLabel(tr(
            "Laydown puts the pages of a PDF on printing sheets: booklets, cards, labels and "
            "handouts. Try it with a small sample. It takes about two minutes."))
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(text)
        column.addSpacing(t.SPACE_6)

        row = QHBoxLayout()
        row.setSpacing(t.SPACE_3)
        self.languages = LanguageBox()
        self.languages.activated.connect(
            lambda _: self.language_chosen.emit(self.languages.currentData()))
        row.addWidget(self.languages)
        row.addStretch(1)
        self.skip = QPushButton(tr("Not now"))
        self.skip.clicked.connect(self.leave)
        self.go = QPushButton(tr("Start the tour"))
        self.go.setProperty("accent", True)
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        for button in (self.skip, self.go):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(32)
            row.addWidget(button)
        column.addLayout(row)


class DoneCard(QFrame):
    """The end: what now?"""

    own_file = pyqtSignal()
    keep = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("done")
        self.setFixedWidth(440)
        self.setStyleSheet(
            f"#done {{ background: {t.RAISED}; border: 1px solid {t.BORDER};"
            f" border-radius: {t.RADIUS_XL}px; }}")
        column = QVBoxLayout(self)
        column.setContentsMargins(t.SPACE_6, t.SPACE_6, t.SPACE_6, t.SPACE_6)
        column.setSpacing(0)
        title = QLabel(tr("That's all you need"))
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        column.addWidget(title)
        column.addSpacing(t.SPACE_2)
        text = QLabel(tr("Point at any label in the settings to read what it does. You can "
                         "start this tour again from the Help menu."))
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(text)
        column.addSpacing(t.SPACE_6)
        row = QHBoxLayout()
        row.setSpacing(t.SPACE_3)
        row.addStretch(1)
        stay = QPushButton(tr("Keep the sample"))
        stay.clicked.connect(self.keep)
        self.open_button = QPushButton(tr("Open my own file"))
        self.open_button.setProperty("accent", True)
        self.open_button.clicked.connect(self.own_file)
        for button in (stay, self.open_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(32)
            row.addWidget(button)
        column.addLayout(row)


class LanguageBox(QComboBox):
    """
    Every language under its own name, each in a font that has its letters.

    The fonts come when the list is opened. Measuring a name in Chinese or Hindi loads the
    whole font: all of them together are 400 MB that most people would never look at.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(tr("Language"))
        self.setMinimumWidth(170)
        self.setMaxVisibleItems(16)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for entry in LANGUAGES:
            self.addItem(entry.name, entry.code)
        self.setCurrentIndex(self.findData(language()))

    def showPopup(self) -> None:
        for index, entry in enumerate(LANGUAGES):
            font = QFont()
            font.setFamilies(families(entry.code))
            font.setPixelSize(t.TEXT_SM)
            self.setItemData(index, font, Qt.ItemDataRole.FontRole)
        super().showPopup()


# ── the light ────────────────────────────────────────

class Tour(QWidget):
    """Lies over the whole window. ``finished`` comes once, however it ends."""

    finished = pyqtSignal(bool)          # whether it went to the end
    language_chosen = pyqtSignal(str)
    open_file = pyqtSignal()

    def __init__(self, window, first_run: bool = False):
        super().__init__(window)
        self.setObjectName("tour")
        self._window = window
        self._first_run = first_run
        self._index = -1
        self._done = False
        self._start = None                  # what the step's `begin` noted down
        self._light: Optional[QRectF] = None
        self._pulse = 0.0
        self._ended = False

        self._move = QVariantAnimation(self)
        self._move.setDuration(280 if wants_motion() else 0)
        self._move.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._move.valueChanged.connect(self._on_moved)
        self._beat = QTimer(self)
        self._beat.setInterval(33)
        self._beat.timeout.connect(self._on_beat)
        self._watch = QTimer(self)
        self._watch.setInterval(120)
        self._watch.timeout.connect(self._look_after)

        self.card = TourCard(self)
        self.card.back.connect(lambda: self.go(self._index - 1))
        self.card.forward.connect(self._on_forward)
        self.card.skip_button.clicked.connect(lambda: self.go(self._index + 1))
        self.card.leave.connect(lambda: self.end(False))
        self.card.chapter.connect(self._on_chapter)
        self.card.hide()
        self.welcome = WelcomeCard(first_run, self)
        self.welcome.start.connect(self.begin)
        self.welcome.leave.connect(lambda: self.end(False))
        self.welcome.language_chosen.connect(self.language_chosen)
        self.farewell = DoneCard(self)
        self.farewell.own_file.connect(lambda: (self.end(True), self.open_file.emit()))
        self.farewell.keep.connect(lambda: self.end(True))
        self.farewell.hide()

        window.installEventFilter(self)
        self.setGeometry(window.rect())
        self._place()
        self.show()
        self.raise_()
        self.welcome.go.setFocus()

    # ── going through it ─────────────────────────

    @property
    def index(self) -> int:
        return self._index

    def begin(self) -> None:
        self._window.start_tour_job()
        self.welcome.hide()
        self.go(0)

    def go(self, index: int) -> None:
        if index >= len(STEPS):
            self._say_goodbye()
            return
        self._index = max(0, index)
        step = STEPS[self._index]
        window = self._window
        if step.chapter < 4:
            window._tab_buttons[step.chapter].click()
        window._canvas.fit_width()
        self._start = step.begin(window) if step.begin else None
        self._done = step.done is None
        self.card.show_step(step, self._index == 0, self._index == len(STEPS) - 1)
        self.card.show()
        self.farewell.hide()
        self._aim()
        # Where a control ends up is known once the panel has laid itself out again.
        QTimer.singleShot(0, self._aim)
        self._beat.start()
        self._watch.start()
        self.card.next_button.setFocus()

    def _on_forward(self) -> None:
        step = STEPS[self._index]
        if step.done is not None and not self._done:
            step.show(self._window)
            self._look_after()
            return
        self.go(self._index + 1)

    def _on_chapter(self, chapter: int) -> None:
        self.go(next(i for i, step in enumerate(STEPS) if step.chapter == chapter))

    def _look_after(self) -> None:
        """Has it been done? And is the light still where the control is?"""
        if self._ended or not 0 <= self._index < len(STEPS) or self.farewell.isVisible():
            return
        step = STEPS[self._index]
        if step.done is not None and not self._done and step.done(self._window, self._start):
            self._done = True
            self.card.set_done(step, True, self._index == len(STEPS) - 1)
            if step.look:
                # The new sheets first, then closer.
                QTimer.singleShot(450, lambda i=self._index: self._look_closer(i))
        self._aim()

    def _look_closer(self, index: int, tries: int = 20) -> None:
        if self._ended or index != self._index:
            return
        if not STEPS[index].look(self._window._canvas) and tries:
            QTimer.singleShot(100, lambda: self._look_closer(index, tries - 1))

    def _say_goodbye(self) -> None:
        self._index = len(STEPS)
        self._watch.stop()
        self._beat.stop()
        self.card.hide()
        self._light = None
        self.farewell.show()
        self._place()
        self.farewell.open_button.setFocus()

    def end(self, completed: bool) -> None:
        if self._ended:
            return
        self._ended = True
        for clock in (self._watch, self._beat):
            clock.stop()
        self._move.stop()
        self._window.removeEventFilter(self)
        self.hide()
        self.deleteLater()
        self.finished.emit(completed)

    # ── the light ────────────────────────────────

    def _target_rect(self) -> Optional[QRectF]:
        if not 0 <= self._index < len(STEPS):
            return None
        target = STEPS[self._index].target(self._window)
        if target is None:
            return None
        if isinstance(target, QWidget):
            if not target.isVisible():
                return None
            inside = self._window._canvas if target is self._window._canvas else target
            box = QRect(inside.mapTo(self._window, QPoint(0, 0)), inside.size())
            if inside is self._window._canvas:
                return QRectF(box)
        else:
            box = target
        return QRectF(box).adjusted(-_PAD, -_PAD, _PAD, _PAD)

    def _aim(self) -> None:
        target = self._target_rect()
        if target == self._light and self._move.state() != QVariantAnimation.State.Running:
            self._place()
            return
        if target is None or self._light is None or not self._move.duration():
            self._light = target
            self._place()
            return
        if self._move.state() == QVariantAnimation.State.Running:
            if self._move.endValue() == target:
                return
            self._move.stop()
        self._move.setStartValue(self._light)
        self._move.setEndValue(target)
        self._move.start()

    def _on_moved(self, where) -> None:
        self._light = QRectF(where)
        self._place()

    def _on_beat(self) -> None:
        self._pulse = (self._pulse + 0.02) % 1.0
        if self._light is not None and not self._done:
            self.update(self._light.toRect().adjusted(-14, -14, 14, 14))

    def _canvas_rect(self) -> QRect:
        view = self._window._view
        return QRect(view.mapTo(self._window, QPoint(0, 0)), view.size())

    def _place(self) -> None:
        """Put the cards where they belong, and let clicks through where there is light."""
        for middle in (self.welcome, self.farewell):
            if middle.isVisible() or middle is self.welcome and self._index < 0:
                fit_height(middle)
                middle.move((self.width() - middle.width()) // 2,
                            max(0, (self.height() - middle.height()) // 2))
        if self._index < 0 or self._index >= len(STEPS):
            self.clearMask()
            self.update()
            return

        fit_height(self.card)
        self.card.move(self._card_place())
        window = QRegion(self.rect())
        open_ = QRegion(self._canvas_rect())
        if self._light is not None:
            open_ += QRegion(self._light.toRect().adjusted(3, 3, -3, -3))
        self.setMask((window - open_) + QRegion(self.card.geometry()))
        self.update()

    def _card_place(self) -> QPoint:
        """In the settings column, under the light, above it, or as a last resort beside it."""
        panel = self._window._settings_panel
        column = QRect(panel.mapTo(self._window, QPoint(0, 0)), panel.size())
        x = column.x() + (column.width() - self.card.width()) // 2
        gap = t.SPACE_5
        top = column.y() + t.HEADER_H + gap
        light = self._light
        if light is None or not light.intersects(QRectF(column)):
            return QPoint(x, top)
        below, above = round(light.bottom()) + gap, round(light.top()) - gap - self.card.height()
        lowest = self.height() - self.card.height() - gap
        if below <= lowest:
            return QPoint(x, below)
        if above >= 0:
            return QPoint(x, above)
        # A small window: beside the settings, over the edge of the preview.
        beside = (column.x() - self.card.width() - gap if column.x() > gap + self.card.width()
                  else column.right() + gap)
        return QPoint(beside, max(0, min(lowest, round(light.top()))))

    # ── painting and events ──────────────────────

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = QPainterPath()
        dark.setFillRule(Qt.FillRule.OddEvenFill)
        dark.addRect(QRectF(self.rect()))
        if 0 <= self._index < len(STEPS):
            canvas = QPainterPath()
            canvas.addRect(QRectF(self._canvas_rect()))
            dark = dark.subtracted(canvas)
            if self._light is not None:
                hole = QPainterPath()
                hole.addRoundedRect(self._light, t.RADIUS_LG, t.RADIUS_LG)
                dark = dark.subtracted(hole)
        p.fillPath(dark, _DIM)
        if self._light is None or not 0 <= self._index < len(STEPS):
            return
        p.setBrush(Qt.BrushStyle.NoBrush)
        if not self._done:                     # a ring that spreads: "here"
            colour = QColor(t.ACCENT)
            colour.setAlphaF(max(0.0, 0.55 * (1 - self._pulse)))
            grow = 10 * self._pulse
            p.setPen(QPen(colour, 2))
            p.drawRoundedRect(self._light.adjusted(-grow, -grow, grow, grow),
                              t.RADIUS_LG + grow, t.RADIUS_LG + grow)
        p.setPen(QPen(QColor(t.ACCENT), 2))
        p.drawRoundedRect(self._light.adjusted(1, 1, -1, -1), t.RADIUS_LG, t.RADIUS_LG)

    def eventFilter(self, watched, event) -> bool:
        if watched is self._window and event.type() == QEvent.Type.Resize and not self._ended:
            self.setGeometry(self._window.rect())
            self._light = self._target_rect()
            self._place()
        return False

    def mousePressEvent(self, event) -> None:
        event.accept()                         # covered is covered

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.end(False)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focus = self.focusWidget()
            if isinstance(focus, QAbstractButton):
                focus.click()
                return
        super().keyPressEvent(event)
