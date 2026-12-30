"""
The files being imposed, in order: the first thing in the Source tab.

Not a setting — a preset for a job must not carry last month's file names — so it sits
beside the schema rather than in it.
"""

import os
from typing import List, Sequence

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from laydown.engine.source import IMAGE_EXTENSIONS
from laydown.i18n import tr
from laydown.ui import theme as t
from laydown.ui.components import Elided, SectionHeader, divider, icon_button
from laydown.ui.icons import lucide


class FilesPanel(QWidget):
    add_requested = pyqtSignal()
    changed = pyqtSignal(list)     # the new list of paths

    def __init__(self, parent=None):
        super().__init__(parent)
        self._paths: List[str] = []
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.header = SectionHeader(tr("Files"))
        column.addWidget(self.header)
        body = QWidget()
        self.header.toggled.connect(body.setVisible)
        inner = QVBoxLayout(body)
        inner.setContentsMargins(
            t.PANEL_PAD, t.SECTION_TOP_PAD, t.PANEL_PAD, t.SECTION_BOTTOM_PAD)
        inner.setSpacing(t.SPACE_4)
        self._empty = QLabel(tr("No file open."))
        self._empty.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        inner.addWidget(self._empty)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(2)
        inner.addLayout(self._rows)
        self.add_button = QPushButton()
        self.add_button.setIcon(lucide("plus", 14, t.FG))
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.setToolTip(
            tr("Pages of the added files follow the ones already here"))
        self.add_button.clicked.connect(self.add_requested)
        inner.addWidget(self.add_button)
        column.addWidget(body)
        column.addWidget(divider())
        self.set_paths([])

    def paths(self) -> List[str]:
        return list(self._paths)

    def set_paths(self, paths: Sequence[str]) -> None:
        self._paths = list(paths)
        while self._rows.count():
            widget = self._rows.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for index, path in enumerate(self._paths):
            self._rows.addWidget(self._row(index, path))
        self._empty.setVisible(not self._paths)
        self.add_button.setText(tr("Add files") if self._paths else tr("Open files"))

    def _row(self, index: int, path: str) -> QWidget:
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        icon = QLabel()
        name = "image" if path.lower().endswith(IMAGE_EXTENSIONS) else "file"
        icon.setPixmap(lucide(name, 16, t.FG_MUTED).pixmap(16, 16))
        icon.setFixedSize(16, 26)
        line.addWidget(icon)
        line.addSpacing(t.SPACE_3)
        label = Elided(os.path.basename(path))
        label.setToolTip(path)
        label.setStyleSheet(f"font-size: {t.TEXT_XS}px;")
        line.addWidget(label, 1)
        if len(self._paths) > 1:
            if index:
                up = icon_button("arrow_up", tr("Move this file up"), 14)
                up.clicked.connect(lambda: self._swap(index, index - 1))
                line.addWidget(up)
            if index < len(self._paths) - 1:
                down = icon_button("arrow_down", tr("Move this file down"), 14)
                down.clicked.connect(lambda: self._swap(index, index + 1))
                line.addWidget(down)
            else:
                line.addSpacing(26)
        remove = icon_button("close", tr("Remove {name}", name=os.path.basename(path)), 14)
        remove.clicked.connect(lambda: self._remove(index))
        line.addWidget(remove)
        return row

    def _swap(self, a: int, b: int) -> None:
        paths = self.paths()
        paths[a], paths[b] = paths[b], paths[a]
        self.changed.emit(paths)

    def _remove(self, index: int) -> None:
        paths = self.paths()
        del paths[index]
        self.changed.emit(paths)
