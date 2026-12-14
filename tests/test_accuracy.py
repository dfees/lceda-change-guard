"""In-memory checks, never touch a project."""
import unittest
import test_schematic_pair as base
from eda_pair.native import Incomplete


class Accuracy(unittest.TestCase):
    def setUp(self):
        self.t = base.PairTests("test_changed_neighbor")
        self.t.setUp()
        self.nets = self.t.export["netlist"]["items"]
        self.pins = self.nets[0]["connections"]

    def test_reorder_only(self):
        self.pins.reverse()
        self.assertEqual(self.t.compare()["decision"], "allowed")

    def test_neighbor_mismatch_even_if_preexisting(self):
        for m in (self.t.before, self.t.after):
            m["boards"][0]["schematic"]["exports"][0]["bom"]["items"][1]["fields"]["Value"] = "9k"
        with self.assertRaisesRegex(Incomplete, "改前.*R34"):
            self.t.compare()

    def test_empty_unknown_value(self):
        self.t.parts[1]["value"] = None
        self.t.export["bom"]["items"][1]["fields"]["Value"] = None
        with self.assertRaisesRegex(Incomplete, "改后.*R34"):
            self.t.compare()

    def test_conflicting_canvas(self):
        for m in (self.t.before, self.t.after):
            points = m["boards"][0]["schematic"]["exports"][0]["netlist"]["items"][0]["connections"]
            points[0]["canvasCandidates"] = points[1]["canvasCandidates"]
        with self.assertRaisesRegex(Incomplete, "R33 引脚 1"):
            self.t.compare()

    def test_missing_candidate(self):
        del self.pins[1]["canvasCandidates"]
        with self.assertRaises(Incomplete):
            self.t.compare()

    def test_excluded_part(self):
        self.t.parts[1]["includeInBom"] = False
        with self.assertRaises(Incomplete):
            self.t.compare()

    def test_move_pin(self):
        self.nets.append({"name": "other", "connections": [self.pins.pop()]})
        r = self.t.compare()
        self.assertEqual(r["outsideRefs"], ["R34"])
        row, = [v for v in r["changes"] if v["classification"] == "outside"]
        self.assertEqual([row[k] for k in ("ref","pin","page","before","after")],
                         ["R34","1","demo","NET","other"])

    def test_cut_pin(self):
        self.pins.pop()
        self.t.export["netlistCrossCheck"].update(jlcEdaCount=1, protel2Count=1)
        r = self.t.compare()
        self.assertEqual(r["decision"], "blocked")
        row, = [v for v in r["changes"] if v["area"] == "netlist"]
        self.assertIsNone(row["after"])

    def test_text_note(self):
        self.t.extra = '\n{"type":"TEXT"}||{"text":"note"}|'
        r = self.t.compare()
        self.assertEqual(r["decision"], "blocked")
        self.assertEqual(r["sourceNotes"][0]["after"], "文字 · note")
