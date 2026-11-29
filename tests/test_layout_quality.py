"""Readable layouts must still pass the router's connectivity checks."""

import dataclasses
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from circuitgen.engine import validate_model
from circuitgen.optimization import assess_layout
from circuitgen.placement import _align_connected_pair, _translated
from circuitgen.routing import (_crossover_count, make_routed_svg, route_model,
                                verify_display_connectivity)


EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.mark.parametrize("name,maximum_length,maximum_crossings", [
    ("rc_low_pass", 30, 0),
    ("transistor_switch", 140, 0),
    ("noninverting_opamp", 210, 2),
    ("ne555", 215, 8),
    ("controller", 115, 1),
])
def test_example_layouts_are_verified_and_bounded(name, maximum_length, maximum_crossings):
    data = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    model = validate_model(data)
    routed = route_model(model)
    verify_display_connectivity(model, routed)
    quality = assess_layout(routed)
    assert quality.wire_length <= maximum_length
    assert _crossover_count(routed) <= maximum_crossings
    if name == "rc_low_pass":
        assert routed.placement.symbols["C1"].rotation in (90, 270)
        assert quality.bends == 0
    if name == "transistor_switch":
        assert routed.placement.symbols["RL"].rotation in (90, 270)
        assert routed.placement.symbols["D1"].rotation in (90, 270)
        assert routed.placement.symbols["RB"].rotation == 0
        load_link, = routed.paths[model.components["RL"].pins["b"]]
        assert len(load_link) == 2
        assert load_link[0][0] == load_link[1][0]
        root = ET.fromstring(make_routed_svg(model))
        resistor_id = next(node for node in root.iter()
                           if node.attrib.get("class") == "name" and node.text == "RL")
        assert float(resistor_id.attrib["y"]) >= 18
    if name == "noninverting_opamp":
        assert routed.placement.symbols["RL"].rotation in (90, 270)


def test_nearby_vertical_terminals_can_be_aligned():
    data = json.loads((EXAMPLES / "transistor_switch.json").read_text(encoding="utf-8"))
    model = validate_model(data)
    placement = route_model(model).placement
    led = placement.symbols["D1"]
    shifted = dataclasses.replace(
        placement, symbols=placement.symbols | {"D1": _translated(led, led.x + 1, led.y)})
    aligned = _align_connected_pair(model, shifted)
    assert aligned is not None
    assert aligned.symbols["D1"].pin_positions["a"][0] == aligned.symbols["RL"].pin_positions["b"][0]
