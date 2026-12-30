"""
The preview service: every PDF operation the window needs, in a process of its own.

MuPDF holds Python's interpreter lock while it works, so rendering a heavy page inside
the application froze the window for as long as the page took, thread or no thread, and
a file that crashed MuPDF took the application with it. Here neither can happen: the
window sends messages down a pipe and paints whatever comes back.

The service is told what is *wanted now*. It does one small thing at a time — plan the
job, draw one sheet, check the document — and looks at the pipe in between, so a newer
request always overtakes an older one. Drawing one sheet goes through the same
:class:`~laydown.engine.impose.Job` export uses: the preview is the output.

To the service::

    ("job", generation, project)            the settings changed
    ("want", generation, acked, requests)   draw these, most urgent first; replaces the
                                            previous list. *acked* = images received.
    ("export", project, path)               write the whole job
    ("cancel_export",)
    ("quit",)

From the service: ("plan" | "failed" | "drawing" | "image" | "sheet_failed" |
"findings", generation, ...), and ("export_progress" | "export_done" |
"export_failed", ...).

No Qt here: this file runs in the child process, which should start fast and stay small.
"""

import os
import sys
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import fitz

from laydown.engine.data_model import Project
from laydown.engine.impose import Job, PlacedPage, write_atomically
from laydown.engine.inspection import PageInk, inspect_page
from laydown.engine.preflight import (
    Finding, Severity, locked_finding, preflight, step_finding,
)
from laydown.engine.source import PasswordNeeded, Prepared, open_source, prepare_document, prepare_key
from laydown.i18n import set_language, tr

#: Sheets kept ready to be drawn again at another zoom.
_KEEP_SHEETS = 8
#: How long the background inspection may run before looking at the pipe again.
_INSPECT_SLICE_S = 0.03


@dataclass(frozen=True)
class Request:
    """One picture: a side of the job at a scale, or just a *clip* of it (points)."""
    index: int
    scale: float  # pixels per point
    clip: Optional[Tuple[float, float, float, float]] = None


@dataclass(frozen=True)
class PlanInfo:
    """What the window needs to know about a job before any of it is drawn."""
    sides: int
    sheets: int
    width: float            # points
    height: float
    labels: Tuple[Tuple[int, str], ...]   # (sheet number, "", "Front" or "Back") per side
    source_pages: int       # after the preprocessors
    used_pages: int
    per_side: int           # pages on a full side
    scale: float            # of the first page
    coverage: float         # share of the paper that ends up in finished pages, 0-1


@dataclass(frozen=True)
class SheetImage:
    """A drawn side. ``samples`` is tightly packed RGB."""
    request: Request
    width: int
    height: int
    stride: int
    samples: bytes = field(repr=False)
    placed: Tuple[PlacedPage, ...] = ()


def describe(job: Job) -> PlanInfo:
    fullest = max(range(len(job)), key=lambda i: len(job.plan[i].placements))
    placed = [p for *_, p in job.place(fullest)]
    area = sum(p.trim.width * p.trim.height for p in placed)
    return PlanInfo(
        sides=len(job), sheets=job.plan[-1].total,
        width=job.sheet_w, height=job.sheet_h,
        labels=tuple((s.number, s.side) for s in job.plan),
        source_pages=len(job.prepared), used_pages=len(job.page_indices),
        per_side=len(placed), scale=placed[0].scale if placed else 1.0,
        coverage=min(1.0, area / (job.sheet_w * job.sheet_h)),
    )


class _Cancelled(Exception):
    pass


class PreviewService:
    def __init__(self, conn):
        self._conn = conn
        self._generation = 0
        self._project: Optional[Project] = None   # waiting to be planned
        self._job: Optional[Job] = None
        self._prepared: Optional[Prepared] = None
        self._prepared_key = None
        self._wants: List[Request] = []
        self._sent = 0                            # images sent, ever
        self._in_pipe: deque = deque()            # (ordinal, generation, request)
        self._drawn: OrderedDict = OrderedDict()  # index -> (doc, display list, placed)
        self._check_due = False
        self._ink: List[PageInk] = []             # inspected so far, of _prepared
        self._ink_reported = False
        self._export: Optional[Tuple[Project, str]] = None
        self._cancel_export = False
        self._print: Optional[Tuple[Project, float, List[int]]] = None
        self._next_side = False
        self._running = True

    # ── the loop ─────────────────────────────────

    def run(self) -> None:
        try:
            while self._running:
                if self._has_work():
                    while self._conn.poll():
                        self._handle(self._conn.recv())
                else:
                    self._handle(self._conn.recv())
                    continue
                if self._running:
                    self._step()
        except (EOFError, OSError):
            pass  # the window is gone
        finally:
            self._forget_document()

    def _has_work(self) -> bool:
        return bool(self._export or self._print or self._project or self._wants or self._check_due
                    or self._inspecting())

    def _inspecting(self) -> bool:
        return self._job is not None and self._prepared is not None and not self._ink_reported

    def _handle(self, message) -> None:
        kind = message[0]
        if kind == "job":
            _, self._generation, self._project = message
            self._wants = []
            self._check_due = False
        elif kind == "want":
            _, generation, acked, requests = message
            if generation != self._generation:
                return
            while self._in_pipe and self._in_pipe[0][0] <= acked:
                self._in_pipe.popleft()
            # Pictures already on their way were still missing when the list was written.
            coming = {r for _, g, r in self._in_pipe if g == generation}
            self._wants = [r for r in requests if r not in coming]
        elif kind == "export":
            self._export = message[1:]
            self._cancel_export = False
        elif kind == "print":
            self._print = message[1:]
            self._cancel_export = False
        elif kind == "next_side":
            self._next_side = True
        elif kind == "cancel_export":
            self._cancel_export = True
        elif kind == "quit":
            self._running = False

    def _step(self) -> None:
        """One unit of work, the most urgent first."""
        if self._export:
            self._run_export()
        elif self._print:
            self._run_print()
        elif self._project is not None:
            self._plan()
        elif self._wants and self._job is not None:
            self._draw(self._wants.pop(0))
        elif self._wants:
            self._wants = []
        elif self._check_due:
            self._check()
        else:
            self._inspect_some()

    # ── the work ─────────────────────────────────

    def _forget_document(self) -> None:
        self._forget_sheets()
        self._job = None
        if self._prepared is not None:
            self._prepared.close()
        self._prepared, self._prepared_key = None, None
        self._ink, self._ink_reported = [], False

    def _forget_sheets(self) -> None:
        for doc, _, _ in self._drawn.values():
            doc.close()
        self._drawn.clear()

    def _prepare(self, project: Project) -> Prepared:
        key = prepare_key(project)
        if self._prepared is None or key != self._prepared_key:
            self._forget_document()
            self._prepared = prepare_document(project, open_source(project))
            self._prepared_key = key
        return self._prepared

    def _plan(self) -> None:
        project, self._project = self._project, None
        generation = self._generation
        self._forget_sheets()
        self._job = None
        try:
            self._job = Job(project, self._prepare(project))
            self._conn.send(("plan", generation, describe(self._job)))
            self._check_due = True
        except PasswordNeeded as exc:
            self._conn.send(("failed", generation, str(exc), exc))
            self._conn.send(("findings", generation, [locked_finding()], True))
        except Exception as exc:
            # Say what is wrong with the settings as preflight does; only a document that
            # could not even be prepared needs the raw reason.
            try:
                findings = preflight(project, prepared=self._prepared)
                if not any(f.severity is Severity.ERROR for f in findings):
                    findings.insert(0, step_finding(exc) if isinstance(exc, ValueError)
                                    else Finding(Severity.ERROR, str(exc)))
            except Exception:
                findings = [Finding(Severity.ERROR, str(exc))]
            self._conn.send(("failed", generation, str(exc), None))
            self._conn.send(("findings", generation, findings, True))

    def _sheet(self, index: int):
        """The side's drawing instructions, remembered so zooming need not impose again."""
        if index in self._drawn:
            self._drawn.move_to_end(index)
            return self._drawn[index]
        doc = fitz.open()
        try:
            placed = tuple(self._job.draw_sheet(index, doc))
            entry = (doc, doc[0].get_displaylist(annots=0), placed)
        except Exception:
            doc.close()
            raise
        self._drawn[index] = entry
        while len(self._drawn) > _KEEP_SHEETS:
            self._drawn.popitem(last=False)[1][0].close()
        return entry

    def _draw(self, request: Request) -> None:
        generation = self._generation
        if not 0 <= request.index < len(self._job):
            return
        # Said first, so that if this sheet kills the process the window knows which.
        self._conn.send(("drawing", generation, request.index))
        try:
            _, display_list, placed = self._sheet(request.index)
            clip = fitz.Rect(request.clip) if request.clip else None
            pix = display_list.get_pixmap(
                matrix=fitz.Matrix(request.scale, request.scale),
                colorspace=fitz.csRGB, alpha=0, clip=clip)
            image = SheetImage(
                request, pix.width, pix.height, pix.stride, pix.samples, placed)
        except Exception as exc:
            self._conn.send(("sheet_failed", generation, request.index, str(exc)))
            return
        self._sent += 1
        self._in_pipe.append((self._sent, generation, request))
        self._conn.send(("image", generation, image))

    def _check(self) -> None:
        self._check_due = False
        findings = preflight(
            self._job.project, prepared=self._prepared,
            inspected=self._ink if self._ink_reported else None)
        self._conn.send(("findings", self._generation, findings, self._ink_reported))

    def _inspect_some(self) -> None:
        deadline = time.monotonic() + _INSPECT_SLICE_S
        total = len(self._prepared)
        while len(self._ink) < total:
            self._ink.append(inspect_page(self._prepared.doc, len(self._ink)))
            if time.monotonic() > deadline:
                return
        self._ink_reported = True
        self._check_due = True

    def _run_export(self) -> None:
        (project, path), self._export = self._export, None

        def progress(done: int, total: int) -> None:
            while self._conn.poll():
                self._handle(self._conn.recv())
            if self._cancel_export or not self._running:
                raise _Cancelled()
            self._conn.send(("export_progress", done, total))

        try:
            job = Job(project, self._prepare(project))
            sides = write_atomically(job, path, progress).sheets
            self._conn.send(("export_done", sides, path))
        except _Cancelled:
            self._conn.send(("export_failed", "", True))
        except Exception as exc:
            self._conn.send(("export_failed", explain(exc, path), False))
        self._after_another_job()

    def _run_print(self) -> None:
        """
        Every side as a picture, one at a time: the next is drawn once the printer has
        taken the last. A single one can be 150 MB.
        """
        (project, scale, sides), self._print = self._print, None
        try:
            job = Job(project, self._prepare(project))
            for index in sides:
                with fitz.open() as doc:
                    job.draw_sheet(index, doc)
                    pix = doc[0].get_pixmap(
                        matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=0)
                self._next_side = False
                self._conn.send(("print_side", pix.width, pix.height, pix.stride, pix.samples))
                del pix
                while not self._next_side and not self._cancel_export and self._running:
                    self._handle(self._conn.recv())
                if self._cancel_export or not self._running:
                    raise _Cancelled()
            self._conn.send(("print_done", "", False))
        except _Cancelled:
            self._conn.send(("print_done", "", True))
        except Exception as exc:
            self._conn.send(("print_done", str(exc), False))
        self._after_another_job()

    def _after_another_job(self) -> None:
        # Preparing may have replaced the document the current job was drawn from.
        if self._job is not None and self._job.prepared is not self._prepared:
            self._forget_sheets()
            self._project, self._job = self._job.project, None


def explain(exc: Exception, path: str) -> str:
    """A write error in words that say what to do about it."""
    if isinstance(exc, PermissionError):
        return tr("'{name}' could not be written. It may be open in another "
                  "program — close it there, or choose another name.",
                  name=os.path.basename(path))
    return str(exc)


def serve(conn, language: str = "en") -> None:
    """Entry point of the child process, which words its findings in *language*."""
    set_language(language)
    if sys.platform == "win32":
        try:
            # Yield to the window when the machine is busy. BELOW_NORMAL_PRIORITY_CLASS.
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(
                ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
        except Exception:
            pass
    try:
        import signal
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is the parent's business
    except (ValueError, OSError):
        pass
    fitz.TOOLS.mupdf_display_errors(False)
    PreviewService(conn).run()
