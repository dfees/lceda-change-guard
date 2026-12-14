"""Synthetic circuits only. RC evidence is independent from change permission."""
import unittest
from test_circuit import circuit
from eda_pair.effects import analyze_board


def sample(r="2k", c="2nF"):
    nets={("R8","1"):"SOURCE",("R8","2"):"NODE",("C4","1"):"NODE",("C4","2"):"GND"}
    snap=circuit({"R8":r,"C4":c},nets)
    for (ref,pin),net in nets.items():
        ident=ref+"."+pin
        snap[1][ref]["pins"]["items"][int(pin)-1].update(number=pin,id=ident)
        snap[5].setdefault(net,{})[ident]=(ref,ref,ident,"sheet")
    return snap


def note(before,after):
    rows=[dict(area="component",ref="R8",field="value")]
    n,=[n for n in analyze_board("board",before,after,rows) if n["code"].startswith("rc_")]
    return n


class RCComparison(unittest.TestCase):
    def setUp(self):
        self.a,self.b=sample(),sample("22k")

    def test_same_junction(self):
        d=note(self.a,self.b)["comparison"]
        self.assertEqual(d["status"],"comparable")
        self.assertEqual([float(d[k]) for k in ("beforeMs","afterMs","ratio")],[.004,.044,11])

    def test_both_values_change(self):
        for cap in ("1nF","0.001μF","1000pF"):
            d=note(self.a,sample("1k",cap))["comparison"]
            self.assertEqual(float(d["ratio"]),.25)

    def test_replacement_and_movement(self):
        for key in ("id","uniqueId"):
            a=sample()
            a[1]["R8"][key]="another"
            self.assertIsNone(note(a,self.b)["comparison"]["ratio"])
        self.a[5]["NODE"]["C4.1"]=("C4","C4","C4.1","otherSheet")
        self.assertIsNone(note(self.a,self.b)["comparison"]["ratio"])

    def test_lost_pin_information(self):
        self.a[1]["C4"]["pins"]["items"][0].pop("id")
        self.assertIsNone(note(self.a,self.b)["comparison"]["ratio"])

    def test_changed_junction(self):
        self.b[4]["J1","1"]="NODE"
        self.b[5]["NODE"]["J1.1"]=("J1","J1","J1.1","sheet")
        n=note(self.a,self.b)
        self.assertIsNone(n["comparison"]["ratio"])
        self.assertIn("不计算倍数",n["interpretation"])

    def test_changed_other_end(self):
        self.b[4]["J1","1"]="SOURCE"
        self.b[5]["SOURCE"]["J1.1"]=("J1","J1","J1.1","sheet")
        n=note(self.a,self.b)
        self.assertEqual(float(n["comparison"]["ratio"]),11)
        self.assertIn("另一端",n["interpretation"])

    def test_no_ratio_from_dnp_or_bom_disagreement(self):
        for obj,key,value in [(1,"dnp",True),(2,"Value","5nF")]:
            a=sample()
            a[obj]["C4"][key]=value
            self.assertIsNone(note(a,self.b)["comparison"]["ratio"])
            if key=="dnp":
                rows=[dict(area="component",ref="R8",field="value")]
                self.assertFalse(any(n["code"].startswith("rc_") for n in analyze_board("board",self.b,a,rows)))
                continue
            n=note(self.b,a)
            self.assertEqual(n["code"],"rc_before_only")
            self.assertIsNone(n["comparison"]["afterMs"])

    def test_absent_component_is_not_zero(self):
        self.a[1].pop("C4")
        self.a[2].pop("C4")
        for p in ("1","2"):
            net=self.a[4].pop(("C4",p))
            self.a[5][net].pop("C4."+p)
        n=note(self.a,self.b)
        self.assertIn("改前未见 C4",n["interpretation"])
        self.assertIsNone(n["comparison"]["beforeMs"])
        self.assertIsNone(n["comparison"]["ratio"])

    def test_removed_capacitor_keeps_only_the_before_value(self):
        after=circuit({"R8":"22k"},{("R8","1"):"SOURCE",("R8","2"):"NODE"})
        n=note(self.a,after)
        self.assertEqual(n["code"],"rc_before_only")
        self.assertIsNone(n["comparison"]["ratio"])
