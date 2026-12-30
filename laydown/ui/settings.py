"""
Where the app remembers things between runs — one door to QSettings.

``QSettings("Laydown", "Laydown")`` always means the user's real settings (the registry
on Windows), so the test suite used to fill the owner's Recent Files menu with
temporary PDFs. ``LAYDOWN_SETTINGS_FILE`` points the app at a private .ini instead;
the tests and ``--smoke`` set it, and it also gives a portable copy its own settings.
"""

import os

from PyQt6.QtCore import QSettings, QStandardPaths

ENV_VAR = "LAYDOWN_SETTINGS_FILE"


def app_settings() -> QSettings:
    """The application's settings store. Never construct QSettings anywhere else."""
    override = os.environ.get(ENV_VAR)
    if override:
        return QSettings(override, QSettings.Format.IniFormat)
    return QSettings("Laydown", "Laydown")


def read_bool(settings: QSettings, key: str, default: bool = False) -> bool:
    """A stored flag. Ini files hand back 'true'/'false' strings, the registry ints."""
    value = settings.value(key, default)
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def read_list(settings: QSettings, key: str) -> list:
    """A stored list of strings. A one-item list comes back as a bare string."""
    value = settings.value(key, [])
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    return [str(v) for v in value]


def data_dir() -> str:
    """Folder for the user's own files: saved presets and the sample booklet."""
    override = os.environ.get(ENV_VAR)
    if override:
        folder = os.path.join(os.path.dirname(os.path.abspath(override)), "data")
    else:
        base = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.GenericDataLocation)
        folder = os.path.join(base or os.path.expanduser("~"), "Laydown")
    os.makedirs(folder, exist_ok=True)
    return folder


def presets_dir() -> str:
    folder = os.path.join(data_dir(), "presets")
    os.makedirs(folder, exist_ok=True)
    return folder
