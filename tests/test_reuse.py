import unittest
from test_passive import snapshot
from eda_pair import auto_parts, goal_language, recommend


class Reuse(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","X","Y"),("R2","15000","A","B"))
        for ref in self.board[1]:
            self.board[1][ref]["footprint"] = dict(name="0603", uuid="abc")
            self.board[2][ref]["Footprint"] = "0603"

    def choose(self, extra="，优先复用BOM"):
        plan = goal_language.parse("放电时间1.1ms±40%" + extra, None)
        return auto_parts.select(self.board, ("C1","R1"), plan)["best"][0]

    def test_rank_before_truncation(self):
        self.assertEqual(self.choose("")["nominal"], "1.1")
        self.assertEqual(self.choose()["reuse"], {"R1":"R2"})

    def test_no_dnp(self):
        self.board[1]["R2"]["dnp"] = True
        self.assertFalse(self.choose()["reuse"])

    def test_conflict(self):
        self.board[2]["R2"]["Footprint"] = "0402"
        self.assertFalse(self.choose()["reuse"])

    def test_identity(self):
        self.board[1]["R2"]["footprint"]["uuid"] = "def"
        self.assertFalse(self.choose()["reuse"])

    def test_changed_source(self):
        index = recommend.reuse_index(self.board)
        self.assertFalse(recommend.matches(index, ["R1","R2"], [(15000,"15k"),(10000,"10k")]))

    def test_limits_first(self):
        self.assertFalse(self.choose("，优先复用BOM，电阻容差5%，电容容差0%")["reuse"])

    def test_invalid(self):
        for ref, extra in [(None,"，优先复用BOM"), ("R1","")]:
            with self.assertRaises(ValueError):
                goal_language.parse("放电时间1ms±5%，优先复用BOM"+extra, ref)
