"""
Tests for UI error paths (LD-UI-2):
1) Preflight exception produces a visible error finding instead of silent [].
2) Opening an encrypted/password-protected PDF gives a clear message without raising.
3) Export to the source path is refused (source stays byte-identical), and export
   is atomic with no leftover temp files on success or failure.
4) Loading a preset that omits a key resets that key to its schema default.
"""

import os
import pathlib
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
from PyQt6.QtWidgets import QApplication, QFileDialog

from laydown.engine.preflight import Severity
from laydown.ui.main_window import MainWindow
from laydown.ui.panel import ValueStore
from laydown.ui.presets import load_preset, save_preset
from tests.helpers import make_source_pdf


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class TestPreflightErrors:
    def test_preflight_crash_becomes_visible_finding(self, window, monkeypatch):
        def bad_preflight(*args, **kwargs):
            raise RuntimeError("preflight calculation failure")

        monkeypatch.setattr("laydown.ui.main_window.preflight", bad_preflight)
        window._run_preflight()

        assert len(window._findings) == 1
        finding = window._findings[0]
        assert finding.severity is Severity.ERROR
        assert "preflight calculation failure" in finding.message
        assert window._preflight_bar.isVisible()
        assert "preflight could not run" in window._preflight_text.text().lower()

    def test_a_broken_pdf_says_so(self, window, wait_for, tmp_path):
        path = tmp_path / "broken.pdf"
        path.write_bytes(b"this is not a PDF")
        window.load_pdf(str(path))
        wait_for(lambda: window._canvas._message, "the message")
        wait_for(window._preflight_bar.isVisible, "the line above the preview")
        assert not window._generate.isEnabled()

    def test_a_file_that_is_gone_is_dropped_from_recent(self, window):
        window._recent = [r"C:\\nowhere\\gone.pdf"]
        window.load_pdf(window._recent[0])
        assert window._recent == [] and window._files == []


@pytest.fixture
def locked(tmp_path):
    path = str(tmp_path / "locked.pdf")
    with fitz.open(make_source_pdf(str(tmp_path / "plain.pdf"), n_pages=4)) as doc:
        doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="open", owner_pw="boss")
    return path


class TestEncryptedPdf:
    def test_without_a_password_it_says_why(self, window, wait_for, locked):
        window.load_pdf(locked)
        wait_for(lambda: window._canvas._message, "the message")
        assert "password" in window._canvas._message.lower()
        wait_for(lambda: window._preflight_bar.isVisible(), "the strip")
        assert "password" in window._preflight_text.text().lower()
        assert not window._generate.isEnabled()

    def test_it_asks_and_asks_again_after_a_wrong_one(
            self, window, wait_for, locked, monkeypatch):
        answers, asked = iter(["nope", "open"]), []

        def ask(path, wrong):
            asked.append(wrong)
            return next(answers)

        monkeypatch.setattr(window, "_ask_password", ask)
        window.load_pdf(locked)
        wait_for(lambda: window._plan is not None, "the unlocked file")
        assert asked == [False, True]
        assert window._plan.source_pages == 4

    def test_the_password_never_reaches_a_preset(self, window, wait_for, locked, monkeypatch):
        from laydown.ui.presets import dumps
        monkeypatch.setattr(window, "_ask_password", lambda path, wrong: "open")
        window.load_pdf(locked)
        wait_for(lambda: window._plan is not None, "the unlocked file")
        assert '"open"' not in dumps(window._store.values())
        assert "locked.pdf" not in dumps(window._store.values())


class TestExportSafety:
    @pytest.fixture
    def loaded(self, window, wait_for, tmp_path):
        src = str(tmp_path / "source.pdf")
        make_source_pdf(src, n_pages=4)
        window.load_pdf(src)
        wait_for(lambda: window._plan is not None, "the file")
        return window

    def test_export_to_source_path_is_refused_and_source_unmodified(
            self, loaded, tmp_path, monkeypatch):
        src = str(tmp_path / "source.pdf")
        before = pathlib.Path(src).read_bytes()
        assert loaded.export_to(src) is False
        assert "cannot overwrite" in loaded.statusBar().currentMessage().lower()
        assert loaded.export_to(str(tmp_path / "." / "source.pdf")) is False
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a, **kw: (src, "PDF Files (*.pdf)"))
        loaded._on_export()
        assert pathlib.Path(src).read_bytes() == before

    def test_an_added_file_is_a_source_too(self, loaded, wait_for, tmp_path):
        second = make_source_pdf(str(tmp_path / "second.pdf"), n_pages=1)
        loaded.open_files(loaded._files + [second])
        assert loaded.export_to(second) is False

    def test_export_writes_the_file_and_nothing_else(self, loaded, wait_for, tmp_path):
        out = tmp_path / "out"
        out.mkdir()
        assert loaded.export_to(str(out / "imposed.pdf")) is True
        wait_for(lambda: not loaded._canvas.client.is_exporting, "the export")
        with fitz.open(str(out / "imposed.pdf")) as doc:
            assert len(doc) == 2
        assert [f.name for f in out.iterdir()] == ["imposed.pdf"]
        assert loaded._notice.isVisible() and "imposed.pdf" in loaded._notice.text()

    def test_a_failed_export_leaves_the_old_file_alone(self, loaded, wait_for, tmp_path):
        out = tmp_path / "out"
        out.mkdir()
        target = out / "keep.pdf"
        target.write_bytes(b"the previous version")
        loaded._store.set("sheet.margin_top_mm", 400.0)
        loaded.export_to(str(target))
        wait_for(lambda: not loaded._canvas.client.is_exporting, "the export to fail")
        assert target.read_bytes() == b"the previous version"
        assert [f.name for f in out.iterdir()] == ["keep.pdf"]
        assert loaded._notice.isVisible()

    @pytest.mark.skipif(os.name != "nt", reason="only Windows locks open files")
    def test_a_file_open_elsewhere_is_explained(self, loaded, wait_for, tmp_path):
        import ctypes
        target = tmp_path / "open.pdf"
        target.write_bytes(b"x")
        # Opened the way Acrobat does: nobody else may write or replace it.
        handle = ctypes.windll.kernel32.CreateFileW(
            str(target), 0x80000000, 1, None, 3, 0, None)
        try:
            loaded.export_to(str(target))
            wait_for(lambda: not loaded._canvas.client.is_exporting, "the export to fail")
            assert "open in another program" in loaded._notice.text()
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)


class TestPresetDefaults:
    def test_preset_omitting_key_resets_to_schema_default(self, app):
        store = ValueStore()
        # Schema default for layout.nup is 2
        assert store.get("layout.nup") == 2

        store.set("layout.nup", 4)
        store.set("sheet.preset", "A4")
        assert store.get("layout.nup") == 4
        assert store.get("sheet.preset") == "A4"

        # Load a preset that specifies sheet.preset but omits layout.nup
        store.load({"sheet.preset": "A2"})
        assert store.get("sheet.preset") == "A2"
        assert store.get("layout.nup") == 2, "omitted layout.nup should reset to default 2"

    def test_roundtrip_partial_preset_file(self, app, tmp_path):
        store = ValueStore()
        store.set("layout.nup", 4)
        assert store.get("layout.nup") == 4

        # Save a preset that only has sheet.preset
        preset_file = str(tmp_path / "preset.json")
        save_preset(preset_file, {"sheet.preset": "A2"})

        store.load(load_preset(preset_file))
        assert store.get("sheet.preset") == "A2"
        assert store.get("layout.nup") == 2
