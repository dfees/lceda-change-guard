import unittest
from unittest.mock import patch
from test_passive import snapshot
from eda_pair.goal_router import optimize, consult
from eda_pair.goal_language import parse


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","A","B"),("C1","100nF","B","A"))

    def run_goal(self, text):
        p = parse(text, "R1")
        return optimize(self.board, ("R1",p["mode"],*p["values"]), p)

    def test_prefer_single(self):
        rec = self.run_goal("时间常数1.2ms±0%，搭配C1，优先修改一个元件")
        self.assertFalse(rec["joint"])
        self.assertEqual(len(rec["steps"]),1)

    def test_fallback(self):
        rec = self.run_goal("时间常数1.65ms±0%，搭配C1，尽量只修改一个元件")
        self.assertTrue(rec["joint"])
        self.assertTrue(rec["best"])
        self.assertEqual(len(rec["steps"]),2)

    def test_missing_partner(self):
        rec = self.run_goal("时间常数1.65ms±0%，优先改一件")
        self.assertFalse(rec["joint"])
        self.assertIn("未指定",rec["steps"][-1])

    def test_single_only(self):
        rec = self.run_goal("时间常数1.65ms±0%，搭配C1，只改一件")
        self.assertFalse(rec["joint"])
        self.assertFalse(rec["best"])

    def test_mismatch(self):
        p = parse("时间常数1.2ms±0%","R1")
        with self.assertRaises(ValueError):
            optimize(self.board,("R1","divider",*p["values"]),p)

    def test_model_cannot_change_goal(self):
        with patch("eda_pair.spoken.generate",return_value="反馈"):
            with self.assertRaises(ValueError):
                consult("时间常数1.2ms±0%", "R1")

    def test_model_cannot_supply_values(self):
        with patch("eda_pair.spoken.generate",return_value="放电"):
            p=consult("时间常数1.2ms±0%", "R1")
            self.assertEqual(p["values"][2:4],("1.2","1.2"))
