import unittest
from test_schematic_pair import sample
from eda_pair.repair import compare, issues
from eda_pair.native import Incomplete


def record():
    return dict(run="a",decision="blocked",permission=dict(ref="R9",before="1k",after="2k",board="A"),
                reviewGaps=[],ambiguousTarget=False,writeback=False,scope="schematic_only",
                binding=[dict(manifestSha256="base",selectedPathSha256="source"),dict(selectedPathSha256="x")],
                changes=[dict(board="B",ref="R9",area="component",field="value",before="4k",after="2k",
                              classification="outside")],scopedTargetMatched=True,reason="example",drc=[[],[]])


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.a = record()
        self.b = record()
        self.b["run"]="b"
        self.b["binding"][1]["selectedPathSha256"]="y"

    def test_scoped_advice(self):
        self.assertIn("4k",next(iter(issues(self.a).values()))["advice"])

    def test_success(self):
        self.b.update(changes=[],decision="allowed")
        self.assertEqual(compare(self.a,self.b)["counts"]["cleared"],1)
        self.assertEqual(compare(self.a,self.b)["wholeBoard"],"not_verified")

    def test_new_and_remaining(self):
        self.b["changes"][0]["after"]="5k"
        self.b["changes"].append(dict(self.b["changes"][0],board="C"))
        self.assertEqual(compare(self.a,self.b)["counts"],dict(cleared=0,remaining=1,new=1))

    def test_pin_specific(self):
        for i,r in enumerate([self.a,self.b]):
            r["changes"][0].update(area="netlist",field="网络",pin=str(i))
        self.assertEqual(compare(self.a,self.b)["counts"],dict(cleared=1,remaining=0,new=1))

    def test_still_blocked_without_fields(self):
        self.b.update(changes=[])
        self.assertEqual(compare(self.a,self.b)["status"],"blocked")

    def test_mismatch(self):
        for change in (dict(permission={}),dict(run="a"),dict(reviewGaps=["gap"]),
                       dict(decision="not_verified"),dict(ambiguousTarget=True),
                       dict(changes=self.b["changes"]*2),dict(binding=self.a["binding"])):
            with self.assertRaises(Incomplete):
                compare(self.a,dict(self.b,**change))

    def test_baseline(self):
        self.b["binding"][0]["manifestSha256"]="other"
        with self.assertRaises(Incomplete):
            compare(self.a,self.b)
