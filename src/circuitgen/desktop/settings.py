"""Desktop settings window for shared and desktop-only preferences.

Every control edits a real preference: shared settings are stored in
``config.json`` through ``ConfigService`` (the same file the CLI and terminal
interface read), while the desktop appearance is stored in ``desktop.ini``
through :class:`DesktopPreferencesStore`.
"""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from circuitgen import list_providers
from circuitgen._exports import FORMATS
from circuitgen.ai import PROVIDER_DISPLAY_NAMES
from circuitgen.export import SchematicStyle
from circuitgen.tui.services.config import AppConfig, ConfigService

from .iconography import lucide_icon
from .preferences import DesktopPreferences, DesktopPreferencesStore
from .theme import SPACE

# Labels match the terminal interface settings screens.
INTERFACE_THEMES = (
    ("pcb-green", "PCB Green"),
    ("midnight-blue", "Midnight Blue"),
    ("light", "Light"),
    ("monochrome", "Monochrome"),
    ("terminal", "Regular terminal"),
    ("none", "No color"),
)

_COLOR_FIELDS = (
    ("background", "Background"),
    ("component_color", "Component color"),
    ("wire_color", "Wire color"),
    ("text_color", "Text color"),
)

_CHECK_FIELDS = (
    "retry_transient", "essential_clarifications", "overwrite_confirmation",
    "auto_open", "save_netlist", "show_component_ids", "show_component_values",
    "reduced_motion",
)


def _format_label(name: str, extension: str) -> str:
    return f"{'KiCad' if name == 'kicad' else name.upper()} ({extension})"


class SettingsDialog(QDialog):
    """Edit, save, or reset CircuitGen preferences."""

    saved = Signal(object, object)

    def __init__(self, parent=None, *, store: DesktopPreferencesStore | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(560, 640)
        self.store = store if store is not None else DesktopPreferencesStore()
        self.config = ConfigService.load()
        self.preferences = self.store.load()

        self._build_controls()
        self._load_controls(self.config, self.preferences)

    # -- construction -----------------------------------------------------

    def _build_controls(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(3 * SPACE, 3 * SPACE, 3 * SPACE, 3 * SPACE)
        layout.setSpacing(2 * SPACE)

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setProperty("muted", True)
        if self.config.load_warning:
            self.status.setText(self.config.load_warning)
        self.status.setVisible(bool(self.config.load_warning))
        layout.addWidget(self.status)

        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        body = QWidget()
        sections = QVBoxLayout(body)
        sections.setContentsMargins(0, 0, SPACE, 0)
        sections.setSpacing(2 * SPACE)
        sections.addWidget(self._appearance_section())
        sections.addWidget(self._provider_section())
        sections.addWidget(self._generation_section())
        sections.addWidget(self._output_section())
        sections.addWidget(self._schematic_section())
        sections.addWidget(self._interface_section())
        sections.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        self.reset_button = QPushButton("Restore defaults")
        self.reset_button.setProperty("variant", "secondary")
        self.reset_button.clicked.connect(self._reset)
        buttons.addWidget(self.reset_button)
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setProperty("variant", "secondary")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.save_button = QPushButton("Save settings")
        self.save_button.setProperty("variant", "primary")
        self.save_button.setIcon(lucide_icon("settings", primary=True))
        self.save_button.clicked.connect(self._save)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

    def _section(self, title: str) -> tuple[QGroupBox, QFormLayout]:
        box = QGroupBox(title)
        form = QFormLayout(box)
        form.setContentsMargins(2 * SPACE, 2 * SPACE, 2 * SPACE, 2 * SPACE)
        form.setSpacing(SPACE)
        return box, form

    def _appearance_section(self) -> QGroupBox:
        box, form = self._section("Appearance")
        self.appearance = QComboBox()
        self.appearance.addItem("Dark", True)
        self.appearance.addItem("Light", False)
        form.addRow("Desktop theme", self.appearance)
        return box

    def _provider_section(self) -> QGroupBox:
        box, form = self._section("AI Providers")
        self.provider = QComboBox()
        self.provider.addItem("Not set", "")
        for provider in list_providers():
            self.provider.addItem(PROVIDER_DISPLAY_NAMES.get(provider, provider), provider)
        form.addRow("Provider", self.provider)
        self.model = QLineEdit()
        self.model.setPlaceholderText("Enter a model ID")
        form.addRow("Model", self.model)
        hint = QLabel(
            "Uses saved CLI credentials or the provider's API key environment variable. "
            "Shared with the CLI and terminal interface."
        )
        hint.setWordWrap(True)
        hint.setProperty("muted", True)
        form.addRow(hint)
        return box

    def _generation_section(self) -> QGroupBox:
        box, form = self._section("Generation")
        self.retry_transient = QCheckBox("Retry temporary failures once")
        form.addRow(self.retry_transient)
        self.essential_clarifications = QCheckBox("Ask when wiring is unclear")
        form.addRow(self.essential_clarifications)
        self.request_timeout = QSpinBox()
        self.request_timeout.setRange(1, 600)
        self.request_timeout.setSuffix(" seconds")
        form.addRow("Request timeout", self.request_timeout)
        return box

    def _output_section(self) -> QGroupBox:
        box, form = self._section("Output")
        self.default_output_dir = QLineEdit()
        browse = QPushButton("Browse…")
        browse.setProperty("variant", "secondary")
        browse.clicked.connect(self._browse_output_dir)
        row = QHBoxLayout()
        row.addWidget(self.default_output_dir, 1)
        row.addWidget(browse)
        form.addRow("Output directory", row)
        self.output_format = QComboBox()
        for target in FORMATS:
            if target.can_export:
                self.output_format.addItem(_format_label(target.name, target.extension), target.name)
        form.addRow("Default export format", self.output_format)
        self.overwrite_confirmation = QCheckBox("Confirm before replacing files")
        form.addRow(self.overwrite_confirmation)
        self.auto_open = QCheckBox("Open schematic after saving")
        form.addRow(self.auto_open)
        self.save_netlist = QCheckBox("Save JSON alongside schematic")
        form.addRow(self.save_netlist)
        return box

    def _schematic_section(self) -> QGroupBox:
        box, form = self._section("Schematic Preferences")
        self.color_fields: dict[str, QLineEdit] = {}
        for name, label in _COLOR_FIELDS:
            field = QLineEdit()
            field.setPlaceholderText(
                "transparent, white, black, or #RRGGBB" if name == "background"
                else "Default or #RRGGBB"
            )
            self.color_fields[name] = field
            form.addRow(label, field)
        self.show_component_ids = QCheckBox("Show component IDs")
        form.addRow(self.show_component_ids)
        self.show_component_values = QCheckBox("Show component values")
        form.addRow(self.show_component_values)
        return box

    def _interface_section(self) -> QGroupBox:
        box, form = self._section("Terminal Interface")
        self.interface_theme = QComboBox()
        for value, label in INTERFACE_THEMES:
            self.interface_theme.addItem(label, value)
        form.addRow("Theme", self.interface_theme)
        self.reduced_motion = QCheckBox("Reduce motion")
        form.addRow(self.reduced_motion)
        return box

    # -- values -----------------------------------------------------------

    def _load_controls(self, config: AppConfig, preferences: DesktopPreferences) -> None:
        self.appearance.setCurrentIndex(0 if preferences.dark_theme else 1)
        index = self.provider.findData(config.default_provider)
        self.provider.setCurrentIndex(index if index >= 0 else 0)
        self.model.setText(config.explicit_model or "")
        for name in _CHECK_FIELDS:
            getattr(self, name).setChecked(bool(getattr(config, name)))
        self.request_timeout.setValue(config.request_timeout)
        self.default_output_dir.setText(config.default_output_dir)
        index = self.output_format.findData(config.output_format)
        if index >= 0:
            self.output_format.setCurrentIndex(index)
        for name, field in self.color_fields.items():
            field.setText(getattr(config, name) or "")
        theme = "none" if config.terminal_colors == "none" else config.interface_theme
        index = self.interface_theme.findData(theme)
        if index >= 0:
            self.interface_theme.setCurrentIndex(index)

    def _collect(self) -> tuple[AppConfig, DesktopPreferences]:
        """Build updated preferences from the controls, validating colors."""
        colors: dict[str, str | None] = {}
        for name, _label in _COLOR_FIELDS:
            text = self.color_fields[name].text().strip()
            colors[name] = text or ("transparent" if name == "background" else None)
        # Raises ValueError with a user-facing message for invalid colors.
        SchematicStyle(**colors)

        theme = self.interface_theme.currentData()
        no_color = theme == "none"
        config = replace(
            self.config,
            default_provider=self.provider.currentData() or "",
            explicit_model=self.model.text().strip() or None,
            default_output_dir=self.default_output_dir.text().strip() or ".",
            output_format=self.output_format.currentData(),
            request_timeout=self.request_timeout.value(),
            interface_theme=self.config.interface_theme if no_color else theme,
            terminal_colors="none" if no_color else "auto",
            **{name: getattr(self, name).isChecked() for name in _CHECK_FIELDS},
            **colors,
        )
        preferences = DesktopPreferences(dark_theme=bool(self.appearance.currentData()))
        return config, preferences

    def _browse_output_dir(self) -> None:
        current = self.default_output_dir.text().strip() or "."
        directory = QFileDialog.getExistingDirectory(self, "Output directory", current)
        if directory:
            self.default_output_dir.setText(directory)

    def _persist(self, config: AppConfig, preferences: DesktopPreferences) -> bool:
        try:
            ConfigService.save(config)
            self.store.save(preferences)
        except OSError as exc:
            QMessageBox.warning(self, "Could not save settings", str(exc))
            return False
        self.config = config
        self.preferences = preferences
        self.saved.emit(config, preferences)
        return True

    def _save(self) -> None:
        try:
            config, preferences = self._collect()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid setting", str(exc))
            return
        if self._persist(config, preferences):
            self.accept()

    def _reset(self) -> None:
        answer = QMessageBox.question(
            self, "Restore defaults",
            "Restore defaults? Stored API keys will be kept.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        config = AppConfig(onboarding_status=self.config.onboarding_status)
        preferences = DesktopPreferences()
        if self._persist(config, preferences):
            self._load_controls(config, preferences)
            self.status.setText("Default settings restored.")
            self.status.setVisible(True)
