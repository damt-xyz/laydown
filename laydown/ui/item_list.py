"""
The editor for the two settings that are lists: printer's marks and page steps.

One card per item: a switch, a name, and — opened — the item's own settings. What a card
offers is declared in ``ui/schema.py`` like every other control, and built by the same
code, so a mark's length field follows the display unit and undo like a margin does.

Items are replaced, never edited in place. The two editors this one replaces changed the
very objects the value store was holding; the store then compared the list with itself,
saw no difference, and neither the preview nor undo ever heard about the edit.
"""

import copy
from dataclasses import replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget,
)

from laydown.engine.data_model import (
    MarkItem, MarkType, PreprocessorStep, PreprocessorType,
)
from laydown.engine.utils import Unit
from laydown.i18n import tr
from laydown.ui import theme as t
from laydown.ui.components import Elided, Switch, icon_button
from laydown.ui.icons import lucide
from laydown.ui.schema import (
    MARK_CONTROLS, MARK_NOTES, STEP_CONTROLS, STEP_NAMES, STEP_NOTES, Control,
)


class ItemValues(QObject):
    """One item, dressed as a value store so the ordinary control builder can edit it."""

    changed = pyqtSignal(str)
    unit_changed = pyqtSignal(object)

    def __init__(self, item: Any, unit: Unit, parent=None):
        super().__init__(parent)
        self.item = item
        self.unit = unit

    def get(self, target: str) -> Any:
        return getattr(self.item, target)

    def set(self, target: str, value: Any, **_) -> None:
        if getattr(self.item, target) != value:
            self.item = replace(self.item, **{target: value})
            self.changed.emit(target)


class ItemCard(QFrame):
    """One mark or step."""

    changed = pyqtSignal(str)          # the field that was edited
    remove_requested = pyqtSignal()
    move_requested = pyqtSignal(int)
    expanded_changed = pyqtSignal(bool)

    def __init__(self, item, title: str, note: str, controls: Sequence[Control],
                 unit: Unit, movable: bool, parent=None):
        super().__init__(parent)
        from laydown.ui.panel import build_rows  # panel imports nothing from here

        self.setObjectName("card")
        self.setStyleSheet(
            f"#card {{ background: {t.RAISED}; border: 1px solid {t.BORDER};"
            f"         border-radius: {t.RADIUS_MD}px; }}")
        self.values = ItemValues(item, unit, self)
        self.values.changed.connect(self.changed)
        self._expanded = False

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        self._header = QWidget()
        self._header.setFixedHeight(36)
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self._header)
        row.setContentsMargins(t.SPACE_3, 0, t.SPACE_3, 0)
        row.setSpacing(t.SPACE_1)
        self._chevron = QLabel()
        self._chevron.setFixedSize(16, 16)
        row.addWidget(self._chevron)
        self._title = Elided(title, Qt.TextElideMode.ElideRight)
        self._title.setStyleSheet(f"font-size: {t.TEXT_XS}px;")
        row.addWidget(self._title, 1)
        self.switch = Switch()
        self.switch.setChecked(item.enabled)
        self.switch.setToolTip(tr("Use this one, or keep it for later"))
        self.switch.toggled.connect(lambda on: self.values.set("enabled", bool(on)))
        row.addWidget(self.switch)
        column.addWidget(self._header)

        self._body = QWidget()
        body = QVBoxLayout(self._body)
        body.setContentsMargins(t.SPACE_4, 0, t.SPACE_4, t.SPACE_3)
        body.setSpacing(t.SPACE_3)
        caption = QLabel(note)
        caption.setWordWrap(True)
        caption.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_2XS}px;")
        body.addWidget(caption)
        self.rows, self.bound = build_rows(controls, self.values, body)

        tools = QHBoxLayout()
        tools.setSpacing(0)
        if movable:
            up, down = icon_button("arrow_up", tr("Do this earlier")), icon_button(
                "arrow_down", tr("Do this later"))
            up.clicked.connect(lambda: self.move_requested.emit(-1))
            down.clicked.connect(lambda: self.move_requested.emit(1))
            tools.addWidget(up)
            tools.addWidget(down)
        tools.addStretch(1)
        self.remove = icon_button("trash", tr("Remove {name}", name=title))
        self.remove.clicked.connect(self.remove_requested)
        tools.addWidget(self.remove)
        body.addLayout(tools)
        column.addWidget(self._body)
        self.set_expanded(False)

    def item(self):
        return self.values.item

    def set_unit(self, unit: Unit) -> None:
        self.values.unit = unit
        for widget in self.bound.values():
            if hasattr(widget, "apply_unit"):
                widget.apply_unit(unit)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self._body.setVisible(expanded)
        icon = "chevron_down" if expanded else "chevron_right"
        self._chevron.setPixmap(lucide(icon, 14, t.FG_FAINT).pixmap(14, 14))

    def mousePressEvent(self, event) -> None:
        if (event.button() == Qt.MouseButton.LeftButton
                and self._header.geometry().contains(event.pos())):
            self.set_expanded(not self._expanded)
            self.expanded_changed.emit(self._expanded)
        super().mousePressEvent(event)


class ItemListEditor(QWidget):
    """The list, and the button that adds to it."""

    changed = pyqtSignal(str)   # merge key: edits to one field of one item share it

    def __init__(self, item_class, type_field: str,
                 catalogue: Sequence[Tuple[Any, str, str, Tuple[Control, ...]]],
                 add_label: str, empty_text: str, movable: bool, parent=None):
        super().__init__(parent)
        self._class, self._type_field = item_class, type_field
        self._catalogue: Dict[Any, Tuple[str, str, Tuple[Control, ...]]] = {
            kind: (name, note, controls) for kind, name, note, controls in catalogue}
        self._movable = movable
        self._unit = Unit.MM
        self.cards: List[ItemCard] = []

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(t.SPACE_2)
        self._empty = QLabel(empty_text)
        self._empty.setWordWrap(True)
        self._empty.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        column.addWidget(self._empty)
        self._list = QVBoxLayout()
        self._list.setSpacing(t.SPACE_2)
        column.addLayout(self._list)

        self.add_button = QPushButton(add_label)
        self.add_button.setIcon(lucide("plus", 14, t.FG))
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._menu = QMenu(self)
        self._menu.setToolTipsVisible(True)
        for kind, (name, note, _) in self._catalogue.items():
            action = QAction(name, self, triggered=lambda _, k=kind: self.add(k))
            action.setToolTip(note)
            action.setData(kind)
            self._menu.addAction(action)
        self.add_button.clicked.connect(self._show_menu)
        column.addWidget(self.add_button)

    def _show_menu(self) -> None:
        self._menu.setMinimumWidth(self.add_button.width())
        self._menu.popup(self.add_button.mapToGlobal(self.add_button.rect().bottomLeft()))

    def offered(self) -> list:
        return [action.data() for action in self._menu.actions()]

    # ── the list ─────────────────────────────────

    def items(self) -> list:
        """The current items. Copies: nothing outside can edit what a card shows."""
        return [copy.copy(card.item()) for card in self.cards]

    def set_items(self, items: Sequence[Any]) -> None:
        """Show *items*, keeping the cards that are open, open."""
        if list(items) == self.items():
            return
        opened = [card.is_expanded() for card in self.cards]
        same_kinds = [self._kind(i) for i in items] == [self._kind(c.item()) for c in self.cards]
        self._build(items, opened if same_kinds else [])

    def _kind(self, item) -> Any:
        return getattr(item, self._type_field)

    def _build(self, items: Sequence[Any], opened: Sequence[bool] = ()) -> None:
        for card in self.cards:
            card.hide()
            self._list.removeWidget(card)
            card.deleteLater()
        self.cards = []
        for index, item in enumerate(items):
            name, note, controls = self._catalogue.get(
                self._kind(item), (self._kind(item).value, tr("This version cannot use it."), ()))
            card = ItemCard(copy.copy(item), name, note, controls, self._unit, self._movable)
            card.changed.connect(lambda target, c=card: self._on_edit(c, target))
            card.remove_requested.connect(lambda c=card: self._remove(c))
            card.move_requested.connect(lambda by, c=card: self._move(c, by))
            if index < len(opened) and opened[index]:
                card.set_expanded(True)
            self._list.addWidget(card)
            self.cards.append(card)
        self._empty.setVisible(not self.cards)

    def _on_edit(self, card: ItemCard, target: str) -> None:
        self.changed.emit(f"{self.cards.index(card)}.{target}")

    def add(self, kind) -> None:
        items = self.items() + [self._class(**{self._type_field: kind})]
        self._build(items, [False] * (len(items) - 1) + [True])
        self.changed.emit("")

    def _remove(self, card: ItemCard) -> None:
        index = self.cards.index(card)
        keep = [c for c in self.cards if c is not card]
        self._build([c.item() for c in keep], [c.is_expanded() for c in keep])
        if self.cards:
            self.cards[min(index, len(self.cards) - 1)].setFocus()
        self.changed.emit("")

    def _move(self, card: ItemCard, by: int) -> None:
        index = self.cards.index(card)
        if not 0 <= index + by < len(self.cards):
            return
        order = list(self.cards)
        order.insert(index + by, order.pop(index))
        self._build([c.item() for c in order], [c.is_expanded() for c in order])
        self.changed.emit("")

    def set_unit(self, unit: Unit) -> None:
        self._unit = unit
        for card in self.cards:
            card.set_unit(unit)


def marks_editor(parent: Optional[QWidget] = None) -> ItemListEditor:
    return ItemListEditor(
        MarkItem, "mark_type",
        [(kind, tr(kind.value), tr(MARK_NOTES[kind]), MARK_CONTROLS[kind]) for kind in MarkType],
        tr("Add a mark"), tr("No marks: sheets print clean."), movable=False, parent=parent)


def steps_editor(parent: Optional[QWidget] = None) -> ItemListEditor:
    return ItemListEditor(
        PreprocessorStep, "type",
        [(kind, tr(STEP_NAMES[kind]), tr(STEP_NOTES[kind]), controls)
         for kind, controls in STEP_CONTROLS.items()],
        tr("Add a step"), tr("No steps: pages are used as they are in the file."),
        movable=True, parent=parent)
