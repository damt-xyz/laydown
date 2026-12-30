"""
The window's end of the preview service (see engine/service.py).

Owns the child process, turns its messages into Qt signals, and restarts it if a PDF
manages to crash it — skipping the sheet that did. ``LAYDOWN_RENDER=thread`` runs the
same service on a thread instead: the tests use it, and so does the app when the
machine will not let it start a second process.
"""

import logging
import multiprocessing
import os
import threading
import time
from typing import List, Optional

from PyQt6.QtCore import QObject, pyqtSignal

from laydown.engine.data_model import Project
from laydown.engine.service import Request, serve
from laydown.i18n import language, tr

_LOG = logging.getLogger(__name__)

#: More crashes than this inside a minute and the document is declared unreadable.
_MAX_CRASHES_PER_MINUTE = 4


class RenderClient(QObject):
    planned = pyqtSignal(int, object)            # generation, PlanInfo
    failed = pyqtSignal(int, str, object)        # generation, message, PasswordNeeded | None
    image = pyqtSignal(int, object)              # generation, SheetImage
    sheet_failed = pyqtSignal(int, int, str)     # generation, index, message
    findings = pyqtSignal(int, object, bool)     # generation, [Finding], artwork inspected too
    export_progress = pyqtSignal(int, int)
    export_done = pyqtSignal(int, str)
    export_failed = pyqtSignal(str, bool)        # message, cancelled
    print_side = pyqtSignal(int, int, int, object)   # width, height, stride, RGB
    print_done = pyqtSignal(str, bool)           # what went wrong, cancelled
    _message = pyqtSignal(int, object)           # epoch, raw message, onto the GUI thread

    def __init__(self, parent=None):
        super().__init__(parent)
        self._conn = None
        self._worker = None           # Process or Thread
        self._reader: Optional[threading.Thread] = None
        self._epoch = 0               # which service instance a message came from
        self._generation = 0
        self._project: Optional[Project] = None
        self._received = 0
        self._drawing: Optional[int] = None
        self._bad_sheets: set = set()
        self._exporting = False
        self._printing = False
        self._crashes: List[float] = []
        self._message.connect(self._on_message)

    # ── lifecycle ────────────────────────────────

    def start(self) -> None:
        """Start the service if it isn't running. Cheap to call; safe to call early."""
        if self._worker is not None:
            return
        self._epoch += 1
        self._received = 0
        if os.environ.get("LAYDOWN_RENDER") != "thread":
            try:
                context = multiprocessing.get_context("spawn")
                self._conn, theirs = context.Pipe()
                self._worker = context.Process(
                    target=serve, args=(theirs, language()), daemon=True, name="Laydown preview")
                self._worker.start()
                theirs.close()
            except OSError as exc:
                _LOG.warning("No preview process (%s); drawing on a thread instead", exc)
                self._worker = None
        if self._worker is None:
            self._conn, theirs = multiprocessing.Pipe()
            self._worker = threading.Thread(target=_serve_on_thread, args=(theirs,), daemon=True)
            self._worker.start()
        self._reader = threading.Thread(
            target=self._read, args=(self._conn, self._epoch), daemon=True)
        self._reader.start()

    def stop(self) -> None:
        """Let the service go. Returns promptly even if it is in the middle of a page."""
        worker, reader, conn = self._worker, self._reader, self._conn
        self._worker = self._reader = self._conn = None
        self._epoch += 1  # whatever still arrives is stale
        if worker is None:
            return
        try:
            conn.send(("quit",))
        except (OSError, ValueError):
            pass
        worker.join(0.3 if hasattr(worker, "terminate") else 10)
        if hasattr(worker, "terminate") and worker.is_alive():
            worker.terminate()
            worker.join(2)
        reader.join(2)
        try:
            conn.close()
        except OSError:
            pass

    def _read(self, conn, epoch: int) -> None:
        """Reader thread: every message goes to the GUI thread through one queued signal."""
        try:
            while True:
                self._message.emit(epoch, conn.recv())
        except (EOFError, OSError):
            pass
        except RuntimeError:
            return  # the QObject is gone; the application is closing
        try:
            self._message.emit(epoch, None)
        except RuntimeError:
            pass

    def _send(self, message) -> None:
        self.start()
        try:
            self._conn.send(message)
        except (OSError, ValueError):
            pass  # it has just died; the reader reports it

    # ── requests ─────────────────────────────────

    @property
    def generation(self) -> int:
        return self._generation

    def submit(self, project: Project) -> int:
        """New settings. Returns the generation its answers will carry."""
        self._generation += 1
        self._project = project
        self._bad_sheets.clear()
        self._send(("job", self._generation, project))
        return self._generation

    def forget(self) -> None:
        """No document any more; ignore whatever is still on its way."""
        self._generation += 1
        self._project = None

    def want(self, requests: List[Request]) -> None:
        wanted = [r for r in requests if r.index not in self._bad_sheets]
        if self._project is not None:
            self._send(("want", self._generation, self._received, wanted))

    def export(self, project: Project, path: str) -> None:
        self._exporting = True
        self._send(("export", project, path))

    def print_sides(self, project: Project, scale: float, sides: List[int]) -> None:
        """Every one of *sides* as a picture. Ask for the next with ``next_side``."""
        self._exporting = self._printing = True
        self._send(("print", project, scale, sides))

    def next_side(self) -> None:
        self._send(("next_side",))

    def cancel_export(self) -> None:
        if self._exporting:
            self._send(("cancel_export",))

    @property
    def is_exporting(self) -> bool:
        return self._exporting

    # ── answers ──────────────────────────────────

    def _on_message(self, epoch: int, message) -> None:
        if epoch != self._epoch:
            return
        if message is None:
            self._on_crash()
            return
        kind, *rest = message
        if kind == "image":
            self._received += 1
            self._drawing = None
            self.image.emit(*rest)
        elif kind == "drawing":
            self._drawing = rest[1]
        elif kind == "sheet_failed":
            self._drawing = None
            self.sheet_failed.emit(*rest)
        elif kind == "plan":
            self.planned.emit(*rest)
        elif kind == "failed":
            self.failed.emit(*rest)
        elif kind == "findings":
            self.findings.emit(*rest)
        elif kind == "export_progress":
            self.export_progress.emit(*rest)
        elif kind == "export_done":
            self._exporting = False
            self.export_done.emit(*rest)
        elif kind == "export_failed":
            self._exporting = False
            self.export_failed.emit(*rest)
        elif kind == "print_side":
            self.print_side.emit(*rest)
        elif kind == "print_done":
            self._exporting = self._printing = False
            self.print_done.emit(*rest)

    def _on_crash(self) -> None:
        """The process is gone without being asked to go: MuPDF crashed on something."""
        culprit, self._drawing = self._drawing, None
        _LOG.error("The preview process stopped unexpectedly (sheet %s)", culprit)
        self._worker = self._reader = self._conn = None
        now = time.monotonic()
        self._crashes = [t for t in self._crashes if now - t < 60] + [now]

        if self._exporting:
            was_printing, self._exporting, self._printing = self._printing, False, False
            (self.print_done if was_printing else self.export_failed).emit(
                tr("This PDF stopped the export unexpectedly. It is probably damaged: try "
                   "opening it in a PDF reader and printing it to a new PDF."), False)
        if self._project is None:
            return
        if len(self._crashes) > _MAX_CRASHES_PER_MINUTE:
            self.failed.emit(
                self._generation,
                tr("This PDF cannot be read. It is probably damaged: try opening it in a PDF "
                   "reader and printing it to a new PDF."), None)
            return
        if culprit is not None:
            self._bad_sheets.add(culprit)
            self.sheet_failed.emit(self._generation, culprit, tr("This sheet could not be drawn"))
        self._send(("job", self._generation, self._project))


def _serve_on_thread(conn) -> None:
    from laydown.engine.service import PreviewService
    try:
        PreviewService(conn).run()
    finally:
        conn.close()
