"""Synthetic circuits only; no project assets."""
import unittest
from test_schematic_pair import sample
from eda_pair.board_view import link_board,read_centers
from eda_pair.effects import analyze_board
from eda_pair.local_report import render
from eda_pair.dossier import map_points
from tempfile import TemporaryDirectory
from pathlib import Path


def circuit(values, nets):
    parts={ref:dict(value=v,id=ref,uniqueId=ref,pins=dict(items=[{},{}])) for ref,v in values.items()}
    return ("sample",parts,{k:dict(Value=v) for k,v in values.items()},None,nets,{})


class CircuitTests(unittest.TestCase):
    def setUp(self):
        self.nets={("R8","1"):"SOURCE",("R8","2"):"NODE",("C4","1"):"NODE",("C4","2"):"GND"}
        self.values={"R8":"22k","C4":"2nF"}
        self.rows=[dict(area="component",ref="R8",field="value")]

    def notes(self):
        return analyze_board("board",circuit(dict(self.values,R8="2k"),self.nets),
                             circuit(self.values,self.nets),self.rows)

    def test_rc_has_conditional_wording(self):
        row,=[r for r in self.notes() if r["code"]=="rc_product"]
        self.assertIn("0.044 ms",row["interpretation"])
        self.assertIn("不能直接",row["check"])

    def test_no_rc_for_unknown_unit_or_floating(self):
        self.values["C4"]="unknown"
        self.assertNotIn("rc_product",[r["code"] for r in self.notes()])
        self.values["C4"]="1nF"
        self.nets["C4","2"]="FLOAT"
        self.assertNotIn("rc_product",[r["code"] for r in self.notes()])

    def test_no_rc_on_ambiguous_network(self):
        self.values["R20"]="5k"
        self.nets["R20","1"]="NODE"
        self.assertNotIn("rc_product",[r["code"] for r in self.notes()])

    def test_no_promise_for_dnp(self):
        before=circuit(self.values,self.nets)
        after=circuit(dict(self.values,R8="1k"),self.nets)
        after[1]["R8"]["dnp"]=True
        self.assertFalse(analyze_board("a",before,after,self.rows))

    def test_swap_needs_reciprocal_pair(self):
        old={("J1","2"):"SWCLK",("J1","1"):"SWDIO"}
        new={("J1","2"):"SWDIO",("J1","1"):"ELSE"}
        def check():
            return analyze_board("a",circuit({"J1":"header"},old),circuit({"J1":"header"},new),[])
        self.assertFalse(check())
        new["J1","1"]="SWCLK"
        self.assertEqual(check()[0]["code"],"swd_swap")


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.sch=sample("3k")["boards"][0]["schematic"]
        self.part=self.sch["pages"][0]["components"]["items"][0]
        self.part["includeInPcb"]=True
        self.pad=dict(id="p1",number="1",parentId="pcb-one",net="NET")
        self.comp=dict(id="pcb-one",designator="R33",uniqueId=self.part["uniqueId"],
                       pads=dict(status="ok",items=[self.pad]))
        self.pcb=dict(status="ok",components=dict(status="ok",items=[self.comp]))
        self.coords={"pcb-one":(self.comp["uniqueId"],18,5)}

    def mark(self):
        return link_board(self.sch,self.pcb,self.coords,["R33"])["marks"]["R33"]

    def test_assigned_only(self):
        self.assertEqual(self.mark()["pins"][0]["status"],"same_label")
        self.pad["net"]="other"
        self.assertEqual(self.mark()["pins"][0]["status"],"different_label")
        self.assertEqual(self.mark()["point"],[18,5])

    def test_wrong_unique_identity(self):
        self.comp["uniqueId"]="other"
        self.assertEqual(self.mark()["status"],"not_verified")

    def test_duplicate_reference(self):
        self.pcb["components"]["items"].append(dict(self.comp,id="pcb-two"))
        self.assertEqual(self.mark()["status"],"not_verified")

    def test_no_anchor_fallback(self):
        self.coords.clear()
        self.assertNotIn("point",self.mark())

    def test_pad_ambiguity_or_missing(self):
        self.comp["pads"]["items"].append(dict(self.pad,id="p2"))
        self.assertEqual(self.mark()["pins"][0]["status"],"not_verified")
        self.comp["pads"]["items"]=[]
        self.assertEqual(self.mark()["padStatus"],"not_verified")

    def test_no_wrong_document(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"board.epcb2"
            p.write_text('{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"bad"}|\n'
                         '{"type":"COMPONENT","id":"X"}||{"x":1,"y":1,"attrs":{}}|',encoding="utf-8")
            self.assertEqual(read_centers([p],{"wanted"}),{})

    def test_map(self):
        points,p=map_points([(0,0),(2,3)],(2,3),200,190)
        self.assertEqual(p,points[1])
        self.assertLess(p[1],points[0][1])


class ReportTests(unittest.TestCase):
    def test_escape_and_missing_board(self):
        payload='<script>alert("hello")</script>'
        report=dict(permission=dict(ref=payload,before="2k",after="3k"),decision="blocked",run="0"*12,
                    drc=[[dict(status="violation")]]*2,reason=payload,changes=[])
        obj=dict(ref=payload,board="A",outside=True,rows=[],hints=[payload])
        data=dict(report=report,effects=[],objects=[obj],sourceHash="a"*64,sheets={},
                  pcb={role:dict(status="not_collected",boards={}) for role in ("before","after")})
        html=render(data,"time")
        self.assertNotIn("<script",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertIn("本次未采集 PCB",html)
        self.assertIn("1/1 页有违规",html)
        self.assertIn("default-src 'none'",html)
