"""Focused desktop dialogs backed by the existing CircuitGen workflows."""
from dataclasses import replace
from functools import partial
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from circuitgen import CircuitError, bom, edit, export_netlist, list_providers, load_netlist
from circuitgen._netlist_json import format_json
from circuitgen.tui.services.config import ConfigService
from circuitgen.tui.services.credentials import CredentialService

from .document import Document
from .exports import (
    BOM_SERIES, ac_source_ids, bom_counts, bom_destination, bom_rows, check_destination,
    export_destination, export_document, export_formats, format_description,
    format_filter, format_label, parse_phases, save_bom,
)
from .iconography import lucide_icon
from .tasks import TaskRunner


def _confirm_overwrite(parent, destination: Path, *, confirmation: bool) -> bool | None:
    """Decide the overwrite flag for a chosen destination.

    Returns ``None`` when the user declines replacing an existing file.
    The native save dialog is opened with its own confirmation disabled so
    this is the only prompt, and it honors the saved preference.
    """
    if not destination.exists():
        return False
    if not confirmation:
        return True
    answer = QMessageBox.question(
        parent, "Replace file?",
        f"{destination.name} already exists. Replace it?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return True if answer == QMessageBox.StandardButton.Yes else None


class TextDialog(QDialog):
    def __init__(self, parent, title: str, text: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(600, 400)
        layout = QVBoxLayout(self)
        self.viewer = QPlainTextEdit(text)
        self.viewer.setReadOnly(True)
        layout.addWidget(self.viewer)


class SchematicDialog(QDialog):
    def __init__(self, parent, svg: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Schematic")
        self.resize(700, 460)
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet("background: white;")
        scroll.setWidget(self.preview)
        layout.addWidget(scroll)
        self.set_svg(svg)

    def set_svg(self, svg: str) -> None:
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        size = renderer.defaultSize()
        size.scale(960, 640, Qt.AspectRatioMode.KeepAspectRatio)
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.white)
        painter = QPainter(pixmap)
        try:
            renderer.render(painter)
        finally:
            painter.end()
        self.preview.setPixmap(pixmap)


def edit_file(path: Path, instruction: str):
    data = load_netlist(path)
    config = ConfigService.load()
    if not config.default_provider or not config.explicit_model:
        raise CircuitError("Choose a provider and model in Settings.")
    key, _ = CredentialService.resolve_key(config.default_provider)
    return edit(data, instruction, provider=config.default_provider,
                model=config.explicit_model, api_key=key, timeout=config.request_timeout)


class OperationDialog(QDialog):
    def __init__(self, parent, *, source: Path | None = None) -> None:
        super().__init__(parent)
        self.source = source
        self.result = None
        self.setWindowTitle("Edit" if source else "Generate")
        self.resize(640, 450)
        layout = QVBoxLayout(self)
        label = QLabel(f"Describe the changes to {source.name}" if source else "Describe your circuit")
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        self.prompt = QPlainTextEdit()
        self.prompt.setMaximumHeight(85)
        layout.addWidget(self.prompt)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("The proposed netlist will appear here.")
        layout.addWidget(self.output, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.submit = QPushButton("Propose edit" if source else "Generate")
        self.submit.setProperty("variant", "primary")
        self.submit.setIcon(lucide_icon("pencil" if source else "sparkles", primary=True))
        self.submit.clicked.connect(self._submit)
        self.save = QPushButton("Save netlist...")
        self.save.setIcon(lucide_icon("save"))
        self.save.setEnabled(False)
        self.save.clicked.connect(self._save)
        buttons.addWidget(self.submit)
        buttons.addWidget(self.save)
        if not source:
            self.preview_button = QPushButton("Preview schematic")
            self.preview_button.setIcon(lucide_icon("eye"))
            self.preview_button.setEnabled(False)
            self.preview_button.clicked.connect(self._preview)
            buttons.addWidget(self.preview_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.tasks = TaskRunner(self)
        self.tasks.succeeded.connect(self._show_result)
        self.tasks.failed.connect(self.status.setText)
        self.tasks.busy_changed.connect(self._busy)

    def _submit(self) -> None:
        instruction = self.prompt.toPlainText().strip()
        if not instruction:
            self.status.setText("Enter a description first.")
            return
        operation = (partial(edit_file, self.source, instruction) if self.source else
                     partial(ConfigService.load().generate, instruction, output=None, output_format="svg"))
        self.result = None
        self.output.clear()
        self.status.setText("Waiting for the provider...")
        self.tasks.start(operation)

    def _show_result(self, result) -> None:
        self.result = result
        self.output.setPlainText(format_json(result.netlist))
        if self.source:
            self.status.setText(f"{len(result.changes)} changes. Review the proposal before saving.\n"
                                f"{result.electrical_report.format_text().splitlines()[0]}")
        else:
            self.status.setText("Review the generated netlist before saving.")

    def _busy(self, busy: bool) -> None:
        self.submit.setDisabled(busy)
        self.save.setEnabled(not busy and self.result is not None)
        if not self.source:
            self.preview_button.setEnabled(not busy and self.result is not None)

    def _preview(self) -> None:
        if self.result is None:
            return
        svg = self.result.svg
        self.parentWidget().show_schematic(svg)

    def _save(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(self, "Save netlist", "circuit.json", "JSON files (*.json)")
        if not filename:
            return
        path = Path(filename)
        if not path.suffix:
            path = path.with_suffix(".json")
        try:
            if self.source and (path.resolve() == self.source.resolve() or
                                (path.exists() and path.samefile(self.source))):
                self.status.setText("Choose a different file to preserve the original netlist.")
                return
            export_netlist(self.result.netlist, output=path, output_format="json")
        except (CircuitError, ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        self.status.setText(f"Saved {path.name}")
        self.parentWidget().open_file(path)

    def done(self, result: int) -> None:
        if self.tasks.busy:
            self.status.setText("Wait for the current operation to finish.")
            return
        self.tasks.shutdown()
        super().done(result)


class BomDialog(QDialog):
    """Read-only bill of materials for the current document, with CSV/JSON save."""

    COLUMNS = ("Status", "Type", "Qty", "References", "Values", "Nominal", "Details")

    def __init__(self, parent, document: Document) -> None:
        super().__init__(parent)
        self.document = document
        self.config = ConfigService.load()
        self.setWindowTitle(f"Bill of materials — {document.path.name}")
        self.resize(760, 460)
        layout = QVBoxLayout(self)
        note = QLabel("Derived locally from the current netlist. "
                      "Unknown and excluded parts remain listed.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(self.COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Preferred-value suggestions"))
        self.series = QComboBox()
        for name in BOM_SERIES:
            self.series.addItem(name or "None", name)
        self.series.currentIndexChanged.connect(self._refresh)
        controls.addWidget(self.series)
        controls.addStretch()
        self.save_csv = QPushButton("Save CSV…")
        self.save_csv.setIcon(lucide_icon("save"))
        self.save_csv.clicked.connect(lambda: self._save("csv"))
        self.save_json = QPushButton("Save JSON…")
        self.save_json.setIcon(lucide_icon("file-json"))
        self.save_json.clicked.connect(lambda: self._save("json"))
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        controls.addWidget(self.save_csv)
        controls.addWidget(self.save_json)
        controls.addWidget(close)
        layout.addLayout(controls)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.result = None
        self._refresh()

    def _refresh(self) -> None:
        try:
            self.result = bom(self.document.netlist,
                              series=self.series.currentData())
        except (CircuitError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        rows = bom_rows(self.result)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column, value in enumerate(row):
                item = QTableWidgetItem()
                item.setData(Qt.ItemDataRole.DisplayRole, value)
                if column == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(index, column, item)
        self.table.setSortingEnabled(True)
        items, unknown, excluded = bom_counts(self.result)
        self.status.setText(f"{items} item(s), {unknown} unknown, {excluded} excluded.")

    def _save(self, output_format: str) -> None:
        if self.result is None:
            return
        default = self.document.path.with_name(
            f"{self.document.path.stem}.bom.{output_format}")
        filename, _ = QFileDialog.getSaveFileName(
            self, f"Save bill of materials as {output_format.upper()}", str(default),
            f"{output_format.upper()} files (*.{output_format})",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not filename:
            return
        try:
            destination = bom_destination(filename, output_format)
            check_destination(destination, self.document.path)
            overwrite = _confirm_overwrite(
                self, destination, confirmation=self.config.overwrite_confirmation)
            if overwrite is None:
                self.status.setText("Save cancelled; the existing file was kept.")
                return
            saved = save_bom(self.result, destination, output_format,
                             overwrite=overwrite, source=self.document.path)
        except (CircuitError, ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        self.status.setText(f"Saved {saved}")


class ExportDialog(QDialog):
    """Export the current document as a schematic image or engineering file."""

    def __init__(self, parent, document: Document) -> None:
        super().__init__(parent)
        self.document = document
        self.config = ConfigService.load()
        self.setWindowTitle(f"Export — {document.path.name}")
        self.resize(520, 320)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.format = QComboBox()
        for target in export_formats():
            self.format.addItem(format_label(target), target.name)
        default = self.format.findData(self.config.output_format)
        self.format.setCurrentIndex(default if default >= 0 else 0)
        self.format.currentIndexChanged.connect(self._format_changed)
        form.addRow("Format", self.format)
        self.description = QLabel()
        self.description.setWordWrap(True)
        form.addRow(self.description)
        layout.addLayout(form)
        self.spice_options = QWidget()
        spice_form = QFormLayout(self.spice_options)
        spice_form.setContentsMargins(0, 0, 0, 0)
        self.reference_net = QLineEdit()
        self.reference_net.setPlaceholderText("Net name for node 0")
        spice_form.addRow("Reference net (blank for a ground symbol)",
                          self.reference_net)
        self.phases: dict[str, QLineEdit] = {}
        for reference in ac_source_ids(document.netlist):
            field = QLineEdit()
            field.setPlaceholderText("Degrees")
            self.phases[reference] = field
            spice_form.addRow(f"{reference} small-signal AC phase (degrees)", field)
        layout.addWidget(self.spice_options)
        layout.addStretch()
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.export_button = QPushButton("Export…")
        self.export_button.setProperty("variant", "primary")
        self.export_button.setIcon(lucide_icon("save", primary=True))
        self.export_button.clicked.connect(self._export)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        buttons.addWidget(self.export_button)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.tasks = TaskRunner(self)
        self.tasks.succeeded.connect(self._show_result)
        self.tasks.failed.connect(self.status.setText)
        self.tasks.busy_changed.connect(self._busy)
        self._format_changed()

    @property
    def selected_format(self) -> str:
        return str(self.format.currentData())

    def _format_changed(self) -> None:
        self.description.setText(format_description(self.selected_format))
        self.spice_options.setVisible(self.selected_format == "spice")
        self.status.setText("")

    def _export(self) -> None:
        if self.tasks.busy:
            return
        target = next(f for f in export_formats() if f.name == self.selected_format)
        default = self.document.path.with_name(
            self.document.path.stem + target.extension)
        filename, _ = QFileDialog.getSaveFileName(
            self, f"Export as {format_label(target)}", str(default),
            format_filter(target),
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not filename:
            return
        try:
            destination = export_destination(filename, target.name)
            check_destination(destination, self.document.path)
            phases = (parse_phases({ref: field.text()
                                    for ref, field in self.phases.items()})
                      if target.name == "spice" else None)
            overwrite = _confirm_overwrite(
                self, destination, confirmation=self.config.overwrite_confirmation)
            if overwrite is None:
                self.status.setText("Export cancelled; the existing file was kept.")
                return
        except (CircuitError, ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        self.status.setText("Preparing export…")
        self.tasks.start(partial(
            export_document, self.document.netlist, destination, target.name,
            overwrite=overwrite, source=self.document.path,
            reference_net=self.reference_net.text().strip() or None,
            ac_phases=phases, style=self.config.schematic_style()))

    def _show_result(self, result) -> None:
        message = f"Saved {result.output_path}"
        diagnostics = [diagnostic.message for diagnostic in result.diagnostics]
        self.status.setText("\n".join([message, *diagnostics]))

    def _busy(self, busy: bool) -> None:
        self.export_button.setDisabled(busy)
        self.format.setDisabled(busy)
        self.spice_options.setDisabled(busy)

    def done(self, result: int) -> None:
        if self.tasks.busy:
            self.status.setText("Wait for the current export to finish.")
            return
        self.tasks.shutdown()
        super().done(result)


class SettingsDialog(QDialog):
    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.config = ConfigService.load()
        layout = QFormLayout(self)
        self.provider = QComboBox()
        self.provider.addItems(["", *list_providers()])
        self.provider.setCurrentText(self.config.default_provider)
        self.model = QLineEdit(self.config.explicit_model or "")
        layout.addRow("Provider", self.provider)
        layout.addRow("Model", self.model)
        hint = QLabel("Uses saved CLI credentials or the provider's API key environment variable.")
        hint.setWordWrap(True)
        layout.addRow(hint)
        save = QPushButton("Save settings")
        save.clicked.connect(self._save)
        layout.addRow(save)

    def _save(self) -> None:
        updated = replace(self.config, default_provider=self.provider.currentText(),
                          explicit_model=self.model.text().strip() or None)
        try:
            ConfigService.save(updated)
        except OSError as exc:
            QMessageBox.warning(self, "Could not save settings", str(exc))
            return
        self.accept()


class HelpDialog(QDialog):
    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setWindowTitle("CircuitGen Help")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Find installation guides, netlist examples, and command reference."))
        for label, page in (("Getting Started", "getting-started"), ("Examples", "examples"),
                            ("Command Line", "command-line")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, path=page: QDesktopServices.openUrl(
                QUrl(f"https://ishaan-kumar0.github.io/circuitgen/docs/{path}")
            ))
            layout.addWidget(button)
