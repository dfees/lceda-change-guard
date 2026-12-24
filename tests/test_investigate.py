"""Synthetic routing, data minimization and failure controls."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import investigate as diag
from eda_pair.native import Incomplete


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.report = dict(origin="native_replay", writeback=False, scope="schematic_only",
                           wholeBoard="not_verified", decision="allowed", targetMatched=True,
                           remainingSourceEquivalent=True, binding=[dict(nativeEvidenceSha256="x")],
                           changes=[dict(field="value", classification="permitted")],
                           drc=[[dict(status="pass")], [dict(status="pass")]])
        self.group = dict(logical=True, copper=True, status="compared", rows=[])
        self.data = dict(items=[dict(kind="review")], target="PRIVATE")
        self.bundle = dict(report=self.report, binding="a", boards=[self.group], diagnosis=self.data)
        self.pcb = dict(captureHashes=["x"], rows=[], checked=[{}], gaps=[], status="unchanged")
        self.check = self.mock(diag.crosscheck, "check", self.bundle)
        self.mock(diag.board_view, "load_pair", (self.pcb, {}))
        self.mock(diag.recheck, "restore", (self.report, []))
        self.mock(diag.effects, "analyze", [])
        self.generate = self.mock(diag.spoken, "generate", None)
        self.generate.side_effect = ["PCB", "影响", "DRC"]

    def mock(self, obj, key, value):
        p = patch.object(obj, key, return_value=value)
        self.addCleanup(p.stop)
        return p.start()

    def run_case(self):
        return diag.investigate(("private-path",), "a")

    def test_feedback_and_privacy(self):
        out = self.run_case()
        self.assertEqual(out["status"], "checked")
        self.assertEqual([x["tool"] for x in out["steps"]], ["PCB", "影响", "DRC"])
        self.assertEqual(out["steps"][-1]["route"], "required")
        self.assertFalse(out["writeback"] or out["nativeRerun"])
        self.assertNotIn("private", str(self.generate.call_args_list).lower())
        self.assertIn("PCB所查项无异常", self.generate.call_args_list[1].args[0])

    def test_follow_up_on_pcb_delta(self):
        self.pcb.update(status="changed", rows=[{}])
        out = self.run_case()
        self.assertEqual(out["status"], "review")
        self.assertEqual(out["steps"][-1]["tool"], "连通")
        self.assertIn("PCB有差异", self.generate.call_args_list[1].args[0])

    def test_bad_or_duplicate_and_timeout(self):
        for answers in (["write"], ["PCB", "PCB"], [TimeoutError()], [None]):
            self.generate.side_effect = answers
            out = self.run_case()
            self.assertTrue(out["modelError"])
            self.assertEqual(out["status"], "not_verified")
            self.assertLessEqual(len(out["steps"]), 1)

    def test_no_evidence_no_request(self):
        self.report["reviewGaps"] = ["missing"]
        result = self.run_case()
        self.generate.assert_not_called()
        self.assertTrue(result["questions"])
        self.assertEqual(result["status"], "not_verified")

    def test_binding_change(self):
        self.check.side_effect = [self.bundle, dict(self.bundle, binding="b")]
        with self.assertRaises(Incomplete):
            self.run_case()

    def test_mismatched_board_capture(self):
        self.pcb["captureHashes"] = ["other"]
        with self.assertRaises(Incomplete):
            self.run_case()

    def test_empty_drc(self):
        self.report["drc"][1] = []
        result = self.run_case()
        self.assertEqual(result["status"], "not_verified")
        self.assertTrue(result["questions"])

    def test_gap_is_not_a_clean_board(self):
        self.group.update(copper=False, status="not_verified")
        result = self.run_case()
        self.assertEqual(result["status"], "not_verified")
        self.assertTrue(result["questions"])

    def test_blocked_even_if_drc_clear(self):
        self.report["decision"] = "blocked"
        self.data["items"] = [dict(kind="target")]
        result = self.run_case()
        self.assertEqual(result["status"], "review")
        self.assertIn("目标值", result["questions"][0])

    def test_answer_is_not_permission(self):
        self.report["decision"] = "blocked"
        self.pcb.update(status="changed", rows=[{}])
        self.generate.side_effect = ["影响", "DRC"]
        result = diag.investigate(("p",), "a", {"pcb": "planned"})
        self.assertEqual(result["decision"], "blocked")
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["steps"][0]["route"], "answer")
        self.assertEqual(result["steps"][0]["tool"], "PCB")
        self.assertIn("预期内", self.generate.call_args_list[0].args[0])

    def test_extra_answers_rejected(self):
        for answers in ({"links": "approve"}, {"path": "correct"}, [], {"pcb": None}):
            with self.assertRaises(Incomplete):
                diag.investigate(("p",), "a", answers)
        self.generate.assert_not_called()

    def test_foreign_topic_rejected(self):
        self.generate.side_effect = ["影响"]
        with self.assertRaises(Incomplete):
            diag.investigate(("p",), "a", {"pcb": "keep"})

    def test_multi_turn_preserves_checks(self):
        self.data["items"] = [dict(kind="connection")]
        self.group["rows"] = [dict(schematic="split", relation="matched")]
        self.pcb["status"] = "changed"
        self.generate.side_effect = ["PCB", "DRC"]
        result = diag.investigate(("p",), "a", {"pcb": "planned", "links": "keep"})
        self.assertEqual([x["tool"] for x in result["steps"]], ["连通", "PCB", "DRC", "影响"])
        self.assertEqual(result["topics"], ["links", "pcb"])
        self.assertEqual(result["status"], "review")

    def test_answer_timeout_is_incomplete(self):
        self.generate.side_effect = TimeoutError()
        result = diag.investigate(("p",), "a", {"links": "unsure"})
        self.assertEqual(result["status"], "not_verified")
        self.assertEqual(result["topics"], [])
