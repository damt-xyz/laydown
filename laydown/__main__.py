"""Laydown entry point.  Run with: python -m laydown"""

import argparse
import multiprocessing
import os
import sys

from laydown import __version__

os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.fonts.warning=false")

_CLI_COMMANDS = ("impose", "batch", "preflight", "templates", "settings")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="laydown",
        description="Laydown — PDF imposition for commercial printing.",
    )
    p.add_argument("files", nargs="*", metavar="FILE", help="PDFs or images to open")
    p.add_argument(
        "--new-window", action="store_true",
        help="start a second window even if Laydown is already running",
    )
    p.add_argument(
        "--smoke", action="store_true",
        help="run a headless end-to-end self-check and exit (0 = healthy, 1 = broken)",
    )
    p.add_argument("--version", action="version", version=f"Laydown {__version__}")
    return p


def _claim_windows_taskbar_identity() -> None:
    """Give the *unpackaged* Windows build (portable ZIP / loose exe) its own taskbar
    identity so Windows groups its windows under one button and draws our window icon
    on it.

    Two traps this avoids:

    * The identity must NOT equal the MSIX package identity (``LaydownTeam.Laydown``).
      When it did, a user who also had the MSIX/Store build installed got a *blank*
      taskbar button for the portable: Windows resolved the taskbar icon through that
      installed package — which the portable isn't running inside — and found nothing.
    * A packaged (MSIX) run already gets its identity from the package. Overriding it
      would break the Store app's identity, so we only set one when NOT inside a package.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        # GetCurrentPackageFullName returns APPMODEL_ERROR_NO_PACKAGE (15700) when the
        # process is running unpackaged; anything else means we're inside an MSIX.
        length = wintypes.UINT(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        if rc == 15700:  # unpackaged -> claim a distinct identity of our own
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "DanielMevit.Laydown")
    except Exception:
        # A taskbar identity is a nicety; never crash startup over it. Without it the
        # taskbar simply falls back to the exe's own embedded icon, which is fine.
        pass


def run_gui(files=(), new_window: bool = False) -> int:
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    from laydown.ui.language import use_language
    from laydown.ui.single_instance import InstanceServer, hand_over

    _claim_windows_taskbar_identity()

    app = QApplication(sys.argv)
    app.setApplicationName("Laydown")
    app.setApplicationVersion(__version__)
    use_language(app)
    # Before anything slow: a second start should be over in a blink.
    if not new_window and hand_over(list(files)):
        return 0

    from laydown.ui.main_window import MainWindow, app_icon

    app.setWindowIcon(app_icon())
    win = MainWindow()
    if not new_window:
        server = InstanceServer(app)
        server.activated.connect(win.bring_to_front)
    win.show()
    # The preview process takes a moment to start. Let it, while the user finds the file.
    QTimer.singleShot(0, win._canvas.client.start)
    if files:
        win.open_files([os.path.abspath(f) for f in files])
    else:
        QTimer.singleShot(250, win.start_tour_if_new)
    code = app.exec()
    _take_down(win)
    return code


def _take_down(window) -> None:
    """
    Destroy the window while the application still exists.

    Left to Python, the two go in whatever order their references run out, and a widget
    that outlives its QApplication crashes the process on the way out.
    """
    from PyQt6 import sip

    window.close()
    if not sip.isdeleted(window):
        sip.delete(window)


def run_smoke() -> int:
    """
    Headless end-to-end check: build a sample PDF, impose it, read the result back,
    then construct the real window offscreen and drive it through a load.

    Exists so the whole stack is verifiable without eyes — in CI, in a frozen build,
    or from WSL where the GUI can't run (see docs/ai/GOTCHAS.md).
    """
    import tempfile
    import time
    import traceback

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    done = []

    try:
        import fitz

        from laydown.engine.data_model import (
            Project, LayoutSettings, LayoutType, SheetSettings, Orientation,
            MarkItem, MarkType,
        )
        from laydown.engine.impose import impose
        from laydown.engine.utils import mm_to_pt

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            # A self-check must not touch the user's own settings or recent files.
            os.environ["LAYDOWN_SETTINGS_FILE"] = os.path.join(tmp, "settings.ini")

            # 1. a sample source, built rather than bundled so nothing can go stale
            src = os.path.join(tmp, "sample.pdf")
            doc = fitz.open()
            for i in range(1, 5):
                page = doc.new_page(width=mm_to_pt(210), height=mm_to_pt(297))
                page.insert_text((72, 96), f"Laydown smoke page {i}", fontsize=18)
                page.draw_rect(page.rect + (20, 20, -20, -20), color=(0.3, 0.3, 0.3), width=0.8)
            doc.save(src)
            doc.close()
            done.append("built a 4-page A4 sample")

            # 2. impose it the way the app would
            project = Project(source_pdf_path=src)
            project.sheet = SheetSettings(preset="A3", orientation=Orientation.LANDSCAPE)
            project.layout = LayoutSettings(layout_type=LayoutType.NUP, nup=2)
            project.marks = [
                MarkItem(mark_type=MarkType.CROP_MARKS),
                MarkItem(mark_type=MarkType.TEXT_LABEL),
            ]
            out = os.path.join(tmp, "imposed.pdf")
            sheets = impose(project, out)
            done.append(f"imposed 2-up on A3 -> {sheets} sheet(s)")

            # 3. read the output back
            result = fitz.open(out)
            if len(result) != 2:
                raise AssertionError(f"expected 2 sheets, got {len(result)}")
            width = result[0].rect.width
            if abs(width - mm_to_pt(420)) > 1.0:
                raise AssertionError(f"expected an A3-landscape sheet, got width {width:.1f}pt")
            words = {w[4] for w in result[0].get_text("words")}
            if "Laydown" not in words:
                raise AssertionError("imposed sheet carries none of the source text")
            result.close()
            done.append("verified sheet count, sheet size and placed content")

            # 3b. every language is there and can be read
            from laydown.i18n import LANGUAGES, set_language, tr
            for entry in LANGUAGES:
                if set_language(entry.code) != entry.code:
                    raise AssertionError(f"no translation for {entry.english}")
                if entry.code != "en" and tr("Files") == tr("Add files"):
                    raise AssertionError(f"the {entry.english} translation is empty")
            set_language("en")
            done.append(f"read {len(LANGUAGES)} languages")

            # 4. the real window, offscreen
            from PyQt6.QtWidgets import QApplication

            from laydown.ui.main_window import MainWindow

            app = QApplication.instance() or QApplication([])
            win = MainWindow()
            win.show()
            from laydown.ui.hero import page_pictures
            from laydown.ui.shop import edition
            if not page_pictures():
                raise AssertionError("the pictures of the start page are missing")
            if (edition() == "store") != (win._limit is not None):
                raise AssertionError(f"edition '{edition()}' without its shop, or with one")
            done.append(f"edition: {edition()}")
            win.load_pdf(src)
            built = win.build_project()
            if os.path.normpath(built.source_pdf_path) != os.path.normpath(src):
                raise AssertionError("main window did not take the loaded PDF")

            # 5. the preview process: start it, get a picture back, export through it.
            # In a packaged build this is the part that breaks without anyone noticing.
            def wait_for(ready, what):
                deadline = time.monotonic() + 60
                while not ready():
                    if time.monotonic() > deadline:
                        raise AssertionError(f"timed out waiting for {what}")
                    app.processEvents()
                    time.sleep(0.005)

            canvas = win._canvas
            wait_for(lambda: canvas._pictures, "the first preview picture")
            if canvas.plan.sides != 2:
                raise AssertionError(f"expected 2 sides in the preview, got {canvas.plan.sides}")
            done.append("built the main window offscreen and previewed a PDF"
                        + (" in its own process" if hasattr(canvas.client._worker, "pid") else ""))
            exported = os.path.join(tmp, "from the window.pdf")
            win.export_to(exported)
            wait_for(lambda: not canvas.client.is_exporting, "the export")
            with fitz.open(exported) as check:
                if len(check) != 2:
                    raise AssertionError(f"expected 2 exported sides, got {len(check)}")
            done.append("exported from the window")
            _take_down(win)

    except Exception:
        traceback.print_exc()
        for step in done:
            print(f"  ok   {step}")
        print("SMOKE FAIL", file=sys.stderr)
        return 1

    for step in done:
        print(f"  ok   {step}")
    print(f"SMOKE OK — Laydown {__version__}")
    return 0


def main(argv=None) -> int:
    # The preview runs in a child process. In a packaged build the child is this same
    # program started again; this line is where it turns into the child and never returns.
    multiprocessing.freeze_support()

    effective_argv = sys.argv[1:] if argv is None else list(argv)
    if effective_argv and effective_argv[0] in _CLI_COMMANDS:
        from laydown.cli import main as cli_main
        return cli_main(effective_argv)

    args = _build_parser().parse_args(argv)
    if args.smoke:
        return run_smoke()
    return run_gui(args.files, args.new_window)


if __name__ == "__main__":
    sys.exit(main())
