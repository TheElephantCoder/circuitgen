"""Headless checks for the desktop settings window and persisted preferences."""
import json
import os

import pytest

from circuitgen.tui.services.config import AppConfig, ConfigService


@pytest.fixture(scope="module")
def application():
    if os.environ.get("CIRCUITGEN_REQUIRE_QT"):
        import PySide6.QtWidgets
    else:
        pytest.importorskip("PySide6.QtWidgets")
    from circuitgen.desktop.app import create_application

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("QT_QPA_PLATFORM", "offscreen")
        yield create_application([])


@pytest.fixture
def qt_app(application, monkeypatch, tmp_path):
    monkeypatch.setenv("CIRCUITGEN_CONFIG_DIR", str(tmp_path / "config"))
    ConfigService.reset_cache()
    yield application
    ConfigService.reset_cache()


def config_dir(tmp_path):
    return tmp_path / "config"


def test_desktop_preferences_round_trip_and_defaults(qt_app, tmp_path):
    from circuitgen.desktop.preferences import DesktopPreferences, DesktopPreferencesStore

    store = DesktopPreferencesStore(config_dir(tmp_path))
    assert store.load() == DesktopPreferences(dark_theme=True)

    store.save(DesktopPreferences(dark_theme=False))
    assert DesktopPreferencesStore(config_dir(tmp_path)).load().dark_theme is False
    assert "appearanceTheme=light" in (config_dir(tmp_path) / "desktop.ini").read_text()

    assert store.reset() == DesktopPreferences()
    assert DesktopPreferencesStore(config_dir(tmp_path)).load().dark_theme is True


def test_desktop_preferences_corrupt_value_falls_back_to_default(qt_app, tmp_path):
    from circuitgen.desktop.preferences import DesktopPreferencesStore

    directory = config_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "desktop.ini").write_text("[General]\nappearanceTheme=banana\n", encoding="utf-8")
    assert DesktopPreferencesStore(directory).load().dark_theme is True


def test_settings_dialog_saves_shared_and_desktop_preferences(qt_app, tmp_path):
    from circuitgen.desktop.preferences import DesktopPreferencesStore
    from circuitgen.desktop.settings import SettingsDialog

    ConfigService.save(AppConfig(
        default_provider="gemini", explicit_model="old-model", onboarding_status="completed",
    ))
    dialog = SettingsDialog()
    saved = []
    dialog.saved.connect(lambda config, preferences: saved.append((config, preferences)))
    try:
        assert dialog.provider.currentData() == "gemini"
        assert dialog.model.text() == "old-model"
        assert dialog.appearance.currentData() is True

        dialog.appearance.setCurrentIndex(1)  # Light
        dialog.provider.setCurrentIndex(dialog.provider.findData("openai"))
        dialog.model.setText("  test-model  ")
        dialog.retry_transient.setChecked(False)
        dialog.essential_clarifications.setChecked(False)
        dialog.request_timeout.setValue(45)
        dialog.default_output_dir.setText(str(tmp_path / "out"))
        dialog.output_format.setCurrentIndex(dialog.output_format.findData("png"))
        dialog.overwrite_confirmation.setChecked(False)
        dialog.auto_open.setChecked(True)
        dialog.save_netlist.setChecked(True)
        dialog.color_fields["background"].setText("white")
        dialog.color_fields["component_color"].setText("#123456")
        dialog.color_fields["wire_color"].setText("")
        dialog.show_component_ids.setChecked(False)
        dialog.interface_theme.setCurrentIndex(dialog.interface_theme.findData("none"))
        dialog.reduced_motion.setChecked(True)
        dialog.save_button.click()

        assert dialog.result() == dialog.DialogCode.Accepted
    finally:
        dialog.close()

    assert len(saved) == 1
    config = ConfigService.load(force_reload=True)
    assert config.default_provider == "openai"
    assert config.explicit_model == "test-model"
    assert config.onboarding_status == "completed"
    assert config.retry_transient is False
    assert config.essential_clarifications is False
    assert config.request_timeout == 45
    assert config.default_output_dir == str(tmp_path / "out")
    assert config.output_format == "png"
    assert config.overwrite_confirmation is False
    assert config.auto_open is True
    assert config.save_netlist is True
    assert config.background == "white"
    assert config.component_color == "#123456"
    assert config.wire_color is None
    assert config.show_component_ids is False
    assert config.terminal_colors == "none"
    assert config.reduced_motion is True
    assert DesktopPreferencesStore(config_dir(tmp_path)).load().dark_theme is False
    on_disk = json.loads((config_dir(tmp_path) / "config.json").read_text(encoding="utf-8"))
    assert on_disk["explicit_model"] == "test-model"


def test_settings_dialog_recovers_from_corrupt_config(qt_app, tmp_path):
    from circuitgen.desktop.settings import SettingsDialog

    directory = config_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "config.json").write_text("{broken", encoding="utf-8")

    dialog = SettingsDialog()
    try:
        assert dialog.config == AppConfig()
        assert "Corrupt configuration" in dialog.status.text()
        dialog.model.setText("recovered-model")
        dialog.save_button.click()
        assert dialog.result() == dialog.DialogCode.Accepted
    finally:
        dialog.close()
    assert ConfigService.load(force_reload=True).explicit_model == "recovered-model"


def test_settings_dialog_rejects_invalid_color(qt_app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from circuitgen.desktop.settings import SettingsDialog

    warnings = []
    monkeypatch.setattr(
        QMessageBox, "warning",
        lambda parent, title, text: warnings.append((title, text)),
    )
    dialog = SettingsDialog()
    dialog.show()
    try:
        dialog.color_fields["component_color"].setText("red")
        dialog.save_button.click()
        assert dialog.isVisible()
        assert warnings and "component_color" in warnings[0][1]
        assert not (config_dir(tmp_path) / "config.json").exists()
    finally:
        dialog.close()


def test_settings_dialog_reset_restores_defaults(qt_app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from circuitgen.desktop.preferences import DesktopPreferences, DesktopPreferencesStore
    from circuitgen.desktop.settings import SettingsDialog

    ConfigService.save(AppConfig(
        default_provider="gemini", explicit_model="test-model",
        onboarding_status="completed", request_timeout=45, output_format="png",
    ))
    DesktopPreferencesStore(config_dir(tmp_path)).save(DesktopPreferences(dark_theme=False))

    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", lambda *args: next(answers))
    dialog = SettingsDialog()
    try:
        dialog.reset_button.click()  # Declined: nothing changes.
        assert ConfigService.load(force_reload=True).explicit_model == "test-model"

        dialog.reset_button.click()  # Confirmed.
        assert dialog.status.text() == "Default settings restored."
        assert dialog.provider.currentData() == ""
        assert dialog.model.text() == ""
        assert dialog.appearance.currentData() is True
    finally:
        dialog.close()

    config = ConfigService.load(force_reload=True)
    assert config == AppConfig(onboarding_status="completed")
    assert DesktopPreferencesStore(config_dir(tmp_path)).load().dark_theme is True


def test_window_applies_saved_theme_and_settings_dialog(qt_app, tmp_path):
    from PySide6.QtGui import QPalette
    from circuitgen.desktop.preferences import DesktopPreferences, DesktopPreferencesStore
    from circuitgen.desktop.window import MainWindow

    DesktopPreferencesStore(config_dir(tmp_path)).save(DesktopPreferences(dark_theme=False))
    window = MainWindow()
    window.show()
    try:
        assert window.dark_theme is False
        assert qt_app.palette().color(QPalette.ColorRole.Window).name() == "#ffffff"
        assert window.theme_action.text() == "Switch to dark theme"

        window.settings_action.trigger()
        dialog = window.dialogs["Settings"]
        assert dialog.appearance.currentData() is False
        dialog.appearance.setCurrentIndex(0)  # Dark, applied on save.
        dialog.save_button.click()
        assert "Settings" not in window.dialogs
        assert window.dark_theme is True
        assert DesktopPreferencesStore(config_dir(tmp_path)).load().dark_theme is True

        window.theme_action.trigger()  # View toggle persists too.
        assert window.dark_theme is False
        assert DesktopPreferencesStore(config_dir(tmp_path)).load().dark_theme is False
    finally:
        from PySide6.QtCore import QCoreApplication, QEvent

        window._set_dark_theme(True)
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_window_render_uses_saved_schematic_style(qt_app, tmp_path, monkeypatch):
    from pathlib import Path
    from circuitgen.desktop.document import open_document
    from circuitgen.desktop.window import MainWindow

    ConfigService.save(AppConfig(background="white", show_component_ids=False))
    calls = []
    monkeypatch.setattr(
        "circuitgen.desktop.window.render",
        lambda netlist, style=None: calls.append(style) or "<svg/>",
    )
    window = MainWindow()
    try:
        example = Path(__file__).resolve().parents[1] / "examples" / "led.json"
        window.document = open_document(example)
        started = []
        monkeypatch.setattr(window.tasks, "start", lambda operation: started.append(operation) or True)
        window._render_current()
        assert started[0]() == "<svg/>"
        assert calls[0].background == "white"
        assert calls[0].show_component_ids is False
    finally:
        from PySide6.QtCore import QCoreApplication, QEvent

        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
