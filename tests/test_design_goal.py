import unittest
from test_passive import snapshot
from eda_pair import design_goal as goal
from eda_pair.native import Incomplete


class GoalTests(unittest.TestCase):
    def pair(self, *extra):
        return [snapshot(("R1", v, "A", "B"), ("R2", "2k", "B", "A"),
                         ("C1", "100nF", "A", "B"), *extra) for v in ("1k", "2k")]

    def parallel(self, pair, a="0.1", b="0.1"):
        return goal.evaluate(pair, "board", "R1", "parallel", "", "", a, b)

    def test_parallel_exact_bound(self):
        data = self.parallel(self.pair())
        self.assertTrue(data["matched"])
        self.assertFalse(data["prior"])
        self.assertEqual(data["after"], "0.1")
        self.assertEqual(data["percent"], "50")

    def test_outside(self):
        self.assertFalse(self.parallel(self.pair(), "0", "0.099999999")["matched"])

    def test_incomplete_component(self):
        for field, value in (("dnp", True), ("includeInBom", False), ("value", "0"), ("id", "other")):
            pair = self.pair()
            pair[1][1]["R2"][field] = value
            with self.assertRaises(Incomplete):
                self.parallel(pair)

    def test_foreign_load(self):
        for extra in (("U1", "IC", "A", "B"), ("R3", "1k", "A", "OUT")):
            with self.assertRaises(Incomplete):
                self.parallel(self.pair(extra))

    def test_changed_pin(self):
        pair = self.pair()
        pair[1][5]["A"]["C1.1"] = ("C1", "C1", "C1.1", "different")
        with self.assertRaises(Incomplete):
            self.parallel(pair)

    def test_limits(self):
        for lo, hi in (("1", "0"), ("-1", "2"), ("NaN", "1"), ("", "2"), ("0", "inf"), ("1ms","2")):
            with self.assertRaises(Incomplete):
                self.parallel(self.pair(), lo, hi)

    def test_divider(self):
        pair = [snapshot(("R1", v, "VCC", "SIG"), ("R2", "1k", "GND", "SIG")) for v in ("1k","3k")]
        data = goal.evaluate(pair, "board", "R2", "divider", "R1", "4", "1", "1")
        self.assertEqual((data["before"], data["after"], data["matched"]), ("2", "1", True))
        with self.assertRaises(Incomplete):
            goal.evaluate(pair, "board", "R2", "divider", "R1", "", "1", "1")

    def test_lowpass(self):
        pair = [snapshot(("R1", v, "IN", "SIG"), ("C1", "100nF", "GND", "SIG")) for v in ("1k", "10k")]
        data = goal.evaluate(pair, "board", "C1", "lowpass", "R1", "", "159", "160")
        self.assertAlmostEqual(float(data["after"]), 159.154943, places=5)
        self.assertTrue(data["matched"])

    def test_load_on_node(self):
        pair = [snapshot(("R1", "1k", "IN", "SIG"), ("C1", "1uF", "GND", "SIG"),
                         ("R3", "1k", "SIG", "GND"))] * 2
        with self.assertRaises(Incomplete):
            goal.evaluate(pair, "board", "R1", "lowpass", "C1", "", "1", "2")

    def test_feedback(self):
        pair = [snapshot(("R1", v, "VOUT", "FB"), ("R2", "1k", "GND", "FB"),
                         ("U1", "IC", "FB", "GND")) for v in ("1k","3k")]
        data = goal.evaluate(pair, "board", "R1", "feedback", "R2", "0.8", "3.1", "3.3")
        self.assertEqual((data["before"], data["after"]), ("1.6","3.2"))
        pair[1][1]["U1"]["dnp"] = True
        with self.assertRaises(Incomplete):
            goal.evaluate(pair, "board", "R1", "feedback", "R2", "0.8", "3.1", "3.3")

    def test_no_regulator_evidence(self):
        pair = [snapshot(("R1", "1k", "VOUT", "FB"), ("R2", "1k", "GND", "FB"))] * 2
        with self.assertRaises(Incomplete):
            goal.evaluate(pair, "board", "R1", "feedback", "R2", "1", "1", "2")
