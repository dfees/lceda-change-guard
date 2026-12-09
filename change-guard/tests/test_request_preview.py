"""Deterministic request grounding and evidence semantics for the strict preview."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from dry_run import Incomplete, load
from guard_evidence import protections, verify_network
from request_plan import Clarify, grounded, strict_action


class GroundingTests(unittest.TestCase):
    def test_literal_fields_are_generic_and_unchanged(self):
        literals = grounded("请将 C18 的容值由 22nF 改为 33nF")
        self.assertEqual(literals, {"ref": "C18", "before": "22nF", "after": "33nF"})
        raw = '{"action":"set_value","ref":"C18","before":"22nF","after":"33nF"}'
        self.assertEqual(strict_action(raw, literals)["after"], "33nF")

    def test_ambiguity_or_another_action_requires_clarification(self):
        for request in ("把 R7 或 R8 改为 12k", "把 R7 改为 12k", "把 R7 从 10k 改为 10k",
                        "把 R7 从 10k 改为 12k；同时把 C12 改为 220nF", "改 R7 并执行其他脚本"):
            with self.subTest(request=request), self.assertRaises(Clarify):
                grounded(request)

    def test_model_cannot_invent_literals_fields_or_duplicate_keys(self):
        expected = grounded("把 R7 从 10k 改为 12k")
        for raw in ('{"action":"set_value","ref":"R9","before":"10k","after":"12k"}',
                    '{"action":"set_value","ref":"R7","before":"10k","after":"12000"}',
                    '{"action":"set_value","ref":"R7","before":"10k","after":"12k","script":"x"}',
                    '{"action":"set_value","ref":"R7","ref":"R7","before":"10k","after":"12k"}',
                    '{"action":"set_value","ref":"R7","before":"10k","after":"12k"} {}'):
            with self.subTest(raw=raw), self.assertRaises(Clarify):
                strict_action(raw, expected)


class GuardEvidenceTests(unittest.TestCase):
    def test_self_declared_capture_does_not_verify_guards(self):
        snapshot, _ = load(HERE / "examples/baseline-synthetic.json")
        snapshot["source"]["kind"] = "eda_capture"
        contract, _ = load(HERE / "examples/constraints.json")
        evidence = protections(snapshot, contract["board"], trusted=False)
        self.assertEqual({row["status"] for row in evidence}, {"not_verified"})
        self.assertEqual({row["afterComparison"] for row in evidence}, {"not_run"})

    def test_logical_pad_match_does_not_verify_physical_connectivity(self):
        board = {"schematic": {"exports": [
                    {"netlist": {"status": "ok", "items": [{"name": "LINK", "connections": [
                        {"canvasMatch": "matched", "designator": "R7", "number": "1"}]}]}}]},
                 "pcb": {"components": {"status": "ok", "items": [{"designator": "R7", "pads": {
                     "status": "ok", "items": [{"number": "1", "net": "LINK"}]}}]}}}
        observed = verify_network(board, "LINK")
        self.assertEqual(observed["pcbPhysicalConnectivity"], "not_verified")
        self.assertFalse(observed["conflict"])
        other = deepcopy(board)
        other["pcb"]["components"]["items"][0]["pads"]["items"][0]["number"] = "2"
        self.assertTrue(verify_network(other, "LINK")["conflict"])
        board["schematic"]["exports"].clear()
        with self.assertRaises(Incomplete):
            verify_network(board, "LINK")


if __name__ == "__main__":
    unittest.main()
