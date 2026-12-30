import json
import unittest
from fractions import Fraction
from test_passive import snapshot
from eda_pair import auto_parts, decisions, goal_language


class Choices(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","X","Y"),("R2","15000","A","B"))
        for ref in self.board[1]:
            self.board[1][ref]["footprint"] = dict(name="0603", uuid="abc")
            self.board[2][ref]["Footprint"] = "0603"

    def choose(self, extra=""):
        plan = goal_language.parse("放电时间1.1ms±40%"+extra, None)
        result = auto_parts.select(self.board, ("C1","R1"), plan)
        json.dumps(result)
        return result

    def test_outside_five(self):
        result = self.choose()
        item = result["decisions"]["reuse"]
        self.assertEqual(item["reuse"], {"R1":"R2"})
        self.assertNotIn(item["changes"], [v["changes"] for v in result["best"]])

    def test_preference_does_not_change_metrics(self):
        self.assertEqual(self.choose()["decisions"], self.choose("，优先复用BOM")["decisions"])

    def test_power(self):
        result = self.choose("，初始电压5V，功耗上限5mW")
        self.assertEqual(result["decisions"]["power"]["changes"], {"R1":"15kΩ"})
        self.assertIn("相同",list(decisions.rows(result))[-1][-1])

    def test_no_feasible(self):
        result = self.choose("，初始电压5V，功耗上限0.001mW")
        self.assertEqual(result["decisions"], {})

    def test_missing(self):
        self.board[1]["R2"]["dnp"] = True
        self.assertEqual(set(self.choose()["decisions"]), {"margin"})

    def test_exact(self):
        d = decisions.Decisions(self.board)
        for i in [1,2]:
            d.consider({"changes":{"R1":str(i)}}, ["R1"], [(i,str(i))], i, i, 1-Fraction(i,10**18))
        self.assertEqual(d.result()["power"]["changes"], {"R1":"2"})

    def test_prefer(self):
        self.assertTrue(all(len(item["changes"])==1 for item in
                            self.choose("，优先改一件")["decisions"].values()))
