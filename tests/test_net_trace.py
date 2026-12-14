"""Synthetic controls for board-local net paths. No example engineering data."""
from test_schematic_pair import sample
import unittest
from unittest.mock import patch
from eda_pair.net_trace import (Graph,compare_pin,trace_group,label,delta_text,
                                boundaries,trace_all,connection_text)
from eda_pair.native import Incomplete
from eda_pair.trace_report import block


def graph(groups,*,different=None,dnp=(),bad=(),page2=(),values=None,board="one",nc=()):
    parts,bom,facts,nets={},{},{},{}
    for name,pins in groups.items():
        for point in pins.split():
            r,n=point.split(".")
            pin=dict(id=point,number=n,name=n,noConnect=point in nc)
            value=(values or {}).get(r,"3k")
            obj=parts.setdefault(r,dict(pins=dict(items=[]),id=r,uniqueId=r+"*" if different==r else r,
                                        designator=r,value=value,dnp=r in dnp))
            obj["pins"]["items"].append(pin)
            bom[r]=dict(Value="unreliable" if r in bad else value)
            facts["component",r,"page"]="b" if r in page2 else "a"
            if name:
                nets[r,n]=name
    return Graph(((board,"sch","demo",{"a":"same","b":"same"}),parts,bom,facts,nets,None))


def routes(g):
    return {tuple(label(n) for n in p["nodes"]) for p in g.walk(("J1","1"))["paths"]}


class Paths(unittest.TestCase):
    def setUp(self):
        self.edges={"N1":"J1.1 R1.1 U7.1","N2":"R1.2 U9.2","N3":"U9.3 R3.2"}
        self.first=graph(self.edges)
        self.via=("J1.1","R1.1","R1.2","U9.2")

    def test_end_at_chip(self):
        self.assertIn(self.via,routes(self.first))
        self.assertNotIn("U9.3",sum(routes(self.first),()))
        self.assertEqual(len(routes(self.first)),3)

    def test_no_dnp_capacitor_unknown_or_bad_bom(self):
        for kw in [dict(dnp=["R1"]),dict(bad=["R1"]),dict(values={"R1":"0"}),
                   dict(values={"R1":"unreadable"}),dict(nc=["R1.2"])]:
            self.assertNotIn(self.via,routes(graph(self.edges,**kw)))
        self.assertEqual(len(routes(graph({"N1":"J1.1 C5.1","N2":"C5.2 U1.4"}))),1)

    def test_shared_boundaries(self):
        for n in ("GND","AGND","3V3","VDD_IO","+5V","0V"):
            g=graph({n:"J1.1 U4.1"})
            self.assertFalse(routes(g))
            self.assertIn("停止展开",boundaries(g.walk(("J1","1"))))
        g=graph({"BUS":"J1.1 "+" ".join(f"J2.{k}" for k in range(1,26))})
        self.assertFalse(routes(g))

    def test_rename_or_peer_or_identity(self):
        root=("J1","1")
        for other,code in [(self.first,"stable"),(graph({"RENAMED":self.edges["N1"]}),"rename"),
                           (graph(self.edges,different="U7"),"rebound"),
                           (graph(self.edges,different="J1"),"identity_changed")]:
            self.assertEqual(compare_pin(self.first,other,root)["delta"],code)
        row=compare_pin(self.first,graph({"N1":"J1.1 R1.1 U4.1"}),root)
        self.assertEqual(row["lost"],["U7.1"])
        self.assertEqual(row["gained"],["U4.1"])
        self.assertEqual(row["delta"],"members")

    def test_two_stages_and_loop(self):
        g=graph({"a":"J1.1 R1.1","b":"R1.2 R2.1","c":"R2.2 R3.1","d":"R3.2 U8.1"})
        self.assertNotIn("U8.1",sum(routes(g),()))
        self.assertEqual(max(len(p) for p in routes(g)),6)
        self.assertIn("两级",boundaries(g.walk(("J1","1"))))
        g=graph({"a":"J1.1 R1.1 R3.2","b":"R1.2 R2.1","c":"R2.2 R3.1"})
        self.assertEqual(len(routes(g)),4)

    def test_identical_page_names_still_cross_page(self):
        g=graph(self.edges,page2=["U7"])
        rows=g.walk(("J1","1"))["paths"]
        self.assertEqual(sum(r["crossPage"] for r in rows),1)

    def test_no_cross_board(self):
        with self.assertRaises(Incomplete):
            trace_group(self.first,graph(self.edges,board="other"),"J1",[])

    def test_skip_missing_and_no_source(self):
        right=graph({"":"J1.1","N1":"R1.1 U7.1"})
        self.assertEqual(compare_pin(self.first,right,("J1","1"))["delta"],"unverified")
        self.assertEqual(trace_group(self.first,right,"J1",[])["status"],"no_seed")
        no=graph({"N1":"R1.1 U7.1"})
        self.assertEqual(compare_pin(no,self.first,("J1","1"))["delta"],"added")
        self.assertEqual(compare_pin(self.first,no,("J1","1"))["delta"],"removed")

    def test_duplicate_pin(self):
        with self.assertRaises(Incomplete):
            graph({"A":"J1.1","B":"J1.1"})

    def test_bad_export_stops(self):
        model=sample("3k")
        model["boards"][0]["schematic"]["exports"][0]["netlistCrossCheck"]["status"]="different"
        with self.assertRaises(Incomplete):
            trace_all({"changes":[]},[model,model],[dict(ref="R33",board="board",rows=[])])

    def test_no_connect_conflict(self):
        g=graph(self.edges,nc=["J1.1"])
        self.assertEqual(compare_pin(g,g,("J1","1"))["delta"],"unverified")
        self.assertFalse(routes(g))

    def test_limits_and_disclosure(self):
        with patch("eda_pair.net_trace.MAX_PATHS",1):
            item=self.first.walk(("J1","1"))
            self.assertEqual(len(item["paths"]),1)
            self.assertIn("上限",boundaries(item))

    def test_escaped_net_and_rename(self):
        g=graph({"<script>":"J1.1 R1.1 U7.1"})
        row=compare_pin(self.first,g,("J1","1"))
        html=block(dict(status="scoped",pins=[row],omitted=0))
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertIn("仅网名变化",delta_text(row))
        self.assertNotIn("→",connection_text(row["before"]["paths"][0]["nodes"]))
