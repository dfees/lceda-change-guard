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
