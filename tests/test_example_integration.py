"""Keep the downloadable documentation netlists structurally and visually connected."""

import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from circuitgen import render, validate
from circuitgen.routing import route_model, verify_display_connectivity


ROOT = Path(__file__).resolve().parents[1]
DOCUMENTED_EXAMPLES = (
    "led.json",
    "voltage_divider.json",
    "rc_low_pass.json",
    "bridge_rectifier.json",
    "transistor_switch.json",
    "wheatstone.json",
    "noninverting_opamp.json",
    "ne555.json",
    "controller.json",
)


class TestDocumentedExamples(unittest.TestCase):
    def test_each_downloadable_example_validates_routes_and_renders(self):
        for filename in DOCUMENTED_EXAMPLES:
            with self.subTest(example=filename):
                raw = json.loads((ROOT / "examples" / filename).read_text(encoding="utf-8"))
                checked = validate(raw)
                self.assertTrue(checked.valid, checked.errors)
                self.assertIsNotNone(checked.model)

                routed = route_model(checked.model)
                verify_display_connectivity(checked.model, routed)
                expected_connections = {
                    pin: net["name"] for net in raw["nets"] for pin in net["pins"]
                }
                self.assertEqual(routed.pin_to_net, expected_connections)

                artwork = render(raw)
                root = ET.fromstring(artwork)
                self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")


if __name__ == "__main__":
    unittest.main()
