"""Qt-free BOM and engineering-export operations for the desktop shell.

The dialogs in :mod:`circuitgen.desktop.dialogs` own widgets and file
pickers; everything that can be decided or written without Qt lives here so
it stays testable in environments without a GUI stack. All encoding goes
through the existing public APIs (``bom``/``bom_csv``/``bom_json`` and
``export_netlist``), so the desktop cannot drift from the CLI/TUI output.
"""
from __future__ import annotations

import math
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

from circuitgen import BomResult, ExportResult, bom, bom_csv, bom_json, export_netlist
from circuitgen._exports import FORMATS, Format, ImageOptions, SpiceOptions, resolve_format
from circuitgen._netlist_json import parse_json
from circuitgen._output import write_atomic
from circuitgen.export import SchematicStyle

#: Preferred-value series offered for BOM suggestions (``None`` = no series).
BOM_SERIES: tuple[str | None, ...] = (None, "E6", "E12", "E24", "E96")

_FORMAT_LABELS = {
    "svg": "SVG schematic",
    "png": "PNG schematic",
    "pdf": "PDF schematic",
    "json": "JSON netlist",
    "kicad": "KiCad schematic",
    "spice": "SPICE netlist",
}

_FORMAT_DESCRIPTIONS = {
    "svg": "Vector schematic image.",
    "png": "Raster schematic image.",
    "pdf": "Schematic as a PDF document.",
    "json": "The current netlist as JSON, for reopening in CircuitGen.",
    "kicad": "Editable KiCad schematic (.kicad_sch).",
    "spice": "SPICE netlist (.cir) for circuit simulation.",
}

_STATUS_LABELS = {"items": "Item", "unknown": "Unknown", "excluded": "Excluded"}

_REASON_LABELS = {
    "virtual_or_reference": "Virtual or reference symbol",
    "ideal_source": "Ideal source, not a purchasable part",
    "marked_nonphysical": "Marked non-physical",
    "ambiguous_source": "Physical status is ambiguous",
    "unknown_physical_status": "Physical status is unknown",
    "not_a_supported_passive": "No preferred-value suggestion for this type",
    "value_is_not_a_positive_passive_quantity": "Value is not a positive passive quantity",
    "value_is_outside_suggestion_range": "Value is outside the suggestion range",
}


def export_formats() -> tuple[Format, ...]:
    """Formats the desktop can write, in the shared registry order."""
    return tuple(target for target in FORMATS if target.can_export)


def format_label(target: Format) -> str:
    return f"{_FORMAT_LABELS.get(target.name, target.name.upper())} ({target.extension})"


def format_description(name: str) -> str:
    return _FORMAT_DESCRIPTIONS.get(name, "")


def format_filter(target: Format) -> str:
    """Qt file-dialog filter for one export format."""
    return f"{_FORMAT_LABELS.get(target.name, target.name.upper())} (*{target.extension})"


def bom_rows(result: BomResult) -> list[tuple[str, str, int, str, str, str, str]]:
    """Flatten a BOM into display rows.

    Each row is ``(status, type, quantity, references, values, nominal,
    details)`` with unknown and excluded parts kept visible, matching the
    CSV/JSON exports.
    """
    rows = []
    for category in ("items", "unknown", "excluded"):
        for row in getattr(result, category):
            nominal = ""
            if row.nominal_value is not None:
                nominal = f"{row.nominal_value} {row.unit}" if row.unit else row.nominal_value
            if row.suggestion is not None:
                suggestion = row.suggestion
                deviation = f"{Decimal(suggestion.deviation_percent):+f}%"
                details = (f"{suggestion.series} suggestion: "
                           f"{suggestion.value} {row.unit} ({deviation})")
            else:
                reason = row.reason or row.suggestion_reason
                details = _REASON_LABELS.get(reason, reason or "") if reason else ""
            rows.append((
                _STATUS_LABELS[category],
                row.kind,
                row.quantity,
                ", ".join(item.reference for item in row.components),
                ", ".join(item.value for item in row.components),
                nominal,
                details,
            ))
    return rows


def bom_counts(result: BomResult) -> tuple[int, int, int]:
    """Component counts (not row counts) per BOM category."""
    return tuple(
        sum(row.quantity for row in getattr(result, category))
        for category in ("items", "unknown", "excluded")
    )


def _is_source(destination: Path, source: Path | None) -> bool:
    if source is None:
        return False
    try:
        if destination.resolve() == source.expanduser().resolve():
            return True
        return destination.exists() and source.exists() and destination.samefile(source)
    except OSError:
        return False


def check_destination(destination: Path, source: Path | None) -> None:
    """Reject folders and the source netlist before any overwrite prompt."""
    if destination.is_dir():
        raise ValueError("Choose a file, not a folder.")
    if _is_source(destination, source):
        raise ValueError("Choose a different file to preserve the original netlist.")


def bom_destination(path: str | Path, output_format: str) -> Path:
    """Normalize a chosen BOM filename to the requested CSV/JSON format."""
    if output_format not in ("csv", "json"):
        raise ValueError("BOM files must be CSV or JSON.")
    destination = Path(path).expanduser()
    if not destination.name:
        raise ValueError("Enter a filename.")
    suffix = destination.suffix.lower()
    if suffix == f".{output_format}":
        return destination
    if suffix in (".csv", ".json"):
        return destination.with_suffix(f".{output_format}")
    return destination.with_name(destination.name + f".{output_format}")


def save_bom(result: BomResult, path: str | Path, output_format: str, *,
             overwrite: bool = False, source: Path | None = None) -> Path:
    """Write a BOM as CSV or JSON atomically; never replace the source."""
    destination = bom_destination(path, output_format)
    check_destination(destination, source)
    if destination.exists() and not overwrite:
        raise ValueError(f"File already exists: {destination}")
    content = bom_csv(result) if output_format == "csv" else bom_json(result)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        write_atomic(destination, content, overwrite=overwrite)
    except FileExistsError as exc:
        raise ValueError(f"File already exists: {destination}") from exc
    return destination


def ac_source_ids(netlist: Mapping[str, Any]) -> list[str]:
    return [part["id"] for part in netlist.get("components", ())
            if isinstance(part, Mapping) and part.get("type") == "ac_source"]


def parse_phases(values: Mapping[str, str]) -> dict[str, float]:
    """Parse SPICE small-signal AC phases, rejecting blanks and non-finite input."""
    phases: dict[str, float] = {}
    for reference, text in values.items():
        try:
            phase = float(text.strip())
        except (AttributeError, ValueError):
            raise ValueError(
                f"Enter a numeric phase in degrees for {reference}.") from None
        if not math.isfinite(phase):
            raise ValueError(f"Enter a finite phase in degrees for {reference}.")
        phases[reference] = phase
    return phases


def export_destination(path: str | Path, output_format: str) -> Path:
    """Append the format extension to an extensionless choice.

    A conflicting or unknown suffix is left in place so ``export_netlist``
    reports it with its usual diagnostic instead of silently renaming.
    """
    destination = Path(path).expanduser()
    if not destination.name:
        raise ValueError("Enter a filename.")
    if not destination.suffix:
        destination = destination.with_name(
            destination.name + resolve_format(output_format).extension)
    return destination


def export_document(netlist: dict[str, Any], path: str | Path, output_format: str, *,
                    overwrite: bool = False, source: Path | None = None,
                    reference_net: str | None = None,
                    ac_phases: Mapping[str, float] | None = None,
                    style: SchematicStyle | None = None,
                    foreground: str | None = None,
                    optimize: bool = False) -> ExportResult:
    """Export the current netlist through ``export_netlist``.

    Image formats use the given schematic style, SPICE gets its reference
    net and AC phases, and the source netlist file is never replaced.
    """
    target = resolve_format(output_format)
    destination = export_destination(path, output_format)
    check_destination(destination, source)
    image = (ImageOptions(color=foreground or ink_for_style(style or SchematicStyle()),
                          style=style, optimize=optimize)
             if target.image else None)
    spice = None
    if target.name == "spice":
        spice = SpiceOptions(reference_net=reference_net or None,
                             ac_phase_degrees=dict(ac_phases or {}))
    return export_netlist(netlist, output=destination, output_format=target.name,
                          overwrite=overwrite, image=image, spice=spice)


EXPORT_GROUPS = (
    ("SCHEMATIC", (("SVG", "svg", "svg"), ("PNG", "png", "png"), ("PDF", "pdf", "pdf"),
                   ("KiCad", "kicad", "kicad_sch"))),
    ("NETLIST", (("JSON", "json", "json"), ("SPICE", "spice", "cir"))),
    ("BILL OF MATERIALS", (("CSV", "bom-csv", "csv"), ("JSON", "bom-json", "json"))),
)


def ink_for_style(style: SchematicStyle) -> str:
    background = style.background
    if background == "black":
        return "#ffffff"
    if background.startswith("#"):
        red, green, blue = (int(background[i:i + 2], 16) for i in (1, 3, 5))
        if 299 * red + 587 * green + 114 * blue < 128000:
            return "#ffffff"
    return "#000000"


def export_source(source: str, path: Path, format_name: str, style: SchematicStyle,
                  *, overwrite: bool, spice: SpiceOptions | None = None,
                  foreground: str | None = None, optimize: bool = False) -> Path:
    data = parse_json(source)
    if format_name in ("bom-csv", "bom-json"):
        result = bom(data)
        write_atomic(path, bom_csv(result) if format_name == "bom-csv" else bom_json(result),
                     overwrite=overwrite)
    else:
        image = (ImageOptions(color=foreground or ink_for_style(style), style=style, optimize=optimize)
                 if format_name in ("svg", "png", "pdf") else None)
        export_netlist(data, output=path, output_format=format_name, image=image, spice=spice,
                       overwrite=overwrite)
    return path
