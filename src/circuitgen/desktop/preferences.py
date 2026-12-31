"""Desktop-only preferences persisted alongside the recent circuits list.

Preferences shared with the CLI and terminal interface live in
:class:`~circuitgen.tui.services.config.AppConfig` and are stored in
``config.json`` by ``ConfigService``. Settings that only affect the desktop
window are kept here, in the same ``desktop.ini`` file as the recent list,
inside the CircuitGen configuration directory.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings

from circuitgen.tui.services.config import ConfigService

APPEARANCE_KEY = "appearanceTheme"


@dataclass
class DesktopPreferences:
    """Preferences that only affect the desktop application."""

    dark_theme: bool = True


class DesktopPreferencesStore:
    """Load and save :class:`DesktopPreferences` in ``desktop.ini``."""

    def __init__(self, directory: Path | None = None) -> None:
        directory = directory if directory is not None else ConfigService.get_config_dir()
        self.settings = QSettings(str(directory / "desktop.ini"), QSettings.Format.IniFormat)

    def load(self) -> DesktopPreferences:
        """Return saved preferences, falling back to defaults when unset or invalid."""
        appearance = self.settings.value(APPEARANCE_KEY, "", type=str)
        if appearance in ("dark", "light"):
            return DesktopPreferences(dark_theme=appearance == "dark")
        if self.settings.contains("darkTheme"):
            # Theme choice saved by the desktop workspace before the
            # settings window existed.
            return DesktopPreferences(
                dark_theme=self.settings.value("darkTheme", True, type=bool)
            )
        # A missing key and any corrupt or hand-edited value resolve to
        # the default dark theme rather than failing startup.
        return DesktopPreferences(dark_theme=True)

    def save(self, preferences: DesktopPreferences) -> None:
        self.settings.setValue(APPEARANCE_KEY, "dark" if preferences.dark_theme else "light")
        self.settings.setValue("darkTheme", preferences.dark_theme)
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("Could not save desktop preferences.")

    def reset(self) -> DesktopPreferences:
        """Restore and persist the default desktop preferences."""
        preferences = DesktopPreferences()
        self.save(preferences)
        return preferences
