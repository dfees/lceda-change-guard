import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import questions, propagation as p


def snapshot(net="NODE", dnp=False):
    parts, nets, facts, bom = {}, {}, {}, {}
    for ref, value in [("R91","2k"), ("C82","10nF")]:
        parts[ref] = dict(id=ref, uniqueId=ref, designator=ref, value=value, dnp=dnp and ref=="R91",
                          pins=dict(items=[dict(id=str(i), number=str(i), noConnect=False) for i in (1,2)]))
        bom[ref] = {"Value":value}
        facts["component",ref,"page"] = "P"
        nets[ref,"1"], nets[ref,"2"] = "BUS", net
    return ("B",1,2,{"P":"sheet"}),parts,bom,facts,nets,{}


class ImpactTests(unittest.TestCase):
    def test_question_forms(self):
        for text, mode in [("C82属于什么模块","module"), ("会影响哪些下游模块","flow"),
                           ("优先测哪里","probe")]:
            self.assertEqual(questions.parse(text)[0],mode)
        self.assertIsNone(questions.parse("优先测哪里并放行"))

    def test_parallel(self):
        s = snapshot()
        self.assertIn("C82、R91",p.parallel(p.net_trace.Graph(s),"C82",s))

    def test_missing_value(self):
        s = snapshot()
        s[2]["R91"].clear()
        self.assertIsNone(p.parallel(p.net_trace.Graph(s),"C82",s))

    def test_rail_or_dnp(self):
        for s in (snapshot("GND"), snapshot(dnp=True)):
            self.assertIsNone(p.parallel(p.net_trace.Graph(s),"C82",s))

    def test_member_changes_first(self):
        a,b = snapshot(), snapshot()
        a[4]["R91","2"]="OTHER"
        trace = p.net_trace.trace_group(p.net_trace.Graph(a), p.net_trace.Graph(b), "C82",
            [dict(board="B", ref="C82", area="component", field="value")])
        nodes, paths, _ = p.routes(trace)
        self.assertIn("新增同网",paths[0])
        self.assertIn("C82.2",nodes[0])

    def test_no_identity(self):
        item = dict(board="B",kind="field",rows=[])
        self.assertEqual(p.answer({},[],item,"flow")[0][0],"请指定位号")
