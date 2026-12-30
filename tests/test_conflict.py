from fractions import Fraction
import unittest
from test_passive import snapshot
from eda_pair import auto_parts, goal_language, conflict


class Conflict(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","X","Y"))
        self.plan = goal_language.parse("放电时间1.2ms±0%，初始电压5V，功耗上限2mW",None)

    def choose(self, **kw):
        return auto_parts.select(self.board, ("R1","C1"), dict(self.plan, **kw))

    def test_exact(self):
        f = self.choose()["conflict"]
        self.assertEqual((f["blocked"], f["exact"], f["threshold"]), (2,"25/12","2.083333334"))
        self.assertTrue(self.choose(limit=f["threshold"])["count"])
        self.assertFalse(self.choose(limit="2.083333333")["count"])

    def test_strict(self):
        f = self.choose(strict=True, locked=("R1",), limit="2.5")["conflict"]
        self.assertEqual(f["threshold"], "2.500000001")
        self.assertTrue(self.choose(strict=True, locked=("R1",), limit=f["threshold"])["count"])

    def test_ceil(self):
        self.assertEqual(conflict.threshold(Fraction(3), False),"3")
        self.assertIsNone(conflict.threshold(Fraction(10**10), True))

    def test_lock(self):
        self.assertEqual(self.choose(locked=("R1","C1"))["conflict"]["cause"],"locked")

    def test_joint(self):
        self.assertEqual(self.choose(locked=("R1",),strategy="joint")["conflict"]["needed"],2)

    def test_target(self):
        f = self.choose(values=("","","1.65","1.65","",""))["conflict"]
        self.assertEqual(f["cause"],"target")
        self.assertNotIn("threshold", f)

    def test_tiers(self):
        result = self.choose(strategy="prefer",limit="0.001")
        self.assertGreater(result["conflict"]["total"],result["tested"])
        self.assertGreater(result["conflict"]["blocked"],2)

    def test_feasible(self):
        self.assertIsNone(self.choose(limit="3")["conflict"])
