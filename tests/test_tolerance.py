import unittest
from fractions import Fraction as F
from itertools import product
from test_passive import snapshot
from eda_pair import design_goal as g


class Tolerance(unittest.TestCase):
    def calc(self, r, c, lo="0.99", hi="1.01"):
        pair = [snapshot(("R1", v, "A", "B"), ("C1", "1uF", "A", "B")) for v in ("2k","1k")]
        return g.evaluate(pair, "board", "R1", "parallel", "", "", lo, hi, r, c)

    def test_nominal_only(self):
        self.assertNotIn("worst", self.calc("", ""))

    def test_nominal_hit_but_exceeds(self):
        result = self.calc("1", "5")
        self.assertTrue(result["matched"])
        w = result["worst"]
        self.assertFalse(w["matched"])
        self.assertEqual(w["after"], ["0.9405","1.0605"])
        self.assertEqual(w["before"], ["1.881","2.121"])
        self.assertEqual((w["below"],w["above"]), ("0.0495","0.0505"))

    def test_exact_bounds(self):
        self.assertTrue(self.calc("1","0")["worst"]["matched"])
        self.assertTrue(self.calc("0","0","1","1")["worst"]["matched"])

    def test_invalid(self):
        for r,c in (("100","1"),("1","-1"),("","0"),("1",""),("1%","1"),("nan","5")):
            with self.assertRaises(g.Incomplete):
                self.calc(r,c)

    def test_lowpass(self):
        self.assertEqual(g.bounds("lowpass", F(100), None, F(1,10), F(1,5)),
                         (F(10000,132),F(10000,72)))

    def test_divider_corners(self):
        self.verify("divider",lambda v,a,b:v*b/(a+b))

    def test_feedback_corners(self):
        self.verify("feedback",lambda v,a,b:v*(1+a/b))

    def verify(self, mode, formula):
        v,a,b = F(5),F(3),F(2)
        corners = [formula(v*(1+i*F(1,20)),a*(1+j*F(1,100)),b*(1+k*F(1,100)))
                   for i,j,k in product((-1,1), repeat=3)]
        self.assertEqual(g.bounds(mode,formula(v,a,b),v,F(1,100),F(1,20)), (min(corners),max(corners)))
