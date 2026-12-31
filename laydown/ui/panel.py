"""
The settings panel: schema in, widgets out.

Nothing here knows what a booklet or a bleed is. It walks ``ui/schema.SCHEMA``,
builds a control per entry, and writes every edit into one :class:`ValueStore`.
That single store is what makes undo/redo, per-section reset and presets fall out
almost for free, rather than each needing its own machinery.

Controls whose ``visible_when`` doesn't hold are *hidden*, not disabled — a control
that can't act must not be on screen (docs/ai/DECISIONS.md).
"""

import copy
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from laydown.engine.capabilities import assign
from laydown.engine.data_model import Project
from laydown.engine.utils import Unit
from laydown.i18n import tr
from laydown.ui import theme as t
from laydown.ui.components import (
    FieldRow, PairRow, SectionHeader, Segmented, Switch, Tiles, divider,
)
from laydown.ui.schema import (
    Control, ControlType, Section, Tab, defaults, effective, is_length, is_visible,
)

_UNDO_LIMIT = 200

#: Edits to one field closer together than this are one undo step: typing "120" or
#: holding a spin arrow should not take three (or thirty) presses of Ctrl+Z to take back.
_MERGE_WITHIN_S = 1.0

_TILE_ICONS = {
    "layout.layout_type": (
        "layout_nup", "layout_booklet", "layout_repeat", "layout_stack"),
}


class LengthSpin(QDoubleSpinBox):
    """
    A length field: stores millimetres, shows whatever unit the operator prefers.

    The model is millimetres throughout (docs/ai/DECISIONS.md), so the unit never
    reaches the engine — it only changes what gets typed and read. A US shop setting
    up Letter work can think in inches without anyone converting by hand.
    """

    mm_changed = pyqtSignal(float)

    def __init__(self, minimum_mm: float, maximum_mm: float, value_mm: float,
                 unit: Unit = Unit.MM, parent=None):
        super().__init__(parent)
        self._min_mm, self._max_mm = minimum_mm, maximum_mm
        self._mm = value_mm
        self._unit = unit
        self._syncing = False
        self.apply_unit(unit)
        self.valueChanged.connect(self._on_edited)

    def _on_edited(self, shown: float) -> None:
        if self._syncing:
            return
        self._mm = self._unit.to_mm(shown)
        self.mm_changed.emit(self._mm)

    def mm(self) -> float:
        return self._mm

    def set_mm(self, value: float) -> None:
        self._mm = value
        self._refresh()

    def apply_unit(self, unit: Unit) -> None:
        self._unit = unit
        self._refresh()

    def _refresh(self) -> None:
        self._syncing = True
        self.setDecimals(self._unit.decimals)
        self.setSingleStep(self._unit.step)
        self.setSuffix(self._unit.suffix)
        self.setRange(self._unit.from_mm(self._min_mm), self._unit.from_mm(self._max_mm))
        self.setValue(self._unit.from_mm(self._mm))
        self._syncing = False


class ValueStore(QObject):
    """
    Every setting the panel edits, in one place, keyed by schema target.

    One store is what lets undo be a snapshot rather than a per-widget protocol,
    and lets a preset be a dict rather than a migration.
    """

    changed = pyqtSignal()
    unit_changed = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._values: Dict[str, Any] = defaults()
        self._values["preprocessors"] = []
        self._values["marks"] = []
        self._undo: List[dict] = []
        self._redo: List[dict] = []
        self._last_edit: Tuple[str, float] = ("", 0.0)
        # Display only — never reaches the engine, and so deliberately not a schema
        # target: the capability contract would rightly reject one.
        self._unit = Unit.MM

    @property
    def unit(self) -> Unit:
        return self._unit

    def set_unit(self, unit: Unit) -> None:
        if unit is self._unit:
            return
        self._unit = unit
        self.unit_changed.emit(unit)

    # -- read/write

    def get(self, target: str) -> Any:
        return self._values.get(target)

    def set(self, target: str, value: Any, *, record: bool = True, merge: str = "") -> None:
        """
        Change one setting. Edits carrying the same *merge* key in quick succession —
        keystrokes in one field — undo together.
        """
        if self._values.get(target) == value:
            return
        now = time.monotonic()
        key, last = self._last_edit
        continues = bool(merge) and merge == key and now - last < _MERGE_WITHIN_S
        if record and not (continues and self._undo):
            self._push_undo()
        self._last_edit = (merge, now)
        # A copy: whoever handed the list over keeps no way to change it unnoticed.
        self._values[target] = copy.deepcopy(value)
        self.changed.emit()

    def values(self) -> dict:
        return copy.deepcopy(self._values)

    def load(self, values: dict, *, record: bool = True) -> None:
        if record:
            self._push_undo()
        base = defaults()
        base["preprocessors"] = []
        base["marks"] = []
        base.update(copy.deepcopy(values))
        self._values = base
        self.changed.emit()

    # -- the whole state, for something that has to leave no trace (the tour)

    def snapshot(self) -> tuple:
        return copy.deepcopy((self._values, self._undo, self._redo))

    def restore(self, state: tuple) -> None:
        self._values, self._undo, self._redo = copy.deepcopy(state)
        self._last_edit = ("", 0.0)
        self.changed.emit()

    # -- history

    def _push_undo(self) -> None:
        self._undo.append(copy.deepcopy(self._values))
        del self._undo[:-_UNDO_LIMIT]
        self._redo.clear()
        self._last_edit = ("", 0.0)

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if not self._undo:
            return
        self._redo.append(copy.deepcopy(self._values))
        self._values = self._undo.pop()
        self._last_edit = ("", 0.0)
        self.changed.emit()

    def redo(self) -> None:
        if not self._redo:
            return
        self._undo.append(copy.deepcopy(self._values))
        self._values = self._redo.pop()
        self.changed.emit()

    # -- the product

    def to_project(self, source_pdf_path: str = "") -> Project:
        """
        Assemble a Project. Targets are dotted paths, so this is mechanical — except that
        a setting which does not apply right now is left at its default (see
        ``schema.effective``).
        """
        project = Project()
        for target, value in effective(self._values).items():
            assign(project, target, copy.deepcopy(value))
        project.source_pdf_path = source_pdf_path
        return project

    def reset_targets(self, targets: List[str]) -> None:
        """Restore just these settings — what a section's Reset does."""
        base = {**defaults(), "preprocessors": [], "marks": []}
        restored = {k: base[k] for k in targets if k in base and self._values.get(k) != base[k]}
        if not restored:
            return
        self._push_undo()
        self._values.update(restored)
        self.changed.emit()


def _build_control(control: Control, store):
    """
    One schema entry → (row to show, the bound widget).

    The bound widget is handed back separately so the panel can push values *into*
    it later. Undo, redo and loading a preset all change the store underneath the
    widgets, and a control still showing the old value while the store holds the
    new one is the panel lying about the job.
    """
    value = store.get(control.target)
    # The schema is written in English; this is where it meets the reader.
    label, description = tr(control.label), tr(control.description)
    options = [(option, tr(text)) for option, text in control.options]

    if control.type is ControlType.SWITCH:
        widget = Switch()
        widget.setChecked(bool(value))
        widget.toggled.connect(lambda v, c=control: store.set(c.target, bool(v)))
        widget.setAccessibleName(label)
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(t.SPACE_3)
        caption = QLabel(label)
        caption.setStyleSheet(f"color: {t.FG}; font-size: {t.TEXT_XS}px;")
        caption.setWordWrap(True)
        if description:
            caption.setToolTip(description)
            widget.setToolTip(description)
        line.addWidget(caption, 1)
        line.addWidget(widget, 0, Qt.AlignmentFlag.AlignRight)
        return row, widget

    if control.type is ControlType.SEGMENTED:
        widget = Segmented(options)
        widget.set_value(value)
        widget.changed.connect(lambda v, c=control: store.set(c.target, v))
        return FieldRow(label, widget, description), widget

    if control.type is ControlType.TILES:
        widget = Tiles(options, list(_TILE_ICONS[control.target]))
        widget.set_value(value)
        widget.changed.connect(lambda v, c=control: store.set(c.target, v))
        return FieldRow(label, widget, description), widget

    if control.type is ControlType.SELECT:
        widget = QComboBox()
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for option_value, text in options:
            widget.addItem(text, option_value)
        index = widget.findData(value)
        if index >= 0:
            widget.setCurrentIndex(index)
        widget.currentIndexChanged.connect(
            lambda _, c=control, w=widget: store.set(c.target, w.currentData()))
        return FieldRow(label, widget, description), widget

    if control.type is ControlType.NUMBER:
        if is_length(control):
            widget = LengthSpin(control.minimum, control.maximum, float(value or 0.0),
                                store.unit)
            widget.mm_changed.connect(
                lambda v, c=control: store.set(c.target, v, merge=c.target))
        elif control.decimals:
            widget = QDoubleSpinBox()
            widget.setDecimals(control.decimals)
            widget.setRange(control.minimum, control.maximum)
            widget.setSingleStep(control.step)
            widget.setValue(value or 0)
            widget.valueChanged.connect(
                lambda v, c=control: store.set(c.target, v, merge=c.target))
        else:
            widget = QSpinBox()
            widget.setRange(int(control.minimum), int(control.maximum))
            widget.setSingleStep(int(control.step) or 1)
            widget.setValue(int(value or 0))
            widget.valueChanged.connect(
                lambda v, c=control: store.set(c.target, v, merge=c.target))
        if control.suffix and not is_length(control):
            widget.setSuffix(control.suffix)
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        return FieldRow(label, widget, description), widget

    if control.type is ControlType.TEXT:
        widget = QLineEdit(str(value or ""))
        if control.placeholder:
            widget.setPlaceholderText(tr(control.placeholder))
        widget.textChanged.connect(lambda v, c=control: store.set(c.target, v, merge=c.target))
        return FieldRow(label, widget, description), widget

    if control.type is ControlType.FILE:
        widget = QLineEdit(str(value or ""))
        widget.setPlaceholderText(tr(control.placeholder))
        widget.textChanged.connect(lambda v, c=control: store.set(c.target, v, merge=c.target))
        browse = QPushButton(tr("Choose…"))
        browse.setCursor(Qt.CursorShape.PointingHandCursor)

        def choose() -> None:
            path, _ = QFileDialog.getOpenFileName(
                widget, tr("Choose artwork"), widget.text(), tr("PDF files") + " (*.pdf)")
            if path:
                widget.setText(path)

        browse.clicked.connect(choose)
        both = QWidget()
        line = QHBoxLayout(both)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(t.SPACE_3)
        line.addWidget(widget, 1)
        line.addWidget(browse)
        return FieldRow(label, both, description), widget

    return None, None  # collections are supplied by the caller


def build_rows(controls: Sequence[Control], store, column: QVBoxLayout,
               collection_factory=None) -> Tuple[List[tuple], Dict[str, QWidget]]:
    """
    Build *controls* into *column*, two to a row where they are marked as halves.

    Returns ([(control, row widget)], {target: bound widget}).
    """
    rows: List[tuple] = []
    bound: Dict[str, QWidget] = {}
    pair: Optional[PairRow] = None
    for control in controls:
        if control.type is ControlType.COLLECTION:
            row, widget = (collection_factory(control) if collection_factory else None), None
        else:
            row, widget = _build_control(control, store)
        if row is None:
            continue
        if control.half:
            if pair is None or pair.is_full():
                pair = PairRow()
                column.addWidget(pair)
            pair.add(row)
        else:
            pair = None
            column.addWidget(row)
        rows.append((control, row))
        if widget is not None:
            bound[control.target] = widget
    return rows, bound


def _shows(widget: QWidget, value: Any) -> bool:
    """Whether a control is already showing *value*."""
    if isinstance(widget, LengthSpin):
        return abs(widget.mm() - float(value or 0.0)) < 1e-9
    if isinstance(widget, (Segmented, Tiles)):
        return widget.value() == value
    if isinstance(widget, Switch):
        return widget.isChecked() == bool(value)
    if isinstance(widget, QComboBox):
        return widget.currentData() == value
    if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
        return widget.value() == (value or 0)
    if isinstance(widget, QLineEdit):
        return widget.text() == str(value or "")
    return False


class SectionWidget(QWidget):
    """A titled, collapsible group of controls with its own reset."""

    def __init__(self, section: Section, store: ValueStore,
                 collection_factory=None, parent=None):
        super().__init__(parent)
        self.section = section
        self._store = store

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        self.header = SectionHeader(tr(section.title))
        self.header.reset_clicked.connect(self._reset)
        self.header.toggled.connect(self._set_expanded)
        column.addWidget(self.header)

        self._body = QWidget()
        body = QVBoxLayout(self._body)
        body.setContentsMargins(
            t.PANEL_PAD, t.SECTION_TOP_PAD, t.PANEL_PAD, t.SECTION_BOTTOM_PAD)
        body.setSpacing(t.SPACE_4)

        self._rows, self._bound = build_rows(
            section.controls, store, body, collection_factory)
        self._pairs = self._body.findChildren(PairRow)

        column.addWidget(self._body)
        column.addWidget(divider())
        store.unit_changed.connect(self.apply_unit)

    def apply_unit(self, unit) -> None:
        for widget in self._bound.values():
            if isinstance(widget, LengthSpin):
                widget.apply_unit(unit)

    def sync_from_store(self, values: dict) -> None:
        """
        Push store values back into every widget — after undo, redo or a preset load.

        All of them, not just the ones that are easy: this used to handle length
        fields only, so undoing a change to the booklet type left the segmented
        control showing the old choice while the store (and the preview, and the
        exported PDF) had the new one.
        """
        for target, widget in self._bound.items():
            if target not in values:
                continue
            value = values[target]
            if _shows(widget, value):
                continue  # rewriting a field somebody is typing in moves their cursor
            widget.blockSignals(True)
            try:
                if isinstance(widget, LengthSpin):
                    widget.set_mm(float(value or 0.0))
                elif isinstance(widget, (Segmented, Tiles)):
                    widget.set_value(value)
                elif isinstance(widget, Switch):
                    widget.setChecked(bool(value))
                elif isinstance(widget, QComboBox):
                    index = widget.findData(value)
                    if index >= 0:
                        widget.setCurrentIndex(index)
                elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                    widget.setValue(value or 0)
                elif isinstance(widget, QLineEdit):
                    widget.setText(str(value or ""))
            finally:
                widget.blockSignals(False)

    def _set_expanded(self, expanded: bool) -> None:
        self._body.setVisible(expanded)

    def _reset(self) -> None:
        self._store.reset_targets([c.target for c in self.section.controls])

    def refresh(self, values: dict) -> bool:
        """Apply visibility; return whether this section has anything to show."""
        any_visible = changed = False
        for control, widget in self._rows:
            visible = is_visible(control, values)
            widget.setVisible(visible)
            any_visible = any_visible or visible
            default = [] if control.type is ControlType.COLLECTION else control.default
            changed = changed or (visible and values.get(control.target) != default)
        for pair in self._pairs:
            pair.refresh()
        self.header.set_changed(changed)

        shown = any_visible and is_visible(self.section, values)
        self.setVisible(shown)  # a section with nothing usable hides itself
        return shown


class SchemaTab(QWidget):
    """One tab's worth of sections."""

    def __init__(self, tab: Tab, store: ValueStore, collection_factory=None, parent=None,
                 first: Optional[QWidget] = None):
        """*first* goes above the sections: the file list, which is not a setting."""
        super().__init__(parent)
        self.tab = tab
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        if first is not None:
            column.addWidget(first)

        self.sections = [
            SectionWidget(section, store, collection_factory) for section in tab.sections
        ]
        for widget in self.sections:
            column.addWidget(widget)
        column.addStretch(1)

    def refresh(self, values: dict) -> None:
        for section in self.sections:
            section.refresh(values)

    def sync_from_store(self, values: dict) -> None:
        for section in self.sections:
            section.sync_from_store(values)
