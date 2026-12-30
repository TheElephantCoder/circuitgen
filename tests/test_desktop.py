"""Headless checks for the optional Qt desktop shell."""
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, get_ident

import pytest

from circuitgen.desktop.document import open_document

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "led.json"


def test_desktop_reports_missing_qt():
    result = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.modules['PySide6'] = None; "
         "import circuitgen.cli; from circuitgen.desktop import main; sys.exit(main())"],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 1
    assert "pip install circuitgen[desktop]" in result.stderr


def test_document_load_uses_engine():
    document = open_document(EXAMPLE)
    assert document.path == EXAMPLE
    assert document.validation.valid
    assert document.validation.electrical_report.ok
    assert len(document.netlist["components"]) == 3


@pytest.fixture(scope="module")
def application():
    if os.environ.get("CIRCUITGEN_REQUIRE_QT"):
        import PySide6.QtWidgets
    else:
        pytest.importorskip("PySide6.QtWidgets")
    from circuitgen.desktop.app import create_application

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("QT_QPA_PLATFORM", "offscreen")
        app = create_application([])
        assert create_application([]) is app
        yield app


@pytest.fixture
def qt_app(application, monkeypatch, tmp_path):
    monkeypatch.setenv("CIRCUITGEN_CONFIG_DIR", str(tmp_path / "config"))
    return application


def wait_until(predicate):
    from PySide6.QtTest import QTest

    for _ in range(300):
        if predicate():
            return
        QTest.qWait(10)
    pytest.fail("Qt operation did not finish")


def test_desktop_event_loop(qt_app):
    from PySide6.QtCore import QTimer
    from circuitgen.desktop.app import run

    QTimer.singleShot(0, qt_app.quit)
    assert run([]) == 0


def test_window_opens_netlist_and_preserves_it_on_error(qt_app, tmp_path):
    from circuitgen.desktop.window import MainWindow

    window = MainWindow()
    window.show()
    try:
        assert window.isVisible()
        assert not qt_app.windowIcon().isNull()
        assert not window.windowIcon().isNull()
        assert window.document_title.text() == "No netlist open"
        assert window.open_file(EXAMPLE)
        wait_until(lambda: not window.tasks.busy)
        assert window.document.path == EXAMPLE
        assert window.document_title.text() == EXAMPLE.name
        assert "3 components" in window.summary.text()
        document = window.document
        assert window.open_file(tmp_path / "missing.json")
        wait_until(lambda: not window.tasks.busy)
        assert window.document is document
        assert "missing.json" in window.statusBar().currentMessage()
    finally:
        window.tasks.shutdown()
        window.close()
    assert not window.isVisible()


def test_worker_runs_off_thread_and_blocks_close_while_busy(qt_app):
    from circuitgen.desktop.window import MainWindow

    window = MainWindow()
    received = []
    worker_threads = []
    release = Event()

    def operation():
        worker_threads.append(get_ident())
        if not release.wait(5):
            raise RuntimeError("Test did not release the worker")
        return 42

    window.tasks.succeeded.disconnect(window._show_document)
    window.tasks.succeeded.connect(lambda value: received.append((value, get_ident())))
    window.show()
    try:
        assert window.tasks.start(operation)
        assert not window.tasks.start(operation)
        assert not window.close()
        assert window.isVisible()
        assert not window.open_button.isEnabled()
        release.set()
        wait_until(lambda: not window.tasks.busy)
        assert worker_threads and worker_threads[0] != get_ident()
        assert received == [(42, get_ident())]
    finally:
        release.set()
        window.tasks.shutdown()
        window.close()

def test_welcome_actions(qt_app, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from circuitgen.desktop.dialogs import HelpDialog, OperationDialog, SettingsDialog
    from circuitgen.desktop.window import MainWindow

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(EXAMPLE), ""))
    window = MainWindow()
    window.show()
    try:
        assert window.pages.currentWidget() is window.welcome
        assert window.welcome.empty.isVisible()
        for action, dialog_type in (
            ("Generate", OperationDialog), ("Settings", SettingsDialog), ("Help", HelpDialog),
        ):
            window.welcome.action.emit(action)
            dialog = window.dialogs[action]
            assert isinstance(dialog, dialog_type)
            window.welcome.action.emit(action)
            assert window.dialogs[action] is dialog
            dialog.close()
            assert action not in window.dialogs

        window.welcome.action.emit("Edit")
        wait_until(lambda: "Edit" in window.dialogs and not window.tasks.busy)
        assert window.dialogs["Edit"].source == EXAMPLE
        window.dialogs["Edit"].close()

        window._show_welcome()
        window.welcome.action.emit("Validate")
        wait_until(lambda: "Validate" in window.dialogs and not window.tasks.busy)
        assert "Netlist structure is valid" in window.dialogs["Validate"].viewer.toPlainText()
        window.dialogs["Validate"].close()

        window._show_welcome()
        window.welcome.action.emit("Render")
        wait_until(lambda: "Schematic" in window.dialogs and not window.tasks.busy)
        assert window.dialogs["Schematic"].preview.isVisible()
    finally:
        from PySide6.QtCore import QCoreApplication, QEvent

        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_recents_persist_reorder_and_reopen(qt_app, tmp_path, monkeypatch):
    from circuitgen.desktop.window import MainWindow

    first, second = (tmp_path / name for name in ("first.json", "second.json"))
    for path in (first, second):
        path.write_bytes(EXAMPLE.read_bytes())
    window = MainWindow()
    try:
        for path in (first, second, first):
            assert window.open_file(path)
            wait_until(lambda: not window.tasks.busy)
        assert [p for p, _ in window.recents.entries()] == [first, second]
    finally:
        window.close()

    reopened = MainWindow()
    reopened.show()
    try:
        assert reopened.welcome.list.count() == 2
        item = reopened.welcome.list.item(0)
        from PySide6.QtCore import Qt

        assert "3 components" in item.data(Qt.ItemDataRole.AccessibleTextRole)
        reopened.welcome.list.itemWidget(item).click()
        wait_until(lambda: not reopened.tasks.busy)
        assert reopened.document.path == first
        assert reopened.pages.currentWidget() is not reopened.welcome

        reopened._show_welcome()
        second.unlink()
        reopened.welcome.list.itemActivated.emit(reopened.welcome.list.item(1))
        wait_until(lambda: not reopened.tasks.busy)
        assert reopened.pages.currentWidget() is reopened.welcome
        assert "second.json" in reopened.statusBar().currentMessage()
        second.write_text("{broken", encoding="utf-8")
        reopened.welcome.list.itemActivated.emit(reopened.welcome.list.item(1))
        wait_until(lambda: not reopened.tasks.busy)
        assert reopened.document.path == first
        assert reopened.pages.currentWidget() is reopened.welcome

        def inaccessible(path):
            raise PermissionError(f"Access denied: {path.name}")

        with monkeypatch.context() as patch:
            patch.setattr("circuitgen.desktop.window.open_document", inaccessible)
            reopened.welcome.list.itemActivated.emit(reopened.welcome.list.item(1))
            wait_until(lambda: not reopened.tasks.busy)
        assert "Access denied" in reopened.statusBar().currentMessage()
        assert reopened.pages.currentWidget() is reopened.welcome

        reopened.welcome.list.setCurrentRow(1)
        reopened.welcome.remove_shortcut.activated.emit()
        assert [p for p, _ in reopened.recents.entries()] == [first]
        assert second.exists()
        reopened.welcome.clear.click()
        assert reopened.welcome.empty.isVisible()
        assert not reopened.recents.entries()
        assert first.exists()
    finally:
        reopened.close()


def test_welcome_theme_and_small_window(qt_app):
    from PySide6.QtGui import QPalette
    from circuitgen.desktop.window import MainWindow

    window = MainWindow()
    window.show()
    try:
        dark_icon = window.brand_mark.pixmap().toImage()
        os_icon = window.windowIcon().cacheKey()
        assert qt_app.palette().color(QPalette.ColorRole.Window).name() == "#111111"
        window.menuBar().actions()[1].menu().actions()[0].trigger()
        assert qt_app.palette().color(QPalette.ColorRole.Window).name() == "#ffffff"
        assert window.brand_mark.pixmap().toImage() != dark_icon
        assert window.windowIcon().cacheKey() == os_icon
        window.resize(window.minimumSize())
        qt_app.processEvents()
        assert not window.centralWidget().horizontalScrollBar().isVisible()
        assert window.welcome.action_rows[0].isVisible()
        assert [action.text() for action in window.menuBar().actions()[0].menu().actions()] == [
            "Bill of materials", "&Export…", "", "&Quit"]
        assert not window.bom_action.isEnabled()
        assert not window.export_action.isEnabled()
        assert window.theme_action.text() == "Switch to dark theme"
        assert not window.theme_action.isCheckable()
        assert not window.welcome.clear.isEnabled()
        from circuitgen import __version__
        from PySide6.QtWidgets import QLabel

        assert f"v{__version__}" in [label.text() for label in window.statusBar().findChildren(QLabel)]
    finally:
        window._set_dark_theme(True)
        window.close()

def test_generate_and_edit_dialog_use_engine_and_save(qt_app, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QFileDialog
    from circuitgen import render
    from circuitgen.desktop.window import MainWindow
    from circuitgen.tui.services.config import AppConfig, ConfigService

    document = open_document(EXAMPLE)
    data = document.netlist
    proposal = SimpleNamespace(netlist=data, changes=(), svg=render(data),
                               electrical_report=document.validation.electrical_report)
    generate = Mock(return_value=proposal)
    edit = Mock(return_value=proposal)
    monkeypatch.setattr(AppConfig, "generate", generate)
    monkeypatch.setattr("circuitgen.desktop.dialogs.edit", edit)
    monkeypatch.setattr("circuitgen.desktop.dialogs.CredentialService.resolve_key",
                        lambda provider: ("test-key", "test"))
    monkeypatch.setattr(ConfigService, "load", lambda: AppConfig(
        default_provider="gemini", explicit_model="test-model"
    ))
    source = tmp_path / "original.json"
    source.write_bytes(EXAMPLE.read_bytes())
    output = tmp_path / "edited.json"
    window = MainWindow()
    window.show()
    try:
        window.welcome.action.emit("Generate")
        dialog = window.dialogs["Generate"]
        dialog.prompt.setPlainText("A battery and LED circuit")
        dialog.submit.click()
        wait_until(lambda: not dialog.tasks.busy)
        generate.assert_called_once()
        assert dialog.preview_button.isEnabled()
        dialog.preview_button.click()
        assert not window.dialogs["Schematic"].preview.pixmap().isNull()
        window.dialogs["Schematic"].close()
        dialog.close()

        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(source), ""))
        window.welcome.action.emit("Edit")
        wait_until(lambda: not window.tasks.busy)
        dialog = window.dialogs["Edit"]
        dialog.prompt.setPlainText("Change the resistor value")
        dialog.submit.click()
        wait_until(lambda: not dialog.tasks.busy)
        edit.assert_called_once()
        assert dialog.save.isEnabled()
        dialog.save.click()
        assert "preserve the original" in dialog.status.text()
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(output), ""))
        dialog.save.click()
        wait_until(lambda: not window.tasks.busy)
        assert window.document.path == output
        assert source.read_bytes() == EXAMPLE.read_bytes()
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_desktop_export_core_without_qt(tmp_path):
    """BOM/export helpers stay usable (and testable) without a GUI stack."""
    import csv
    import io
    import json

    from circuitgen import bom
    from circuitgen.desktop.exports import (
        ac_source_ids, bom_counts, bom_destination, bom_rows, export_document,
        export_formats, parse_phases, save_bom,
    )

    document = open_document(EXAMPLE)
    result = bom(document.netlist, series="E24")
    rows = bom_rows(result)
    assert bom_counts(result) == (2, 1, 0)
    assert ("Item", "resistor", 1, "R1", "360 Ω", "360 Ω",
            "E24 suggestion: 360 Ω (+0%)") in rows
    assert ("Unknown", "battery", 1, "V1", "9 V", "",
            "Physical status is ambiguous") in rows
    assert [target.name for target in export_formats()] == [
        "svg", "png", "pdf", "json", "kicad", "spice"]
    assert ac_source_ids(document.netlist) == []
    assert parse_phases({"V1": " -90 "}) == {"V1": -90.0}
    for bad in ("", "north", "nan", "inf"):
        with pytest.raises(ValueError, match="phase"):
            parse_phases({"V1": bad})

    csv_path = save_bom(result, tmp_path / "led.bom", "csv", source=EXAMPLE)
    assert csv_path.name == "led.bom.csv"
    parsed = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    assert {row["kind"] for row in parsed} == {"led", "resistor", "battery"}
    with pytest.raises(ValueError, match="already exists"):
        save_bom(result, csv_path, "csv")
    json_path = save_bom(result, tmp_path / "led.bom.csv", "json", source=EXAMPLE)
    assert json_path.name == "led.bom.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["series"] == "E24" and payload["unknown"][0]["kind"] == "battery"
    assert bom_destination(tmp_path / "x.txt", "csv").name == "x.txt.csv"
    with pytest.raises(ValueError, match="CSV or JSON"):
        save_bom(result, tmp_path / "x.txt", "txt")

    source = tmp_path / "source.json"
    source.write_bytes(EXAMPLE.read_bytes())
    for save in (
        lambda: save_bom(result, source, "json", overwrite=True, source=source),
        lambda: export_document(document.netlist, source, "json",
                                overwrite=True, source=source),
    ):
        with pytest.raises(ValueError, match="preserve the original"):
            save()
    assert source.read_bytes() == EXAMPLE.read_bytes()

    svg = export_document(document.netlist, tmp_path / "led", "svg", source=source)
    assert svg.output_path.name == "led.svg"
    assert svg.output_path.read_text(encoding="utf-8").lstrip().startswith("<")
    png = export_document(document.netlist, tmp_path / "led.png", "png")
    assert png.output_path.read_bytes().startswith(b"\x89PNG")
    pdf = export_document(document.netlist, tmp_path / "led.pdf", "pdf")
    assert pdf.output_path.read_bytes().startswith(b"%PDF")
    kicad = export_document(document.netlist, tmp_path / "led.kicad_sch", "kicad")
    assert "(kicad_sch" in kicad.output_path.read_text(encoding="utf-8")
    from circuitgen import ExportError

    with pytest.raises(ExportError, match="conflicts"):
        export_document(document.netlist, tmp_path / "led.png", "svg")
    with pytest.raises(ExportError, match="already exists"):
        export_document(document.netlist, svg.output_path, "svg")

    rc = open_document(EXAMPLE.with_name("rc_low_pass.json"))
    assert ac_source_ids(rc.netlist) == ["V1"]
    spice = export_document(rc.netlist, tmp_path / "rc.cir", "spice",
                            reference_net="RETURN", ac_phases={"V1": 0.0})
    text = spice.output_path.read_text(encoding="utf-8")
    assert "V1 1 0" in text and ".end" in text


def test_desktop_bom_dialog_table_series_and_save(qt_app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from circuitgen.desktop.window import MainWindow

    source = tmp_path / "led.json"
    source.write_bytes(EXAMPLE.read_bytes())
    window = MainWindow()
    window.show()
    try:
        assert not window.document_buttons["Bill of materials"].isEnabled()
        window._show_bom()
        assert "BOM" not in window.dialogs
        assert window.open_file(source)
        wait_until(lambda: not window.tasks.busy)
        assert window.document_buttons["Bill of materials"].isEnabled()
        assert window.bom_action.isEnabled()
        window.document_buttons["Bill of materials"].click()
        dialog = window.dialogs["BOM"]
        cells = [[dialog.table.item(row, column).text()
                  for column in range(dialog.table.columnCount())]
                 for row in range(dialog.table.rowCount())]
        assert ["Unknown", "battery", "1", "V1", "9 V", "",
                "Physical status is ambiguous"] in cells
        assert dialog.status.text() == "2 item(s), 1 unknown, 0 excluded."
        dialog.series.setCurrentIndex(dialog.series.findData("E24"))
        cells = [[dialog.table.item(row, column).text()
                  for column in range(dialog.table.columnCount())]
                 for row in range(dialog.table.rowCount())]
        assert any("E24 suggestion: 360 Ω" in row[-1] for row in cells)

        output = tmp_path / "led.bom.csv"
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *args, **kwargs: (str(output), ""))
        dialog.save_csv.click()
        assert dialog.status.text() == f"Saved {output}"
        assert "resistor" in output.read_text(encoding="utf-8")

        # Declining the overwrite prompt keeps the existing file untouched.
        before = output.read_bytes()
        monkeypatch.setattr(QMessageBox, "question",
                            lambda *args, **kwargs: QMessageBox.StandardButton.No)
        dialog.save_csv.click()
        assert "existing file was kept" in dialog.status.text()
        assert output.read_bytes() == before
        monkeypatch.setattr(QMessageBox, "question",
                            lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
        dialog.save_csv.click()
        assert dialog.status.text() == f"Saved {output}"

        # The source netlist itself is never a BOM destination.
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *args, **kwargs: (str(source), ""))
        dialog.save_json.click()
        assert "preserve the original" in dialog.status.text()
        assert source.read_bytes() == EXAMPLE.read_bytes()

        # Opening another netlist replaces the stale BOM dialog.
        assert window.open_file(EXAMPLE)
        wait_until(lambda: not window.tasks.busy)
        window.document_buttons["Bill of materials"].click()
        assert window.dialogs["BOM"].document.path == EXAMPLE
    finally:
        from PySide6.QtCore import QCoreApplication, QEvent

        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_desktop_export_dialog_formats_and_spice(qt_app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from circuitgen.desktop.window import MainWindow
    from circuitgen.tui.services.config import AppConfig, ConfigService

    monkeypatch.setattr(ConfigService, "load",
                        lambda: AppConfig(output_format="kicad"))
    source = tmp_path / "rc.json"
    source.write_bytes(EXAMPLE.with_name("rc_low_pass.json").read_bytes())
    window = MainWindow()
    window.show()
    try:
        assert not window.export_action.isEnabled()
        assert window.open_file(source)
        wait_until(lambda: not window.tasks.busy)
        assert window.export_action.isEnabled()
        window.export_action.trigger()
        dialog = window.dialogs["Export"]
        assert [dialog.format.itemData(i) for i in range(dialog.format.count())] == [
            "svg", "png", "pdf", "json", "kicad", "spice"]
        assert dialog.selected_format == "kicad"  # saved default
        assert not dialog.spice_options.isVisible()

        chosen = {}
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            lambda *args, **kwargs: (str(chosen["path"]), ""))
        chosen["path"] = tmp_path / "rc.kicad_sch"
        dialog.export_button.click()
        wait_until(lambda: not dialog.tasks.busy)
        assert dialog.status.text() == f"Saved {chosen['path']}"
        assert "(kicad_sch" in chosen["path"].read_text(encoding="utf-8")

        dialog.format.setCurrentIndex(dialog.format.findData("spice"))
        assert dialog.spice_options.isVisible()
        assert list(dialog.phases) == ["V1"]
        chosen["path"] = tmp_path / "rc.cir"
        dialog.export_button.click()  # blank phase is rejected before saving
        assert "phase in degrees for V1" in dialog.status.text()
        assert not chosen["path"].exists()
        dialog.phases["V1"].setText("0")
        dialog.export_button.click()  # no ground symbol and no reference net
        wait_until(lambda: not dialog.tasks.busy)
        assert "reference" in dialog.status.text().lower()
        assert not chosen["path"].exists()
        dialog.reference_net.setText("RETURN")
        dialog.export_button.click()
        wait_until(lambda: not dialog.tasks.busy)
        assert dialog.status.text() == f"Saved {chosen['path']}"
        assert ".end" in chosen["path"].read_text(encoding="utf-8")

        # Re-exporting over the file asks first; declining keeps it.
        before = chosen["path"].read_bytes()
        monkeypatch.setattr(QMessageBox, "question",
                            lambda *args, **kwargs: QMessageBox.StandardButton.No)
        dialog.export_button.click()
        assert "existing file was kept" in dialog.status.text()
        assert chosen["path"].read_bytes() == before

        # JSON export must not replace the open netlist.
        dialog.format.setCurrentIndex(dialog.format.findData("json"))
        chosen["path"] = source
        dialog.export_button.click()
        wait_until(lambda: not dialog.tasks.busy)
        assert "preserve the original" in dialog.status.text()
        assert source.read_bytes() == EXAMPLE.with_name("rc_low_pass.json").read_bytes()
    finally:
        from PySide6.QtCore import QCoreApplication, QEvent

        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
