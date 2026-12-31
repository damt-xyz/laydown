"""
The start page: what fills the canvas while no file is open.
"""

import os
from typing import Sequence

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from laydown.i18n import tr
from laydown.ui import theme as t
from laydown.ui.components import Elided
from laydown.ui.hero import Hero
from laydown.ui.icons import lucide

_RECENT_SHOWN = 5


# ── the start page ───────────────────────────────────

class StartPage(QWidget):
    """Shown in place of the canvas until a file is open."""

    open_requested = pyqtSignal()
    sample_requested = pyqtSignal()
    recent_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("start")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(f"#start {{ background: {t.BG}; }}")
        outer = QHBoxLayout(self)
        outer.addStretch(1)
        holder = QWidget()
        holder.setFixedWidth(400 + 2 * t.SPACE_3)
        outer.addWidget(holder)
        outer.addStretch(1)

        whole = QVBoxLayout(holder)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.addStretch(2)
        # The rows of recent files light up a little wider than their text; everything
        # else is indented by that much, so all the text and buttons share two edges.
        column = QVBoxLayout()
        column.setContentsMargins(t.SPACE_3, 0, t.SPACE_3, 0)
        column.setSpacing(0)
        whole.addLayout(column)
        self.hero = Hero(200)
        column.addWidget(self.hero)
        column.addSpacing(t.SPACE_6)

        title = QLabel(tr("Open a PDF to start"))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        column.addWidget(title)
        column.addSpacing(t.SPACE_2)
        text = QLabel(tr("Drop it anywhere in this window, or choose it below. "
                         "Several files and images work too."))
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(text)
        column.addSpacing(t.SPACE_5 + 4)

        buttons = QHBoxLayout()
        buttons.setSpacing(t.SPACE_3)
        self.open_button = QPushButton(tr("Open files…"))
        self.open_button.setProperty("accent", True)
        self.open_button.clicked.connect(self.open_requested)
        self.sample_button = QPushButton(tr("Try the sample"))
        self.sample_button.clicked.connect(self.sample_requested)
        for button in (self.open_button, self.sample_button):
            button.setFixedHeight(36)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button, 1)
        column.addLayout(buttons)

        self._recent_box = QWidget()
        recent = QVBoxLayout(self._recent_box)
        recent.setContentsMargins(0, t.SPACE_6 + 4, 0, 0)
        recent.setSpacing(2)
        caption = QLabel(tr("Recent"))
        caption.setStyleSheet(f"color: {t.FG_FAINT}; font-size: {t.TEXT_XS}px; padding: 0 0 4px {t.SPACE_3}px;")
        recent.addWidget(caption)
        self._recent_list = QVBoxLayout()
        self._recent_list.setSpacing(2)
        recent.addLayout(self._recent_list)
        whole.addWidget(self._recent_box)
        whole.addStretch(3)
        self.set_recent([])

    def set_recent(self, paths: Sequence[str]) -> None:
        while self._recent_list.count():
            widget = self._recent_list.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for path in list(paths)[:_RECENT_SHOWN]:
            row = _RecentRow(path)
            row.clicked.connect(lambda _=False, p=path: self.recent_requested.emit(p))
            self._recent_list.addWidget(row)
        self._recent_box.setVisible(bool(paths))

    def mouseDoubleClickEvent(self, _event) -> None:
        self.open_requested.emit()


class _RecentRow(QPushButton):
    """A recent file: its name, and the folder it is in."""

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.setToolTip(path)
        self.setAccessibleName(os.path.basename(path))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(34)
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid transparent;"
            f" border-radius: {t.RADIUS_MD}px; }}"
            f"QPushButton:hover {{ background: {t.RAISED}; }}"
            f"QPushButton[keyboardFocus=\"true\"] {{ border-color: {t.ACCENT}; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(t.SPACE_3 - 1, 0, t.SPACE_3 - 1, 0)  # its border is 1
        row.setSpacing(t.SPACE_3)
        icon = QLabel()
        icon.setPixmap(lucide("file", 16, t.FG_FAINT).pixmap(16, 16))
        icon.setFixedWidth(16)
        row.addWidget(icon)
        name = Elided(os.path.basename(path))
        name.setStyleSheet(f"font-size: {t.TEXT_SM}px;")
        row.addWidget(name, 3)
        folder = Elided(os.path.basename(os.path.dirname(path)) or os.path.dirname(path),
                        Qt.TextElideMode.ElideRight)
        folder.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        folder.setStyleSheet(f"color: {t.FG_FAINT}; font-size: {t.TEXT_XS}px;")
        row.addWidget(folder, 2)
        for child in (icon, name, folder):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
