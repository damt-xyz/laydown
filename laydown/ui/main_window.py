"""
Main application window — two columns: sheet canvas on the left, settings on the right.

The settings column is not built here. It is rendered from ``ui/schema.SCHEMA`` by
``ui/panel.py``, so adding a setting means adding a schema entry, and a control that
the engine doesn't honour fails the test suite rather than the operator's job.

Nothing in this file touches a PDF. Reading, checking, drawing and writing all happen in
the preview service (``engine/service.py``); the window sends it the current project and
shows what comes back.
"""

import logging
import os
import pathlib
import re
import subprocess
import sys
from typing import Dict, List, Optional, Sequence

from PyQt6.QtCore import QFileSystemWatcher, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QAction, QActionGroup, QDesktopServices, QDragEnterEvent, QDropEvent, QFont, QIcon,
    QKeySequence,
)
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QMainWindow, QMenu, QMessageBox, QProgressDialog, QPushButton, QSizePolicy, QStackedWidget,
    QStatusBar, QToolButton, QVBoxLayout, QWidget,
)

from laydown.engine.data_model import LayoutType, NUP_AS_MANY_AS_FIT, NUP_CUSTOM, Project
from laydown.engine.impose import is_same_file
from laydown.engine.preflight import Finding, Severity, preflight
from laydown.engine.service import PlanInfo
from laydown.engine.source import PasswordNeeded, SUPPORTED_EXTENSIONS, is_supported
from laydown.engine.utils import Unit
from laydown.i18n import LANGUAGES, number, tr, trn
from laydown.ui import dialogs, theme as t
from laydown.ui.components import QuietScrollArea
from laydown.ui.files_panel import FilesPanel
from laydown.ui.icons import lucide
from laydown.ui.item_list import marks_editor, steps_editor
from laydown.ui.language import (
    KEY as LANGUAGE_KEY, chosen_language, families, use_language,
)
from laydown.ui.panel import SchemaTab, ValueStore
from laydown.ui.presets import dumps, load_preset, loads, save_preset
from laydown.ui.preview_panel import SheetCanvas
from laydown.ui.schema import SCHEMA, defaults
from laydown.ui.settings import app_settings, data_dir, presets_dir, read_bool, read_list
from laydown.ui.shop import DailyLimit, job_name, open_shop
from laydown.ui.templates import TEMPLATES, preset_path, saved_presets
from laydown.ui.tour import Tour
from laydown.ui.unlimited import LimitLine, UnlimitedDialog
from laydown.ui.welcome import StartPage

_LOG = logging.getLogger(__name__)

_APP_TITLE = "Laydown"
_MAX_RECENT = 12
_ICON_SZ = 20
_TAB_SZ = 20

_TOOL_BTN_STYLE = (
    f"QToolButton {{ padding: 4px; border-radius: {t.RADIUS_SM}px;"
    f"               border: 1px solid transparent; background: transparent; }}"
    f"QToolButton:hover {{ background: {t.HOVER_WASH}; }}"
    f"QToolButton:checked {{ background: {t.SELECTED_WASH}; }}"
    f"QToolButton[keyboardFocus=\"true\"] {{ border-color: {t.ACCENT}; }}"
)



def _file_filter() -> str:
    return (f"{tr('PDFs and images')} ({' '.join('*' + e for e in SUPPORTED_EXTENSIONS)});;"
            f"{tr('All files')} (*)")

#: A program saving over the open file does it in several steps. Wait for the last one.
_RELOAD_AFTER_MS = 500
_RELOAD_TRIES = 6


# ── icons — the Lucide set (see laydown/ui/icons.py) ─

# Order matches the four settings tabs: Source, Layout, Sheet, Marks.
_TAB_ICON_NAMES = ("tab_source", "tab_layout", "tab_sheet", "tab_marks")


def _tool_btn(icon, tooltip, checkable=False, checked=False):
    b = QToolButton()
    b.setIcon(icon)
    b.setToolTip(tooltip)
    b.setAccessibleName(tooltip)
    b.setCheckable(checkable)
    b.setChecked(checked)
    b.setIconSize(QSize(_ICON_SZ, _ICON_SZ))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setStyleSheet(_TOOL_BTN_STYLE)
    return b


def _vsep(h=20):
    f = QFrame()
    f.setFixedSize(1, h)
    f.setStyleSheet(f"background: {t.BORDER};")
    return f


def app_icon() -> QIcon:
    """The application / window icon, assembled from the packaged PNGs.

    An empty QIcon here is exactly what leaves the Windows taskbar button blank, so
    this must never silently return nothing. We try every plausible asset root — a
    source checkout, and a PyInstaller *onedir* bundle where the data lives under
    ``sys._MEIPASS`` (the ``_internal`` folder) or, on some layouts, beside the exe —
    and fall back to the multi-resolution ``.ico`` if the PNGs can't be found.
    """
    roots = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(pathlib.Path(meipass) / "assets" / "icons")
        exe_dir = pathlib.Path(sys.executable).resolve().parent
        roots.append(exe_dir / "assets" / "icons")
        roots.append(exe_dir / "_internal" / "assets" / "icons")
    roots.append(
        pathlib.Path(__file__).resolve().parent.parent.parent / "assets" / "icons")

    icon = QIcon()
    for base in roots:
        for size in (16, 24, 32, 48, 64, 128, 256):
            p = base / f"icon_{size}x{size}.png"
            if p.exists():
                icon.addFile(str(p), QSize(size, size))
        if not icon.isNull():
            return icon

    # Last resort: the multi-size Windows .ico, wherever it can be found.
    for base in roots:
        ico = base / "laydown.ico"
        if ico.exists():
            icon.addFile(str(ico))
            break
    return icon


def _natural(path: str):
    """Sort key that puts page2 before page10."""
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", os.path.basename(path))]


# ── main window ──────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # Dress the whole application, not just this window: dialogs and any widget a
        # QSS rule doesn't reach need the dark palette too, or they fall back to the
        # platform's light one.
        app = QApplication.instance()
        if app is not None and not getattr(app, "_laydown_dressed", False):
            t.apply(app)
            app._laydown_dressed = True
        self.setWindowIcon(app_icon())
        self.setMinimumSize(960, 620)
        self.resize(1440, 900)
        self.setAcceptDrops(True)

        self._files: List[str] = []
        self._passwords: Dict[str, str] = {}
        self._plan: Optional[PlanInfo] = None
        self._findings: List[Finding] = []
        self._recent: List[str] = []
        self._progress: Optional[QProgressDialog] = None
        self._tour: Optional[Tour] = None
        self._before_tour: Optional[tuple] = None
        self._settings = app_settings()
        shop = open_shop(int(self.winId()), self)
        self._limit = DailyLimit(shop, parent=self) if shop else None
        if self._limit:
            self._limit.changed.connect(self._show_limit)

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_file_changed)
        self._reload = QTimer(self)
        self._reload.setSingleShot(True)
        self._reload.setInterval(_RELOAD_AFTER_MS)
        self._reload.timeout.connect(self._on_reload_due)
        self._reload_tries = 0

        self._store = ValueStore(self)
        self._store.set_unit(self._saved_unit())
        self._store.changed.connect(self._on_values_changed)

        self._recent = [f for f in read_list(self._settings, "recent_files")
                        if os.path.isfile(f)]
        self._build_menubar()
        self._build_main_area()
        self._update_title()
        self._restore_view()
        self._on_values_changed()

    @property
    def _source_path(self) -> str:
        """The first open file, or nothing."""
        return self._files[0] if self._files else ""

    # ── title ────────────────────────────────────

    def _update_title(self):
        if not self._files:
            self.setWindowTitle(_APP_TITLE)
            return
        name = os.path.basename(self._files[0])
        if len(self._files) > 1:
            name = tr("{name} and {count} more", name=name, count=len(self._files) - 1)
        self.setWindowTitle(f"{_APP_TITLE} — {name}")

    # ── menus ────────────────────────────────────

    def _build_menubar(self):
        bar = self.menuBar()

        def mi(name):  # a menu-sized Lucide icon
            return lucide(name, 16)

        def act(menu, icon, text, slot, shortcut=None, enabled=True):
            action = QAction(mi(icon), text, self, enabled=enabled)
            action.triggered.connect(lambda _=False: slot())
            if shortcut:
                keys = shortcut if isinstance(shortcut, (list, tuple)) else [shortcut]
                action.setShortcuts([QKeySequence(k) for k in keys])
            menu.addAction(action)
            return action

        file_menu = bar.addMenu(tr("&File"))
        self._act_open = act(file_menu, "open", tr("&Open…"), self._on_open, "Ctrl+O")
        self._act_add = act(file_menu, "add_file", tr("&Add Files…"), self._on_add_files,
                            "Ctrl+Shift+O", enabled=False)
        self._recent_menu = file_menu.addMenu(mi("recent"), tr("Open &Recent"))
        self._recent_menu.setToolTipsVisible(True)
        self._act_reload = act(file_menu, "reload", tr("Re&load"), self.reload, "F5", enabled=False)
        self._act_close = act(file_menu, "close", tr("&Close File"), self._on_close_pdf,
                              ["Ctrl+W", "Ctrl+F4"], enabled=False)
        file_menu.addSeparator()
        self._act_generate = act(file_menu, "generate", tr("&Generate PDF…"), self._on_export,
                                 "Ctrl+G", enabled=False)
        self._act_print = act(file_menu, "printer", tr("&Print…"), self._on_print, "Ctrl+P",
                              enabled=False)
        file_menu.addSeparator()
        act(file_menu, "quit", tr("&Quit"), self.close, "Ctrl+Q")

        edit_menu = bar.addMenu(tr("&Edit"))
        self._act_undo = act(edit_menu, "undo", tr("&Undo"), self._undo, "Ctrl+Z", enabled=False)
        self._act_redo = act(edit_menu, "redo", tr("&Redo"), self._redo,
                             ["Ctrl+Y", "Ctrl+Shift+Z"], enabled=False)
        edit_menu.addSeparator()
        act(edit_menu, "reset", tr("Reset &All Settings"), self._on_reset_all)

        self._presets_menu = bar.addMenu(tr("&Presets"))
        self._presets_menu.setToolTipsVisible(True)
        self._presets_menu.aboutToShow.connect(self._fill_presets_menu)
        self._fill_presets_menu()

        view_menu = bar.addMenu(tr("&View"))
        act(view_menu, "zoom_in", tr("Zoom &In"), lambda: self._canvas.zoom_in(),
            ["Ctrl++", "Ctrl+="])
        act(view_menu, "zoom_out", tr("Zoom &Out"), lambda: self._canvas.zoom_out(), "Ctrl+-")
        act(view_menu, "fit_width", tr("Fit &Width"), lambda: self._canvas.fit_width(), "Ctrl+0")
        act(view_menu, "fit_page", tr("Fit Whole &Sheet"), lambda: self._canvas.fit_page(), "Ctrl+9")
        act(view_menu, "actual_size", tr("&Actual Size"), lambda: self._canvas.actual_size(),
            "Ctrl+1")
        view_menu.addSeparator()
        units_menu = view_menu.addMenu(mi("tab_sheet"), tr("&Units"))
        unit_group = QActionGroup(self)
        unit_group.setExclusive(True)
        self._unit_actions = {}
        names = {Unit.MM: tr("Millimetres"), Unit.CM: tr("Centimetres"),
                 Unit.INCH: tr("Inches"), Unit.POINT: tr("Points")}
        for unit in Unit:
            action = QAction(f"{names[unit]} ({unit.value})", self, checkable=True,
                             checked=(unit is self._store.unit))
            action.triggered.connect(lambda _, u=unit: self._on_unit_changed(u))
            unit_group.addAction(action)
            units_menu.addAction(action)
            self._unit_actions[unit] = action
        self._build_language_menu(view_menu)
        view_menu.addSeparator()

        self._act_nums = QAction(tr("Show Page &Numbers"), self, checkable=True, checked=True,
                                 shortcut="Alt+1")
        self._act_frames = QAction(tr("Show Cut &Lines"), self, checkable=True, checked=True,
                                   shortcut="Alt+2")
        self._act_tops = QAction(tr("Show Page &Tops"), self, checkable=True, checked=False,
                                 shortcut="Alt+3")
        self._act_previews = QAction(tr("Show Page Con&tent"), self, checkable=True, checked=True,
                                     shortcut="Alt+4")
        for action in (self._act_nums, self._act_frames, self._act_tops, self._act_previews):
            action.toggled.connect(self._on_view_toggle)
            view_menu.addAction(action)

        help_menu = bar.addMenu(tr("&Help"))
        act(help_menu, "guide", tr("&Tour of the App"), self.start_tour)
        act(help_menu, "sample", tr("Open the &Sample"), self.open_sample)
        act(help_menu, "tutorials", tr("Tutorials and &Reference"), self._on_tutorials, "F1")
        act(help_menu, "preflight", tr("&Preflight…"), self._show_preflight_details, "F7")
        help_menu.addSeparator()
        if self._limit is not None:
            act(help_menu, "infinity", tr("Laydown &Unlimited…"), self._offer_unlimited)
        act(help_menu, "sysdir", tr("Open Program &Folder"), self._on_sysdir)
        act(help_menu, "about", tr("&About Laydown"), self._on_about)
        self._rebuild_recent()

    def _build_language_menu(self, menu: QMenu) -> None:
        # "Language" stays in it, so that whoever chose one they cannot read finds the way back.
        here = tr("Language")
        languages = menu.addMenu(
            lucide("globe", 16), here if here == "Language" else f"{here} (Language)")
        group = QActionGroup(self)
        saved = chosen_language()
        automatic = languages.addAction(tr("Same as the system"))
        automatic.setCheckable(True)
        automatic.setChecked(not saved)
        automatic.triggered.connect(lambda _=False: self.change_language(""))
        group.addAction(automatic)
        languages.addSeparator()
        for entry in LANGUAGES:
            action = languages.addAction(entry.name)
            font = QFont()
            font.setFamilies(families(entry.code))
            font.setPixelSize(t.TEXT_SM)
            action.setFont(font)
            action.setCheckable(True)
            action.setChecked(entry.code == saved)
            action.triggered.connect(lambda _=False, code=entry.code: self.change_language(code))
            group.addAction(action)

    # ── layout ───────────────────────────────────

    def _build_main_area(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._create_toolbar())
        column.addWidget(self._create_preflight_bar())

        self._canvas = SheetCanvas()
        self._canvas.unit = self._store.unit
        self._canvas.open_requested.connect(self._on_open)
        self._canvas.view_changed.connect(self._update_view_readout)
        self._canvas.plan_changed.connect(self._on_plan)
        self._canvas.findings_changed.connect(self._on_findings)
        self._canvas.load_failed.connect(self._on_load_failed)
        client = self._canvas.client
        client.export_progress.connect(self._on_export_progress)
        client.export_done.connect(self._on_export_done)
        client.export_failed.connect(self._on_export_failed)

        self._start_page = StartPage()
        self._start_page.open_requested.connect(self._on_open)
        self._start_page.sample_requested.connect(self.open_sample)
        self._start_page.recent_requested.connect(self.load_pdf)
        self._view = QStackedWidget()
        self._view.addWidget(self._start_page)
        self._view.addWidget(self._canvas)
        column.addWidget(self._view, 1)
        self._notice = dialogs.NoticeBar()
        column.addWidget(self._notice)
        root.addWidget(left, 1)

        self._settings_panel = self._create_settings_panel()
        root.addWidget(self._settings_panel)

        self._status = QStatusBar()
        self._status.setSizeGripEnabled(False)
        self.setStatusBar(self._status)
        self._start_page.set_recent(self._recent)
        self._update_summary()

    def _create_toolbar(self):
        bar = QFrame()
        bar.setFixedHeight(t.HEADER_H)
        bar.setObjectName("toolbar")
        bar.setStyleSheet(
            f"#toolbar {{ background: {t.RAISED}; border-bottom: 1px solid {t.BORDER}; }}")
        row = QHBoxLayout(bar)
        row.setContentsMargins(t.SPACE_4, 0, t.SPACE_4, 0)
        row.setSpacing(0)

        left = QHBoxLayout()
        left.setSpacing(2)
        self._column_group = QButtonGroup(self)
        self._column_group.setExclusive(True)
        for count, glyph, tip in ((1, "columns_1", tr("One sheet per row")),
                                  (2, "columns_2", tr("Two sheets per row")),
                                  (4, "columns_4", tr("Four sheets per row"))):
            button = _tool_btn(lucide(glyph, _ICON_SZ), tip, checkable=True, checked=(count == 2))
            self._column_group.addButton(button, count)
            left.addWidget(button)
        left.addStretch(1)
        self._column_group.idClicked.connect(lambda n: self._canvas.set_columns(n))
        row.addLayout(left, 1)

        self._position = QLabel("")
        self._position.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._position.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        row.addWidget(self._position)

        right = QHBoxLayout()
        right.setSpacing(2)
        right.addStretch(1)

        def add(glyph, tip, slot):
            button = _tool_btn(lucide(glyph, _ICON_SZ), tip)
            button.clicked.connect(slot)
            right.addWidget(button)

        add("zoom_out", tr("Zoom out") + " (Ctrl+-)", lambda: self._canvas.zoom_out())
        self._zoom_label = QLabel("")
        self._zoom_label.setFixedWidth(46)
        self._zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._zoom_label.setToolTip(tr("Size on screen, compared with the printed sheet"))
        self._zoom_label.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        right.addWidget(self._zoom_label)
        add("zoom_in", tr("Zoom in (Ctrl++, or Ctrl and the mouse wheel)"),
            lambda: self._canvas.zoom_in())
        right.addSpacing(t.SPACE_2)
        right.addWidget(_vsep())
        right.addSpacing(t.SPACE_2)
        add("fit_width", tr("Fit the width") + " (Ctrl+0)", lambda: self._canvas.fit_width())
        add("fit_page", tr("Fit the whole sheet") + " (Ctrl+9)", lambda: self._canvas.fit_page())
        add("actual_size", tr("Actual size") + " (Ctrl+1)", lambda: self._canvas.actual_size())
        row.addLayout(right, 1)
        self._toolbar = bar
        return bar

    def _create_preflight_bar(self):
        """
        A strip that says what's wrong while there's still time to fix it.

        0.2.0 only reported trouble by raising at export — "margins too large" arrived
        after the operator hit Generate, and subtler problems arrived at the guillotine.
        """
        self._preflight_bar = QFrame()
        self._preflight_bar.setObjectName("preflight")
        self._preflight_bar.setVisible(False)
        row = QHBoxLayout(self._preflight_bar)
        row.setContentsMargins(t.PANEL_PAD, t.SPACE_3, t.SPACE_4, t.SPACE_3)
        row.setSpacing(t.SPACE_3)
        self._preflight_icon = QLabel()
        self._preflight_icon.setFixedSize(18, 18)
        row.addWidget(self._preflight_icon)
        self._preflight_text = QLabel("")
        self._preflight_text.setTextFormat(Qt.TextFormat.PlainText)
        self._preflight_text.setWordWrap(True)
        row.addWidget(self._preflight_text, 1)
        self._preflight_more = QPushButton(tr("Details"))
        self._preflight_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self._preflight_more.clicked.connect(self._show_preflight_details)
        row.addWidget(self._preflight_more, 0)
        return self._preflight_bar

    # ── preflight ────────────────────────────────

    def _run_preflight(self):
        """Check the settings on their own. With a file open the service does it, and more."""
        try:
            findings = preflight(self.build_project())
        except Exception as exc:
            _LOG.exception("Preflight could not run: %s", exc)
            findings = [Finding(Severity.ERROR, tr("Preflight could not run: {problem}", problem=exc))]
        self._show_findings(findings)

    def _on_findings(self, findings: List[Finding], _complete: bool) -> None:
        self._show_findings(findings)

    def _show_findings(self, findings: List[Finding]) -> None:
        # The strip is for things that need doing something about. Notes are true but
        # not urgent; they stay in Details (Help > Preflight) rather than sitting on
        # screen forever and teaching the operator to tune the strip out.
        self._findings = list(findings)
        loud = [f for f in self._findings if f.severity is not Severity.NOTE]
        notes = len(self._findings) - len(loud)
        self._notes_label.setText(
            trn("{n} preflight note", "{n} preflight notes", notes)
            if notes and self._files else "")
        self._notes_label.setVisible(bool(notes and self._files))
        if not loud:
            self._preflight_bar.setVisible(False)
            return

        worst = loud[0]
        icon, colour = dialogs.SEVERITY_LOOK[worst.severity]
        self._preflight_bar.setStyleSheet(
            f"#preflight {{ background: {t.RAISED}; border-bottom: 1px solid {colour}; }}")
        self._preflight_icon.setPixmap(lucide(icon, 18, colour).pixmap(18, 18))
        self._preflight_text.setText(worst.message)
        extra = len(loud) - 1
        self._preflight_more.setText(tr("Details") + (f" (+{extra})" if extra else ""))
        self._preflight_more.setVisible(bool(worst.detail) or extra > 0)
        self._preflight_bar.setVisible(True)

    def _show_preflight_details(self):
        dialogs.PreflightDialog(self._findings, self).exec()

    # ── settings panel ───────────────────────────

    def _collection_for(self, control):
        """Supply the list editors for the two genuinely growable settings."""
        target = control.target
        editor = {"preprocessors": steps_editor, "marks": marks_editor}[target]()
        editor.set_unit(self._store.unit)
        self._store.unit_changed.connect(editor.set_unit)
        editor.changed.connect(lambda merge: self._store.set(
            target, editor.items(), merge=f"{target}.{merge}" if merge else ""))
        self._collections[target] = editor
        return editor

    def _create_settings_panel(self):
        panel = QFrame()
        panel.setObjectName("settings")
        panel.setFixedWidth(t.PANEL_W)
        panel.setStyleSheet(
            f"#settings {{ background: {t.SURFACE}; border-left: 1px solid {t.BORDER}; }}")
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        # Tab strip: four QToolButtons that share the panel width equally, each centring
        # its own icon above its name. QToolButtons are used rather than a QTabBar because
        # a QTabBar left-biases its icons.
        tab_header = QFrame()
        tab_header.setObjectName("tabheader")
        tab_header.setStyleSheet(
            f"#tabheader {{ background: {t.RAISED}; border-bottom: 1px solid {t.BORDER}; }}")
        tab_header.setFixedHeight(t.HEADER_H)
        header_row = QHBoxLayout(tab_header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(0)

        tab_btn_style = (
            f"QToolButton {{ background: transparent; border: none; color: {t.FG_MUTED};"
            f"               border-top: 2px solid transparent;"
            f"               border-bottom: 2px solid transparent;"
            f"               padding: 5px 0 4px 0; font-size: {t.TEXT_2XS}px; }}"
            f"QToolButton:hover:!checked {{ background: {t.HOVER_WASH}; }}"
            f"QToolButton:checked {{ border-bottom: 2px solid {t.ACCENT}; color: {t.FG}; }}"
            f"QToolButton[keyboardFocus=\"true\"] {{ background: {t.SELECTED_WASH}; }}"
        )
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._tab_buttons = []
        for index, tab in enumerate(SCHEMA):
            btn = QToolButton()
            btn.setIcon(lucide(_TAB_ICON_NAMES[index], _TAB_SZ, checked_color=t.FG))
            btn.setIconSize(QSize(_TAB_SZ, _TAB_SZ))
            btn.setText(tr(tab.name))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setCheckable(True)
            btn.setChecked(index == 0)
            btn.setToolTip(", ".join(tr(s.title) for s in tab.sections))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(tab_btn_style)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self._tab_group.addButton(btn, index)
            self._tab_buttons.append(btn)
            header_row.addWidget(btn, 1)   # equal stretch → equal quarter widths
        column.addWidget(tab_header)

        self._files_panel = FilesPanel()
        self._files_panel.add_requested.connect(
            lambda: self._on_add_files() if self._files else self._on_open())
        self._files_panel.changed.connect(self._on_files_edited)

        self._collections: dict = {}
        self._stack = QStackedWidget()
        self._tabs = []
        for index, tab in enumerate(SCHEMA):
            page = SchemaTab(tab, self._store, self._collection_for,
                             first=self._files_panel if index == 0 else None)
            self._tabs.append(page)
            area = QuietScrollArea()
            area.setWidget(page)
            self._stack.addWidget(area)
        column.addWidget(self._stack, 1)
        self._tab_group.idClicked.connect(self._stack.setCurrentIndex)

        column.addWidget(self._create_footer())
        return panel

    def _create_footer(self):
        """
        Sticky footer: what the job comes to, and the one action that delivers it.

        Toolcraft keeps final delivery actions pinned rather than in the toolbar, so
        the thing you came to do is always reachable without hunting.
        """
        footer = QFrame()
        footer.setObjectName("footer")
        footer.setStyleSheet(
            f"#footer {{ background: {t.RAISED}; border-top: 1px solid {t.BORDER}; }}")
        column = QVBoxLayout(footer)
        column.setContentsMargins(t.PANEL_PAD, t.SPACE_4, t.PANEL_PAD, t.PANEL_PAD)
        column.setSpacing(0)

        self._summary = QLabel("")
        self._summary.setStyleSheet(f"font-size: {t.TEXT_SM}px; font-weight: 600;")
        column.addWidget(self._summary)
        self._summary_detail = QLabel("")
        self._summary_detail.setWordWrap(True)
        self._summary_detail.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        column.addWidget(self._summary_detail)
        self._notes_label = QPushButton("")
        self._notes_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._notes_label.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; padding: 0; min-height: 18px;"
            f" color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px; text-align: left;"
            f" text-decoration: underline; }}"
            f"QPushButton:hover, QPushButton[keyboardFocus=\"true\"] {{ color: {t.FG}; }}")
        self._notes_label.clicked.connect(self._show_preflight_details)
        self._notes_label.hide()
        column.addWidget(self._notes_label)
        self._summary_gap = QWidget()
        self._summary_gap.setFixedHeight(t.SPACE_4)
        column.addWidget(self._summary_gap)

        self._generate = QPushButton("  " + tr("Generate PDF"))
        self._generate.setIcon(lucide("generate", 18, t.ACCENT_FG))
        self._generate.setProperty("accent", True)
        self._generate.setEnabled(False)
        self._generate.setMinimumHeight(36)
        self._generate.setCursor(Qt.CursorShape.PointingHandCursor)
        self._generate.clicked.connect(self._on_export)
        self._print_button = QPushButton()
        self._print_button.setIcon(lucide("printer", 18, t.FG))
        self._print_button.setIconSize(QSize(18, 18))
        self._print_button.setToolTip(tr("Print the sheets") + " (Ctrl+P)")
        self._print_button.setAccessibleName(tr("Print the sheets"))
        self._print_button.setFixedSize(44, 36)
        self._print_button.setEnabled(False)
        self._print_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._print_button.clicked.connect(self._on_print)
        actions = QHBoxLayout()
        actions.setSpacing(t.SPACE_3)
        actions.addWidget(self._generate, 1)
        actions.addWidget(self._print_button)
        column.addLayout(actions)
        self._limit_line = LimitLine()
        self._limit_line.wanted.connect(self._offer_unlimited)
        column.addWidget(self._limit_line)
        self._show_limit()
        return footer

    # ── the free version's limit (Microsoft Store only) ──

    def _show_limit(self) -> None:
        if hasattr(self, "_limit_line"):
            self._limit_line.show_limit(self._limit)

    def _offer_unlimited(self, used_up: bool = False) -> bool:
        """Show the prices. True once it is paid for."""
        if not UnlimitedDialog(self._limit, self, used_up).exec():
            return False
        self._notice.show_notice(tr("Thank you! Laydown is unlimited now."), icon="infinity",
                                 seconds=10)
        return True

    def _may_make(self) -> bool:
        """Whether this job can be made now. Offers a way if not."""
        if self._limit is None or self._is_sample() or self._limit.allows(job_name(self._files)):
            return True
        return self._offer_unlimited(used_up=True)

    def _is_sample(self) -> bool:
        return bool(self._files) and all(
            is_same_file(os.path.dirname(path), data_dir()) for path in self._files)

    # ── the product ──────────────────────────────

    def build_project(self) -> Project:
        project = self._store.to_project(self._source_path)
        project.extra_source_paths = self._files[1:]
        project.source_passwords = {
            path: self._passwords[path] for path in self._files if path in self._passwords}
        return project

    def _on_values_changed(self):
        values = self._store.values()
        # Every widget follows the store on every change, whoever made it. Resets used to
        # restore the value and leave the old number standing in the field.
        for tab in self._tabs:
            tab.sync_from_store(values)
            tab.refresh(values)
        for target, editor in self._collections.items():
            editor.set_items(values.get(target) or [])
        self._act_undo.setEnabled(self._store.can_undo())
        self._act_redo.setEnabled(self._store.can_redo())
        if self._files:
            self._canvas.update_project(self.build_project())
        else:
            self._run_preflight()

    def _undo(self):
        self._store.undo()

    def _redo(self):
        self._store.redo()

    def _on_plan(self, plan: Optional[PlanInfo]) -> None:
        self._plan = plan
        self._reload_tries = 0 if plan else self._reload_tries
        self._enable_making()
        self._update_summary()
        self._update_view_readout()

    def _enable_making(self) -> None:
        ready = self._plan is not None and not self._canvas.client.is_exporting
        for control in (self._generate, self._print_button, self._act_generate,
                        self._act_print):
            control.setEnabled(ready)

    def _update_summary(self) -> None:
        plan = self._plan
        for widget in (self._summary, self._summary_detail, self._summary_gap):
            widget.setVisible(plan is not None)
        if plan is None:
            return
        sheet = self._store.get("sheet.preset")
        count = (trn("{n} sheet", "{n} sheets", plan.sheets) if sheet == "Custom" else
                 trn("{n} {paper} sheet", "{n} {paper} sheets", plan.sheets, paper=tr(sheet)))
        self._summary.setText(tr("{sheets}, both sides", sheets=count)
                              if plan.sides > plan.sheets else count)
        size = (tr("actual size") if abs(plan.scale - 1) < 0.0005 else
                tr("{percent}% size", percent=number(plan.scale * 100, 1)))
        self._summary_detail.setText(
            trn("{n} page per side at {size}, {percent}% of the paper used",
                "{n} pages per side at {size}, {percent}% of the paper used",
                plan.per_side, size=size, percent=number(plan.coverage * 100)))

    def _update_view_readout(self) -> None:
        plan = self._canvas.plan
        if plan is None:
            self._position.setText("")
            self._zoom_label.setText("")
            return
        sheet, side = plan.labels[self._canvas.current_side()]
        self._position.setText(
            tr("Sheet {number} of {all}", number=number(sheet), all=number(plan.sheets))
            + (f"  ·  {tr(side, 'side of the sheet')}" if side else ""))
        self._zoom_label.setText(f"{self._canvas.get_zoom_percent()}%")

    # ── view ─────────────────────────────────────

    def _saved_unit(self) -> Unit:
        return Unit.__members__.get(str(self._settings.value("display_unit", "")), Unit.MM)

    def _on_unit_changed(self, unit):
        self._store.set_unit(unit)
        self._canvas.unit = unit
        self._settings.setValue("display_unit", unit.name)

    def _on_view_toggle(self, _=None):
        self._canvas.set_overlays(
            show_tops=self._act_tops.isChecked(),
            show_numbers=self._act_nums.isChecked(),
            show_frames=self._act_frames.isChecked(),
            show_previews=self._act_previews.isChecked(),
        )

    def _restore_view(self) -> None:
        """The window as it was left. Settings always start from the defaults."""
        geometry = self._settings.value("window_geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        for action, key in ((self._act_nums, "show_numbers"), (self._act_frames, "show_cuts"),
                            (self._act_tops, "show_tops")):
            action.setChecked(read_bool(self._settings, key, action.isChecked()))
        columns = int(self._settings.value("columns", 2) or 2)
        button = self._column_group.button(columns)
        if button:
            button.setChecked(True)
            self._canvas.set_columns(columns)

    def _save_view(self) -> None:
        self._settings.setValue("window_geometry", self.saveGeometry())
        self._settings.setValue("show_numbers", self._act_nums.isChecked())
        self._settings.setValue("show_cuts", self._act_frames.isChecked())
        self._settings.setValue("show_tops", self._act_tops.isChecked())
        self._settings.setValue("columns", self._column_group.checkedId())

    # ── files ────────────────────────────────────

    def _start_folder(self, key: str) -> str:
        folder = str(self._settings.value(key, "") or "")
        return folder if os.path.isdir(folder) else ""

    def _choose_files(self, title: str) -> List[str]:
        paths, _ = QFileDialog.getOpenFileNames(
            self, title, self._start_folder("open_folder"), _file_filter())
        if paths:
            self._settings.setValue("open_folder", os.path.dirname(paths[0]))
        return [os.path.normpath(p) for p in sorted(paths, key=_natural)]

    def _on_open(self):
        paths = self._choose_files(tr("Open"))
        if paths:
            self.open_files(paths)

    def _on_add_files(self):
        paths = self._choose_files(tr("Add files"))
        if paths:
            self.open_files(self._files + paths)

    def load_pdf(self, path: str):
        self.open_files([path])

    def open_files(self, paths: Sequence[str]) -> None:
        """Impose these files, in this order. Reading them happens in the background."""
        missing = [p for p in paths if not os.path.isfile(p)]
        if missing:
            self._status.showMessage(tr("File not found: {path}", path=missing[0]))
            if missing[0] in self._recent:
                self._recent.remove(missing[0])
                self._rebuild_recent()
            return
        if list(paths) != self._files:
            self._notice.hide()
        self._files = list(paths)
        self._passwords = {p: w for p, w in self._passwords.items() if p in self._files}
        self._watch()
        self._after_files_changed()
        if len(paths) == 1 and not is_same_file(os.path.dirname(paths[0]), data_dir()):
            self._add_recent(paths[0])      # the sample has a place of its own

    def _on_files_edited(self, paths: List[str]) -> None:
        if paths:
            self.open_files(paths)
        else:
            self._on_close_pdf()

    def _after_files_changed(self) -> None:
        has_files = bool(self._files)
        self._files_panel.set_paths(self._files)
        self._update_title()
        for action in (self._act_close, self._act_reload, self._act_add):
            action.setEnabled(has_files)
        self._view.setCurrentWidget(self._canvas if has_files else self._start_page)
        if has_files:
            self._status.clearMessage()
            self._on_values_changed()

    def _on_close_pdf(self):
        self._files = []
        self._passwords.clear()
        self._watch()
        self._canvas.clear_all()
        self._notice.hide()
        self._after_files_changed()
        self._run_preflight()

    def open_sample(self, layout: LayoutType = LayoutType.BOOKLET) -> None:
        """The built-in booklet, with the settings that show it off."""
        from laydown.sample import sample_in
        try:
            path = sample_in(data_dir())
        except Exception as exc:
            QMessageBox.critical(self, tr("Could not make the sample"), str(exc))
            return
        self._store.load({**defaults(), "preprocessors": [], "marks": [],
                          "layout.layout_type": layout, "source.bleed_mm": 3.0})
        self.open_files([path])
        self._tab_buttons[1].click()

    def _on_load_failed(self, message: str, problem) -> None:
        if isinstance(problem, PasswordNeeded) and problem.path in self._files:
            password = self._ask_password(problem.path, problem.wrong)
            if password:
                self._passwords[problem.path] = password
                self._on_values_changed()
                return
            self._passwords.pop(problem.path, None)
        elif self._reload_tries:
            # Caught while the other program was still writing. Look again shortly.
            self._reload_tries -= 1
            self._reload.start()
            return
        self._status.showMessage(message)

    def _ask_password(self, path: str, wrong: bool) -> Optional[str]:
        if self._is_offscreen():
            return None
        return dialogs.ask_password(self, path, wrong)

    # ── files changing on disk ───────────────────

    def _watch(self) -> None:
        watched = self._watcher.files()
        if watched:
            self._watcher.removePaths(watched)
        if self._files:
            self._watcher.addPaths(self._files)

    def _on_file_changed(self, _path: str) -> None:
        self._reload_tries = _RELOAD_TRIES
        self._reload.start()

    def _on_reload_due(self) -> None:
        if not self._files:
            return
        if not all(os.path.isfile(p) for p in self._files):
            if self._reload_tries:       # replaced by delete-and-rename; not there yet
                self._reload_tries -= 1
                self._reload.start()
            return
        self._watch()                    # a replaced file is a new file to the watcher
        self._canvas.update_project(self.build_project())
        self._status.showMessage(tr("The file changed on disk. Preview updated."), 6000)

    def reload(self) -> None:
        if self._files:
            self._watch()
            self._canvas.update_project(self.build_project())

    # ── drag and drop ────────────────────────────

    @staticmethod
    def _dropped(mime) -> List[str]:
        paths = [url.toLocalFile() for url in mime.urls()] if mime.hasUrls() else []
        return [os.path.normpath(p) for p in sorted(paths, key=_natural) if is_supported(p)]

    def dragEnterEvent(self, event: QDragEnterEvent):
        if self._dropped(event.mimeData()):
            event.acceptProposedAction()
            if self._files:
                self._status.showMessage(
                    tr("Drop to open. Hold Shift to add to the open file."))
        else:
            event.ignore()

    def dragLeaveEvent(self, _event):
        self._status.clearMessage()

    def dropEvent(self, event: QDropEvent):
        paths = self._dropped(event.mimeData())
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        adding = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        on_list = self._files_panel.isVisible() and self._files_panel.rect().contains(
            self._files_panel.mapFrom(self, event.position().toPoint()))
        self.open_files(self._files + paths if adding or on_list else paths)

    # ── recent ───────────────────────────────────

    def _add_recent(self, path: str):
        path = os.path.normpath(path)
        self._recent = [path] + [p for p in self._recent if not is_same_file(p, path)]
        del self._recent[_MAX_RECENT:]
        self._rebuild_recent()

    def _rebuild_recent(self):
        self._settings.setValue("recent_files", self._recent)
        self._recent_menu.clear()
        self._recent_menu.setEnabled(bool(self._recent))
        for path in self._recent:
            action = self._recent_menu.addAction(os.path.basename(path).replace("&", "&&"))
            action.setToolTip(path)
            action.triggered.connect(lambda _, p=path: self.load_pdf(p))
        if self._recent:
            self._recent_menu.addSeparator()
            self._recent_menu.addAction(tr("Clear This List"), self._clear_recent)
        if hasattr(self, "_start_page"):
            self._start_page.set_recent(self._recent)

    def _clear_recent(self):
        self._recent = []
        self._rebuild_recent()

    # ── presets ──────────────────────────────────

    def _fill_presets_menu(self) -> None:
        menu = self._presets_menu
        menu.clear()
        for template in TEMPLATES:
            action = menu.addAction(tr(template.name))
            action.setToolTip(tr(template.note))
            action.triggered.connect(
                lambda _, item=template: self._apply_values(item.values, tr(item.name)))
        saved = saved_presets()
        if saved:
            menu.addSection(tr("Yours"))
            for name, path in saved:
                action = menu.addAction(lucide("preset", 16), name.replace("&", "&&"))
                action.triggered.connect(lambda _, p=path: self.load_preset_file(p))
        menu.addSeparator()
        last = menu.addAction(lucide("recent", 16), tr("Settings of the Last PDF Made"))
        last.setEnabled(bool(self._settings.value("last_job", "")))
        last.triggered.connect(self._on_last_job)
        menu.addSeparator()
        save = menu.addAction(lucide("save_preset", 16), tr("&Save These Settings…"))
        save.setShortcut("Ctrl+S")
        save.triggered.connect(self._on_save_preset)
        menu.addAction(lucide("load_preset", 16), tr("Open a Preset &File…"), self._on_load_preset)
        menu.addAction(lucide("external", 16), tr("Save to a File…"), self._on_save_preset_as)
        if saved:
            menu.addAction(lucide("folder", 16), tr("Show Saved Presets"),
                           lambda: self._open_path(presets_dir()))

    def _apply_values(self, values: dict, name: str) -> None:
        self._store.load(values)
        self._status.showMessage(
            tr("{name}. Ctrl+Z brings the previous settings back.", name=name), 8000)

    def load_preset_file(self, path: str) -> bool:
        name = os.path.basename(path).removesuffix(".json").removesuffix(".laydown")
        try:
            self._apply_values(load_preset(path), name)
            return True
        except Exception as exc:
            QMessageBox.critical(self, tr("Could not load the preset"), str(exc))
            return False

    def _on_last_job(self) -> None:
        try:
            self._apply_values(loads(str(self._settings.value("last_job"))), tr("Last job"))
        except Exception as exc:
            QMessageBox.critical(self, tr("Could not load the last settings"), str(exc))

    def _on_save_preset(self):
        name, accepted = QInputDialog.getText(
            self, tr("Save these settings"), tr("Name for the preset:"))
        name = name.strip()
        if not accepted or not name:
            return
        path = preset_path(name)
        if os.path.exists(path) and QMessageBox.question(
                self, tr("Replace the preset?"),
                tr("There already is a preset called '{name}'. Replace it?", name=name)) != QMessageBox.StandardButton.Yes:
            return
        self._write_preset(path, name)

    def _on_save_preset_as(self):
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save the preset to a file"), "preset.laydown.json",
            tr("Laydown preset") + " (*.json)")
        if path:
            self._write_preset(path, os.path.basename(path))

    def _write_preset(self, path: str, name: str) -> None:
        try:
            save_preset(path, self._store.values())
            self._status.showMessage(
                tr("Saved '{name}'. Find it in the Presets menu.", name=name), 8000)
        except Exception as exc:
            QMessageBox.critical(self, tr("Could not save the preset"), str(exc))

    def _on_load_preset(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Open a preset"), "",
            f"{tr('Laydown preset')} (*.json);;{tr('All files')} (*)")
        if path:
            self.load_preset_file(path)

    def _on_reset_all(self):
        self._store.load({})

    # ── export ───────────────────────────────────

    @staticmethod
    def _is_offscreen() -> bool:
        app = QApplication.instance()
        return (app is not None and app.platformName() == "offscreen") or (
            os.environ.get("QT_QPA_PLATFORM") == "offscreen")

    def suggested_name(self) -> str:
        """A file name that says what was done: 'menu, booklet on A3.pdf'."""
        project = self.build_project()
        base = os.path.splitext(os.path.basename(self._source_path))[0]
        layout = project.layout
        kind = {
            LayoutType.BOOKLET: tr("booklet", "in a file name"),
            LayoutType.STEP_REPEAT: tr("step and repeat", "in a file name"),
            LayoutType.CUT_STACK: tr("cut and stack", "in a file name"),
        }.get(layout.layout_type)
        if kind is None:
            count = self._plan.per_side if self._plan and layout.nup in (
                NUP_AS_MANY_AS_FIT, NUP_CUSTOM) else layout.nup
            kind = tr("{count}-up", "in a file name", count=count)
        sheet = project.sheet.preset
        return f"{base}, {kind}{'' if sheet == 'Custom' else f', {sheet}'}.pdf"

    def _on_export(self):
        if not self._files or self._plan is None or not self._may_make():
            return
        folder = self._start_folder("export_folder") or os.path.dirname(self._source_path)
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Generate PDF"), os.path.join(folder, self.suggested_name()),
            tr("PDF files") + " (*.pdf)")
        if path:
            self._settings.setValue("export_folder", os.path.dirname(path))
            self.export_to(path)

    def export_to(self, path: str) -> bool:
        """Export the current project to *path* atomically.

        Returns False if the export cannot proceed (e.g. attempting to overwrite source).
        """
        if not self._files or self._canvas.client.is_exporting:
            return False
        if any(is_same_file(source, path) for source in self._files):
            self._status.showMessage(
                tr("Cannot overwrite the source PDF — choose a different output file"))
            return False

        self._notice.hide()
        self._progress = QProgressDialog(tr("Writing the PDF…"), tr("Cancel"), 0, 100, self)
        self._progress.setWindowTitle(tr("Generate PDF"))
        self._progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress.setMinimumDuration(400)   # most jobs are done before it would show
        self._progress.setAutoReset(False)
        self._progress.canceled.connect(self._canvas.client.cancel_export)
        self._canvas.client.export(self.build_project(), path)
        self._enable_making()
        return True

    def _on_export_progress(self, current, total):
        if self._progress is None:
            return
        self._progress.setValue(int(current / total * 100) if total else 0)
        self._progress.setLabelText(
            tr("Saving…") if current >= total else
            tr("Side {number} of {all}", number=number(current + 1), all=number(total)))

    def _close_progress(self):
        if self._progress is not None:
            progress, self._progress = self._progress, None
            progress.canceled.disconnect()
            progress.close()
            progress.deleteLater()
        self._enable_making()

    def _on_export_done(self, sides, path):
        self._close_progress()
        if self._limit is not None and not self._is_sample():
            self._limit.count(job_name(self._files))
        self._settings.setValue("last_job", dumps(self._store.values()))
        self._notice.show_notice(
            trn("Made {name}, {n} page.", "Made {name}, {n} pages.", sides,
                name=os.path.basename(path)),
            [(tr("Open"), lambda: self._open_path(path)),
             (tr("Show in folder"), lambda: self._show_in_folder(path))])

    def _on_export_failed(self, message, cancelled):
        self._close_progress()
        if cancelled:
            self._status.showMessage(tr("Cancelled. Nothing was written."), 6000)
        else:
            self._notice.show_notice(message, icon="error", colour=t.DESTRUCTIVE)

    # ── printing ─────────────────────────────────

    def _on_print(self) -> None:
        if not self._files or self._plan is None or self._canvas.client.is_exporting:
            return
        if not self._may_make():
            return
        from PyQt6.QtPrintSupport import QPrinter     # loads the printer drivers: only now

        from laydown.ui import printing

        plan, project = self._plan, self.build_project()
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(self.suggested_name().removesuffix(".pdf"))
        printing.set_up(printer, plan, project)
        if not printing.ask(printer, plan, self):
            return
        shrink = False
        if printing.too_small(printer, plan):
            shrink = QMessageBox.question(
                self, tr("Print"),
                tr("The paper in the printer is smaller than the sheet. Print everything "
                   "smaller, so that it fits?")) == QMessageBox.StandardButton.Yes
            if not shrink:
                return
        only = ""
        if plan.sides > plan.sheets and not printing.prints_both_sides(printer):
            only = self._ask_which_sides()
            if only is None:
                return
        self.print_on(printer, printing.chosen_sides(printer, plan, only), shrink)

    def _ask_which_sides(self) -> Optional[str]:
        """For a printer that cannot turn the paper over by itself. None is "cancel"."""
        box = QMessageBox(self)
        box.setWindowTitle(tr("Print"))
        box.setText(tr("This printer prints on one side at a time."))
        box.setInformativeText(tr(
            "Print the fronts first. Then put the sheets back into the printer, with the empty "
            "side to be printed next, choose Print again and print the backs. Try it with one "
            "sheet first."))
        fronts = box.addButton(tr("Print the fronts"), QMessageBox.ButtonRole.AcceptRole)
        backs = box.addButton(tr("Print the backs"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return {fronts: "Front", backs: "Back"}.get(box.clickedButton())

    def print_on(self, printer, sides: List[int], shrink: bool = False) -> None:
        from laydown.ui.printing import PrintRun

        if not sides or self._plan is None:
            return
        self._notice.hide()
        self._progress = QProgressDialog(tr("Printing…"), tr("Cancel"), 0, len(sides), self)
        self._progress.setWindowTitle(tr("Print"))
        self._progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress.setMinimumDuration(400)
        self._progress.setAutoReset(False)
        run = PrintRun(self._canvas.client, printer, self._plan, self.build_project(), sides,
                       shrink, self)
        self._progress.canceled.connect(run.cancel)
        run.progress.connect(self._on_print_progress)
        run.finished.connect(self._on_printed)
        run.finished.connect(run.deleteLater)
        self._enable_making()

    def _on_print_progress(self, done: int, total: int) -> None:
        if self._progress is not None:
            self._progress.setMaximum(total)
            self._progress.setValue(done)
            self._progress.setLabelText(
                tr("Side {number} of {all}", number=number(done), all=number(total)))

    def _on_printed(self, sides: int, problem: str, cancelled: bool) -> None:
        self._close_progress()
        if cancelled:
            self._status.showMessage(tr("Printing was cancelled."), 6000)
        elif problem or not sides:
            self._notice.show_notice(
                problem or tr("The printer did not accept the job."), icon="error",
                colour=t.DESTRUCTIVE)
        else:
            if self._limit is not None and not self._is_sample():
                self._limit.count(job_name(self._files))
            self._notice.show_notice(
                trn("Sent {n} side to the printer.", "Sent {n} sides to the printer.", sides),
                icon="printer", seconds=10)

    @staticmethod
    def _open_path(path: str) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _show_in_folder(self, path: str) -> None:
        if sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            self._open_path(os.path.dirname(path))

    # ── help ─────────────────────────────────────

    def start_tour(self, first_run: bool = False) -> None:
        if self._tour is not None:
            return
        self._tour = Tour(self, first_run)
        self._tour.finished.connect(self._on_tour_finished)
        self._tour.open_file.connect(self._on_open)
        self._tour.language_chosen.connect(self.change_language)

    def start_tour_job(self) -> None:
        """The sample with plain settings, over whatever is open; that is kept."""
        self._before_tour = (list(self._files), dict(self._passwords), self._store.snapshot(),
                             self._stack.currentIndex())
        self._notice.hide()
        self.open_sample(LayoutType.NUP)

    def _on_tour_finished(self, completed: bool) -> None:
        self._tour = None
        self._settings.setValue("tour_seen", True)
        before, self._before_tour = self._before_tour, None
        self._canvas.fit_width()
        if before is None or (completed and not before[0]):
            return                      # it never began, or there was nothing to go back to
        files, self._passwords, settings, tab = before
        self._store.restore(settings)
        self._tab_buttons[tab].click()
        if files:
            self.open_files(files)
        else:
            self._on_close_pdf()

    def start_tour_if_new(self) -> None:
        if not read_bool(self._settings, "tour_seen"):
            self.start_tour(first_run=True)

    # ── language ─────────────────────────────────

    def change_language(self, code: str) -> None:
        """
        Say everything again in another language, with the job as it is.

        The window is taken apart and built anew: hundreds of texts, and for some languages
        the whole layout the other way round. It takes a fraction of a second.
        """
        if self._canvas.client.is_exporting:
            return
        self._settings.setValue(LANGUAGE_KEY, code)
        use_language(QApplication.instance(), code)
        touring = self._tour is not None
        if touring:
            self._tour.finished.disconnect()
            self._tour.end(False)
            self._tour = None
        self._save_view()
        tab = self._stack.currentIndex()

        self._canvas.cleanup()
        self._plan = None
        old = self.takeCentralWidget()
        old.hide()
        old.deleteLater()
        self.menuBar().clear()
        for leftover in self.findChildren((QAction, QActionGroup)):
            if leftover.parent() is self:
                leftover.deleteLater()
        self._store.unit_changed.disconnect()

        self._build_menubar()
        self._build_main_area()
        self._update_title()
        self._restore_view()
        self._tab_buttons[tab].click()
        self._after_files_changed()
        self._on_values_changed()
        if touring:
            self.start_tour(first_run=not read_bool(self._settings, "tour_seen"))

    def _on_tutorials(self):
        dialogs.TutorialsDialog(self).exec()

    def _on_sysdir(self):
        self._open_path(os.path.dirname(os.path.abspath(sys.argv[0])))

    def _on_about(self):
        dialogs.show_about(self, app_icon())

    # ── coming to the front, going away ──────────

    def bring_to_front(self, paths: Sequence[str] = ()) -> None:
        """Another start of the app handed over to this window."""
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        supported = [os.path.normpath(p) for p in paths if is_supported(p)]
        if supported:
            self.open_files(supported)

    def closeEvent(self, event):
        self._save_view()
        self._settings.sync()
        self._reload.stop()
        self._canvas.cleanup()
        if self._limit is not None:
            self._limit.shop.close()
        super().closeEvent(event)
