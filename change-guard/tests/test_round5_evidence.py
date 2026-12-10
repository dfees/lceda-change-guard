"""Regression cases for honest scope and catalog provenance in the Round 5 ECO."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

from copper_capture import pour_definitions
from eco import add_pour_definitions, delta, footprint_catalog_changes


class Round5Controls(unittest.TestCase):
    def test_supplier_string_alone_does_not_verify_a_catalog_change(self):
        item = ("Board1", "pcb", "bom", "C12")
        old = {item + ("Supplier Part",): "C2896063"}
        new = {item + ("Supplier Part",): "C169112"}
        for with_supplier, expected in ((False, "not_verified"), (True, "observed")):
            if with_supplier:
                old[item + ("Supplier",)] = new[item + ("Supplier",)] = "LCSC"
            row, = footprint_catalog_changes(old, new, delta(old, new).values())
            self.assertEqual(row["evidenceStatus"], expected)
            self.assertEqual(row["catalogNumberBeforeAfter"], ["C2896063","C169112"])

    def test_footprint_change_carries_the_readback_designator(self):
        item = ("Board1", "pcb", "component", "primitive")
        baseline = {item + ("designator",):"C12", item + ("footprint",):{"uuid":"old"}}
        updated = {**baseline, item + ("footprint",):{"uuid":"new"}}
        row, = footprint_catalog_changes(baseline, updated, delta(baseline, updated).values())
        self.assertEqual((row["ref"], row["ruleId"], row["evidenceStatus"]), ("C12","FOOTPRINT_CHANGED","observed"))

    def test_pour_inventory_must_corroborate_geometry_and_match_scope(self):
        scope = {"projectUuid":"project", "pcbUuid":"pcb"}
        snapshot = {"project":{"uuid":"project"}, "boards":[{"pcb":{"uuid":"pcb"}}]}
        pour = {"id":"pour","layer":1,"net":"RETURN","polygon":[["R",1,2,3,4,0,0]]}
        section = lambda value: {"status":"ok","value":value}
        raw = {"before":scope,"after":scope,"units":"mil",
               "stackup":section({"layers":[{"kind":"copper","layerId":1},{"kind":"copper","layerId":2}]}),
               "pours":section([pour]), "census":section({"1":[],"2":[]})}
        with self.assertRaisesRegex(ValueError, "清单"):
            pour_definitions(raw, snapshot)
        raw["census"]["value"]["1"] = [{"type":"Pour","primitiveId":"pour","layerId":1}]
        self.assertEqual(pour_definitions(raw, snapshot), {"pour":pour})
        eco = add_pour_definitions({"outsideScope":[],"unverified":[]},
                                   {"status":"observed","changes":[{"id":"pour","before":pour,"after":None}],
                                    "filledConnectivity":"not_verified"})
        self.assertEqual(eco["outsideScope"][0]["locator"], "pour")
        self.assertEqual(eco["pcbPourDefinitions"]["filledConnectivity"], "not_verified")


if __name__ == "__main__":
    unittest.main()
