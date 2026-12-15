import unittest
from test_schematic_pair import sample
from eda_pair.native import Incomplete
try:
    from eda_pair.workspace import combine, revised, repairs
except ImportError as exc:
    if "tkinter" not in str(exc):
        raise
    raise unittest.SkipTest("Tk unavailable") from exc


class Workbench(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(source="A::保护网络 NET"),dict(source="B::R8 改为 2k")]
        self.report=dict(run="abc",decision="blocked",drc=[[],[]],writeback=False)
        self.data=dict(run="abc",primary="blocked",drc=[[],[]],writeback=False,
                       items=self.rows,token="stamp",status="matched")

    def test_edit_preserves_other_clause(self):
        self.assertEqual(revised(self.rows,1,"B::R8 改为 3k"),"A::保护网络 NET\nB::R8 改为 3k")

    def test_not_a_single_edit(self):
        for text in ("", "a；b", "a\nb", "a，b"):
            with self.assertRaises(Incomplete):
                revised(self.rows,1,text)

    def test_separate_verdict(self):
        data=combine(self.data,dict(report=self.report))
        self.assertEqual(data["report"]["decision"],"blocked")
        self.assertEqual(data["requirements"]["status"],"matched")

    def test_mismatch(self):
        for change in (dict(writeback=True),dict(run="other"),dict(items=[]),
                       dict(primary="allowed"),dict(token=None),dict(drc=[])):
            with self.assertRaises(Incomplete):
                combine(dict(self.data,**change),dict(report=self.report))

    def test_only_outside_advice(self):
        row=dict(board="A",ref="R1",field="value",area="component",before="3k",classification="outside")
        result=repairs(dict(changes=[row,dict(row,classification="observed")],permission=dict(ref="R2")))
        self.assertEqual(len(result),1)
        self.assertIn("3k",result[0][1])
