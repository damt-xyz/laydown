"""Pytest fixtures. The bench-harness machinery itself lives in tests/helpers.py."""

import os
import tempfile

# Before anything can build a MainWindow: the tests must never read or write the
# settings of the person running them (on Windows that is their real registry).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LAYDOWN_SETTINGS_FILE"] = os.path.join(
    tempfile.mkdtemp(prefix="laydown-tests-"), "settings.ini")

import time

import pytest

from tests.helpers import make_source_pdf


@pytest.fixture
def source_pdf(tmp_path):
    """Factory: build a source PDF in a temp dir with any shape the test needs."""
    def _make(name: str = "src.pdf", **kw) -> str:
        return make_source_pdf(str(tmp_path / name), **kw)
    return _make


@pytest.fixture
def out_path(tmp_path):
    """Factory: a path for an output PDF inside the test's temp dir."""
    def _p(name: str = "out.pdf") -> str:
        return str(tmp_path / name)
    return _p


# ── the window and its preview service ───────────────


@pytest.fixture(scope="session", autouse=True)
def qapp_():
    """
    The one QApplication, there before the first test and until after the last. Anything that
    makes its own (a test file, the self-check that test_cli runs) takes it down when it is
    done, and under a second one PyQt no longer hears that Qt has destroyed something: it
    hands out dead objects, and a test far away crashes now and then.
    """
    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication, QMainWindow
    app = QApplication([])
    yield app
    window = QMainWindow()
    bar = window.menuBar()
    sip.delete(window)
    assert QApplication.instance() is app and sip.isdeleted(bar), "there was a second QApplication"


@pytest.fixture
def app(qapp_):
    return qapp_


@pytest.fixture
def wait_for(qapp_):
    """wait_for(condition, what): run the event loop until it holds, or fail saying what."""
    def _wait(condition, what="it", timeout=30.0):
        deadline = time.monotonic() + timeout
        while not condition():
            assert time.monotonic() < deadline, f"timed out waiting for {what}"
            qapp_.processEvents()
            time.sleep(0.002)
        return True
    return _wait


@pytest.fixture
def window(qapp_):
    """A real main window, shown offscreen, its preview process stopped afterwards."""
    from PyQt6 import sip
    from laydown.ui.main_window import MainWindow
    win = MainWindow()
    win.show()
    yield win
    win.close()
    sip.delete(win)


@pytest.fixture
def canvas(qapp_):
    """A sheet canvas on its own."""
    from PyQt6 import sip
    from laydown.ui.preview_panel import SheetCanvas
    made = SheetCanvas()
    made.resize(1000, 700)
    made.show()
    yield made
    made.cleanup()
    sip.delete(made)


def settled(canvas) -> bool:
    """Every sheet on screen drawn, from the current settings, at the current zoom."""
    return (canvas.plan is not None and not canvas._submit.isActive()
            and canvas._generation == canvas.client.generation
            and not canvas._requests())
