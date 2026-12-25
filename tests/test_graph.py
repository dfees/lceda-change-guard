from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import graph


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.a = dict(ref="C81", pin="1", page="A", net="N")
        self.b = dict(ref="R92", pin="2", page="B", net="N")
        self.path = dict(nodes=[self.a,self.b], depth=0, crossPage=True)
        self.side = dict(status="observed",paths=[self.path],stops=[])
        self.pin = dict(delta="members",rebound=[],lost=[],gained=["R92.2"],
                        before=dict(self.side,paths=[]),after=self.side)
        self.trace = dict(status="scoped",pins=[self.pin],omitted=0)

    def test_delta(self):
        self.assertEqual(graph.lanes(self.trace,"after")[0][0]["tag"],"新增同网")
        self.assertFalse(graph.lanes(self.trace,"before")[0])

    def test_removed(self):
        self.pin.update(before=self.side,lost=["R92.2"])
        self.assertEqual(graph.lanes(self.trace,"before")[0][0]["tag"],"移出同网")

    def test_resistor_is_not_a_direct_delta(self):
        self.path.update(depth=1)
        self.assertEqual(graph.lanes(self.trace,"after")[0][0]["tag"],"电阻候选")

    def test_rebound_is_blocked(self):
        self.pin["rebound"]=["R92.2"]
        self.assertFalse(graph.lanes(self.trace,"after")[0])

    def test_limit(self):
        self.side["paths"] *= 49
        paths, limits = graph.lanes(self.trace,"after")
        self.assertEqual(len(paths),48)
        self.assertTrue(limits)

    def test_exact_sheet_and_net(self):
        row = graph.rows("Board",self.path,"after")[1]
        sheet = dict(board="Board",name="B",parts={"R92":dict(pins={"2":dict(net="N",point=(0,0))})})
        self.assertTrue(graph.can_open({"after":[sheet]},row))
        for r in (dict(row, after="Other"),dict(row, page="A"),dict(row, board="Other")):
            self.assertFalse(graph.can_open({"after":[sheet]},r))
        self.assertFalse(graph.can_open({"after":[sheet,sheet]},row))
        self.assertFalse(graph.can_open({"before":[sheet]},row))
