from copy import deepcopy
from fractions import Fraction
import unittest
from test_passive import snapshot
from eda_pair import recommend as rec
from eda_pair.checklist import amount


class Recommendation(unittest.TestCase):
    def setUp(self):
        self.s = snapshot(("R1","10k","A","B"),("C1","100nF","B","A"))

    def test_round_trip(self):
        for ref, current in (("R1", Fraction(1)), ("R1", Fraction(100000)),
                             ("C1", Fraction(1,10000000))):
            for value, label in rec.catalog(ref, current):
                self.assertEqual(value, amount(ref, label))
                self.assertNotEqual(value, current)

    def test_margin_and_immutable(self):
        old = deepcopy(self.s)
        data = rec.search(self.s,"R1","parallel","","","1.1","1.3","1","5")
        self.assertEqual(data["best"][0]["changes"], {"R1":"12kΩ"})
        self.assertEqual(self.s, old)

    def test_none(self):
        self.assertEqual(rec.search(self.s,"R1","parallel","","","1.19","1.21","1","5")["count"],0)

    def test_cap(self):
        result = rec.search(self.s,"C1","parallel","","","2.2","2.2","","")
        self.assertEqual(result["best"][0]["changes"], {"C1":"220nF"})

    def test_divider(self):
        s = snapshot(("R1","1k","VCC","N"),("R2","1k","N","GND"))
        result = rec.search(s,"R1","divider","R2","4","1","1","0","0")
        self.assertEqual(result["best"][0]["changes"], {"R1":"3kΩ"})

    def test_lowpass(self):
        s = snapshot(("R1","1k","IN","N"),("C1","100nF","N","GND"))
        result = rec.search(s,"R1","lowpass","C1","","790","800","","")
        self.assertEqual(result["best"][0]["changes"], {"R1":"2kΩ"})

    def test_joint_only(self):
        args = (self.s,"R1","parallel","C1","","1.65","1.65","0","0")
        self.assertEqual(rec.search(*args)["count"], 0)
        data = rec.search(*args, joint=True)
        self.assertGreater(data["count"], 0)
        self.assertTrue(all(set(x["changes"])=={"R1","C1"} for x in data["best"]))

    def test_partner_required(self):
        for other in ("","R1","C99"):
            with self.assertRaises(ValueError):
                rec.search(self.s,"R1","parallel",other,"","1","2","","",joint=True)

    def test_unrelated(self):
        s = snapshot(("R1","10k","A","B"),("C1","100nF","B","A"),("C2","1uF","F","G"))
        with self.assertRaises(ValueError):
            rec.search(s,"R1","parallel","C2","","1","2","","",joint=True)

    def test_rank_joint(self):
        data = rec.search(self.s,"R1","parallel","C1","","0.8","1.3","1","5",joint=True)
        margins = [float(x["margin"]) for x in data["best"]]
        self.assertEqual(len(margins),5)
        self.assertEqual(margins,sorted(margins,reverse=True))
        self.assertTrue(all(float(x["minimum"])>=.8 and float(x["maximum"])<=1.3 for x in data["best"]))

    def test_joint_divider(self):
        s = snapshot(("R1","1k","VCC","N"),("R2","1k","N","GND"))
        data = rec.search(s,"R2","divider","R1","4","0.9","1.1","1","1",joint=True)
        self.assertTrue(data["best"])
        for row in data["best"]:
            a,b = [amount(ref,row["changes"][ref]) for ref in ("R1","R2")]
            self.assertAlmostEqual(float(row["nominal"]),float(4*b/(a+b)))
