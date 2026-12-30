"""The app's smaller windows: help, preflight details, passwords, and the notice bar."""

import os
from typing import Callable, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QTextBrowser, QVBoxLayout, QWidget,
)

from laydown import __version__
from laydown.engine.preflight import Finding, Severity
from laydown.ui import theme as t
from laydown.ui.components import icon_button
from laydown.ui.help import tutorials_html
from laydown.ui.icons import lucide

SEVERITY_LOOK = {
    Severity.ERROR: ("error", t.DESTRUCTIVE),
    Severity.WARNING: ("warning", t.ACCENT),
    Severity.NOTE: ("note", t.FG_MUTED),
}


class TutorialsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Laydown — Tutorials & Reference")
        self.resize(760, 640)
        column = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(tutorials_html())
        column.addWidget(browser)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        column.addWidget(buttons)


class PreflightDialog(QDialog):
    """Every finding with what to do about it."""

    def __init__(self, findings: Sequence[Finding], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Preflight")
        self.resize(560, 460)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        area = QScrollArea()
        area.setWidgetResizable(True)
        inner = QWidget()
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(t.SPACE_6, t.SPACE_6, t.SPACE_6, t.SPACE_4)
        rows.setSpacing(t.SPACE_5 + 4)
        if not findings:
            rows.addLayout(self._row("check", t.FG_MUTED, "Nothing to report",
                                     "This job looks fine."))
        for finding in findings:
            icon, colour = SEVERITY_LOOK[finding.severity]
            rows.addLayout(self._row(icon, colour, finding.message, finding.detail))
        rows.addStretch(1)
        area.setWidget(inner)
        column.addWidget(area, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.setContentsMargins(t.SPACE_6, t.SPACE_3, t.SPACE_6, t.SPACE_5)
        buttons.rejected.connect(self.close)
        column.addWidget(buttons)

    @staticmethod
    def _row(icon: str, colour: str, title: str, detail: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(t.SPACE_4)
        mark = QLabel()
        mark.setPixmap(lucide(icon, 18, colour).pixmap(18, 18))
        mark.setFixedSize(18, 18)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        head = QLabel(title)
        head.setTextFormat(Qt.TextFormat.PlainText)  # messages quote file names
        head.setWordWrap(True)
        head.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        head.setStyleSheet(f"font-size: {t.TEXT_SM}px; font-weight: 600;")
        text.addWidget(head)
        if detail:
            body = QLabel(detail)
            body.setTextFormat(Qt.TextFormat.PlainText)
            body.setWordWrap(True)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            body.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
            text.addWidget(body)
        row.addLayout(text, 1)
        return row


def ask_password(parent, path: str, wrong: bool) -> Optional[str]:
    """The password for a locked file, or None if the user would rather not."""
    name = os.path.basename(path)
    text = (f"That password does not open {name}. Try again:" if wrong
            else f"{name} is locked. Password:")
    password, accepted = QInputDialog.getText(
        parent, "Password needed", text, QLineEdit.EchoMode.Password)
    return password if accepted and password else None


class NoticeBar(QFrame):
    """
    A line under the preview that says what just happened and offers the next step.

    Used after an export instead of a message box: the usual next thing is to open the
    file or change something and go again, and neither should start with clicking OK.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("notice")
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(t.PANEL_PAD, t.SPACE_3, t.SPACE_3, t.SPACE_3)
        self._row.setSpacing(t.SPACE_3)
        self._icon = QLabel()
        self._icon.setFixedSize(18, 18)
        self._row.addWidget(self._icon)
        self._text = QLabel()
        self._text.setTextFormat(Qt.TextFormat.PlainText)
        self._text.setWordWrap(True)
        self._row.addWidget(self._text, 1)
        self._buttons: List[QPushButton] = []
        self._close = icon_button("close", "Dismiss")
        self._close.clicked.connect(self.hide)
        self._row.addWidget(self._close)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def text(self) -> str:
        return self._text.text()

    def show_notice(self, text: str, actions: Sequence[Tuple[str, Callable]] = (),
                    icon: str = "check", colour: str = t.ACCENT, seconds: int = 0) -> None:
        for button in self._buttons:
            button.hide()
            button.deleteLater()
        self._buttons = []
        self._icon.setPixmap(lucide(icon, 18, colour).pixmap(18, 18))
        self._text.setText(text)
        for label, slot in actions:
            button = QPushButton(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(slot)
            self._row.insertWidget(self._row.count() - 1, button)
            self._buttons.append(button)
        self.setStyleSheet(
            f"#notice {{ background: {t.RAISED}; border-top: 1px solid {colour}; }}")
        self.show()
        self._timer.stop()
        if seconds:
            self._timer.start(seconds * 1000)


def show_about(parent, icon) -> None:
    html = (
        f"<h2 style='color:{t.ACCENT}; margin-bottom:2px'>Laydown {__version__}</h2>"
        f"<p style='color:{t.FG_MUTED}; margin-top:0'>PDF imposition for commercial printing</p>"
        "<p>Lay your PDF pages out on the press sheet: n-up layouts, booklets "
        "(saddle stitch and perfect binding), cards and labels, printer's marks, and "
        "trim and bleed handling, with a live preview of the finished sheet.</p>"
        "<p>Imposition is <b>vector</b>: pages are embedded, never rasterized, so quality "
        "always follows the source. Everything runs on your machine. Nothing is uploaded, "
        "no account, no telemetry.</p>"
        "<p>Built with Python, PyQt6 and PyMuPDF. Icons by Lucide.</p>"
        "<p><b>Made by <a href='https://damt.xyz'>damt.xyz</a></b><br>"
        "Free and open source under the "
        "<a href='https://www.apache.org/licenses/LICENSE-2.0'>Apache License 2.0</a> "
        "(bundled PyMuPDF/PyQt6 remain under AGPL-3.0/GPL-3.0) · "
        "<a href='https://github.com/damt-xyz/laydown'>source on GitHub</a></p>"
        f"<p style='color:{t.FG_FAINT}'>&copy; 2026 damt.xyz and contributors</p>"
    )
    box = QMessageBox(parent)
    box.setWindowTitle("About Laydown")
    box.setTextFormat(Qt.TextFormat.RichText)
    box.setText(html)
    box.setIconPixmap(icon.pixmap(72, 72))
    # QMessageBox labels don't open links by default; enable it so damt.xyz works.
    for label in box.findChildren(QLabel):
        label.setOpenExternalLinks(True)
    box.exec()
