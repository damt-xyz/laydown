"""
The control kit — the small set of widgets every settings section is built from.

Recreated from the Toolcraft study (docs/ai/REFERENCE_STUDY.md) in Qt: a 36px
collapsible section header carrying a per-section reset, a real switch rather than a
checkbox, a full-width segmented control for short finite choices, and label-above
rows. None of it is ported code — Toolcraft is React and Tailwind — only the anatomy.
"""

from typing import Any, List, Tuple

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QButtonGroup, QComboBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QPushButton, QScrollArea, QScrollBar, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from laydown.i18n import tr
from laydown.ui import theme as t
from laydown.ui.icons import lucide


class Switch(QAbstractButton):
    """A binary toggle. Its label says what it does, never 'Enable X'."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(34, 20)

    def sizeHint(self) -> QSize:
        return QSize(34, 20)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()

        track = QRectF(0, 2, 34, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.ACCENT if on else t.INPUT_BG))
        p.drawRoundedRect(track, 8, 8)
        if not on:
            p.setPen(QPen(QColor(t.BORDER), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(track.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.ACCENT_FG if on else t.FG_MUTED))
        p.drawEllipse(QPointF(24.0 if on else 10.0, 10.0), 6.0, 6.0)
        if self.property("keyboardFocus"):
            p.setPen(QPen(QColor(t.FG), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(track.adjusted(-0.5, -1.0, 0.5, 1.0).intersected(
                QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)), 9, 9)
        p.end()


class Segmented(QWidget):
    """
    A full-width finite choice. Never sits beside another control.

    Kept to short option sets; the schema test enforces at most four options and
    fourteen characters each, because past that the cells clip and a select is right.
    """

    changed = pyqtSignal(object)

    def __init__(self, options: List[Tuple[Any, str]], parent=None):
        super().__init__(parent)
        self._values = [value for value, _ in options]
        self.setFixedHeight(t.FIELD_H)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)  # or the track isn't drawn
        self.setStyleSheet(
            f"Segmented {{ background: {t.INPUT_BG}; border: 1px solid {t.BORDER};"
            f"             border-radius: {t.RADIUS_MD}px; }}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, (_, text) in enumerate(options):
            button = QPushButton(text.replace("&", "&&"))
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; color: {t.FG_MUTED};"
                f"               border-radius: {t.RADIUS_SM}px; padding: 3px 6px;"
                f"               font-size: {t.TEXT_XS}px; min-height: 0; }}"
                f"QPushButton:hover {{ color: {t.FG}; background: {t.HOVER_WASH}; }}"
                f"QPushButton:checked {{ background: {t.SEGMENT_ON}; color: {t.FG}; }}"
                f"QPushButton[keyboardFocus=\"true\"] {{ border: 1px solid {t.ACCENT}; }}"
            )
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            self._group.addButton(button, index)
            row.addWidget(button, 1)
        self._group.idClicked.connect(
            lambda i: self.changed.emit(self._values[i])
        )

    def value(self) -> Any:
        button = self._group.checkedButton()
        return self._values[self._group.id(button)] if button else None

    def set_value(self, value: Any) -> None:
        if value not in self._values:
            return
        button = self._group.button(self._values.index(value))
        if button:
            button.blockSignals(True)
            button.setChecked(True)
            button.blockSignals(False)


class Tiles(QWidget):
    """
    The main choice of a tab: two by two, icon beside label.

    A segmented control with four real words in it leaves nothing for the words; this
    has room, and the icons make the layouts recognisable at a glance.
    """

    changed = pyqtSignal(object)

    def __init__(self, options: List[Tuple[Any, str]], icons: List[str], parent=None):
        super().__init__(parent)
        self._values = [value for value, _ in options]
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(t.SPACE_3)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, ((_, text), icon) in enumerate(zip(options, icons)):
            button = QToolButton()
            # The leading space is the gap to the icon, which Qt offers no setting for; a
            # bare & would be taken for a keyboard mnemonic and vanish.
            button.setText(" " + text.replace("&", "&&"))
            button.setIcon(lucide(icon, 18, checked_color=t.ACCENT))
            button.setIconSize(QSize(18, 18))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            # A long word in some language must not make the whole column wider.
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setFixedHeight(40)
            button.setStyleSheet(
                f"QToolButton {{ background: {t.INPUT_BG}; border: 1px solid {t.BORDER};"
                f" border-radius: {t.RADIUS_MD}px; color: {t.FG_MUTED};"
                f" font-size: {t.TEXT_XS}px; padding: 0 10px; text-align: left; }}"
                f"QToolButton:hover {{ color: {t.FG}; border-color: {t.FG_FAINT}; }}"
                f"QToolButton:checked {{ background: {t.SELECTED_TILE}; color: {t.FG};"
                f" border-color: {t.ACCENT}; }}"
                f"QToolButton[keyboardFocus=\"true\"] {{ border-color: {t.FG}; }}")
            self._group.addButton(button, index)
            grid.addWidget(button, index // 2, index % 2)
        self._group.idClicked.connect(lambda i: self.changed.emit(self._values[i]))

    def value(self) -> Any:
        button = self._group.checkedButton()
        return self._values[self._group.id(button)] if button else None

    def set_value(self, value: Any) -> None:
        if value in self._values:
            self._group.button(self._values.index(value)).setChecked(True)


def icon_button(icon: str, tip: str, size: int = 16, box: int = 26) -> QToolButton:
    """A small quiet button that is only an icon. The tooltip is its name."""
    button = QToolButton()
    button.setIcon(lucide(icon, size))
    button.setIconSize(QSize(size, size))
    button.setFixedSize(box, box)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(
        f"QToolButton {{ background: transparent; border: 1px solid transparent;"
        f" border-radius: {t.RADIUS_SM}px; padding: 0; }}"
        f"QToolButton:hover {{ background: {t.HOVER_WASH}; }}"
        f"QToolButton[keyboardFocus=\"true\"] {{ border-color: {t.ACCENT}; }}")
    return button


class Elided(QLabel):
    """One line of text that ends in … instead of pushing its neighbours away."""

    def __init__(self, text: str = "", mode=Qt.TextElideMode.ElideMiddle, parent=None):
        super().__init__(parent)
        self._full, self._mode = text, mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:
        self._full = text
        self._elide()

    def full_text(self) -> str:
        return self._full

    def minimumSizeHint(self) -> QSize:
        return QSize(20, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        super().setText(self.fontMetrics().elidedText(self._full, self._mode, self.width()))


class SectionHeader(QWidget):
    """
    The 36px row that titles a section, collapses it, and resets it.

    Reset restores only this section's targets to their schema defaults, which is
    what makes experimenting cheap: you can always get one group back without
    losing the rest of the setup. It is only there when there is something to reset,
    so it doubles as the sign that a section is not at its defaults.
    """

    toggled = pyqtSignal(bool)
    reset_clicked = pyqtSignal()

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._expanded = True
        self.setFixedHeight(t.SECTION_HEADER_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(title)

        row = QHBoxLayout(self)
        row.setContentsMargins(t.PANEL_PAD, 0, t.PANEL_PAD - 4, 0)
        row.setSpacing(t.SPACE_1)

        self._title = QLabel(title)
        self._title.setStyleSheet(
            f"color: {t.FG}; font-size: {t.TEXT_SM}px; font-weight: 600;")
        self._title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self._title, 1)

        self._reset = QPushButton(tr("Reset"))
        self._reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset.setToolTip(tr("Put this section back to its defaults"))
        self._reset.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._reset.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid transparent;"
            f"               color: {t.FG_MUTED}; font-size: {t.TEXT_2XS}px;"
            f"               padding: 1px 6px; min-height: 0; border-radius: {t.RADIUS_SM}px; }}"
            f"QPushButton:hover {{ color: {t.FG}; background: {t.HOVER_WASH}; }}"
            f"QPushButton[keyboardFocus=\"true\"] {{ border-color: {t.ACCENT}; }}"
        )
        self._reset.clicked.connect(self.reset_clicked.emit)
        self._reset.setVisible(False)
        row.addWidget(self._reset)

        self._chevron = QLabel()
        self._chevron.setFixedSize(16, 16)
        row.addWidget(self._chevron)
        self._show_chevron()

    def _show_chevron(self) -> None:
        name = "chevron_down" if self._expanded else "chevron_right"
        self._chevron.setPixmap(lucide(name, 14, t.FG_FAINT).pixmap(14, 14))
        self._chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_changed(self, changed: bool) -> None:
        self._reset.setVisible(changed)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.set_expanded(not self._expanded)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.set_expanded(not self._expanded)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.property("keyboardFocus"):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(t.ACCENT), 1))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(4.5, 4.5, -4.5, -4.5), 4, 4)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self._show_chevron()
        self.toggled.emit(expanded)

    def is_expanded(self) -> bool:
        return self._expanded


def fit_height(widget: QWidget) -> None:
    """
    Make a card of fixed width exactly as high as its text needs.

    Qt only learns about a changed text inside a frame inside the card once it gets round
    to it, and until then answers with the old height. So everything is asked afresh.
    """
    for child in (*widget.findChildren(QWidget), widget):
        if child.layout() is not None:
            child.layout().invalidate()
    layout = widget.layout()
    height = (layout.totalHeightForWidth(widget.width()) if layout.hasHeightForWidth()
              else layout.totalSizeHint().height())
    widget.resize(widget.width(), height)


class FieldRow(QWidget):
    """A labelled control. The label sits above, so long labels never squeeze the field."""

    def __init__(self, label: str, widget: QWidget, description: str = "", parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(t.SPACE_1)

        if label:
            caption = QLabel(label)
            caption.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
            caption.setToolTip(description or label)
            caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            column.addWidget(caption)
        column.addWidget(widget)
        if description:
            widget.setToolTip(description)
        self.widget = widget


class PairRow(QWidget):
    """
    Two short related controls side by side, each taking half the width.

    Only for genuinely paired values (margins, gutters). Segmented controls and
    anything with a long label stack instead. When one of the two does not apply, the
    other takes the whole row.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(t.SPACE_3)
        self.cells: List[QWidget] = []

    def add(self, widget: QWidget) -> None:
        self.cells.append(widget)
        self._row.addWidget(widget, 1)

    def is_full(self) -> bool:
        return len(self.cells) == 2

    def refresh(self) -> None:
        self.setVisible(any(not w.isHidden() for w in self.cells))


class QuietScrollArea(QScrollArea):
    """
    A vertical scroll area whose bar lies over the margin instead of taking width.

    An ordinary bar pushes the content aside when it appears, so the right edge of every
    field in the panel jumped by its width whenever a section opened.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = self.verticalScrollBar()
        self._bar = QScrollBar(Qt.Orientation.Vertical, self)
        self._bar.setVisible(False)
        self._bar.valueChanged.connect(inner.setValue)
        inner.valueChanged.connect(self._bar.setValue)
        inner.rangeChanged.connect(self._follow)

    def _follow(self, low: int, high: int) -> None:
        self._bar.setPageStep(self.verticalScrollBar().pageStep())
        self._bar.setRange(low, high)
        self._bar.setVisible(high > low)
        self._bar.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        width = t.SCROLLBAR_W + 4
        self._bar.setGeometry(self.width() - width, 0, width, self.height())
        self._bar.setPageStep(self.verticalScrollBar().pageStep())


class KeyboardFocus(QObject):
    """
    Focus rings for people using the keyboard, and only for them.

    Installed on the application. Tabbing to a control sets its ``keyboardFocus``
    property, which the stylesheet draws; clicking it does not. Also keeps the mouse
    wheel from changing a field that happens to be under the pointer while the panel is
    being scrolled — a silent edit to a print job.
    """

    _BY_KEYBOARD = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                    Qt.FocusReason.ShortcutFocusReason)

    def eventFilter(self, obj, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.Wheel:
            if isinstance(obj, (QAbstractSpinBox, QComboBox)) and not obj.hasFocus():
                event.ignore()
                return True
        elif kind == QEvent.Type.FocusIn and isinstance(obj, QWidget):
            self._mark(obj, event.reason() in self._BY_KEYBOARD)
        elif kind == QEvent.Type.FocusOut and isinstance(obj, QWidget):
            self._mark(obj, False)
        return False

    @staticmethod
    def _mark(widget: QWidget, on: bool) -> None:
        if bool(widget.property("keyboardFocus")) != on:
            widget.setProperty("keyboardFocus", on)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()


def divider() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {t.BORDER_SOFT}; border: none;")
    return line
