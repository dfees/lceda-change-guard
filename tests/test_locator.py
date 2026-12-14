"""Synthetic sheet and pin navigation. No user project paths, no editor process."""
from pathlib import Path
import tempfile
import unittest
from test_schematic_pair import sample
from eda_pair.locator import documents, lookup, transform, page_view, net_map
from eda_pair.sheet_view import navigation


def fake_page():
    obj={"x":500,"y":50,"partId":"header","rotation":180,"isMirror":False,"yAxisDirection":"up"}
    sym=[({"type":"PART","id":"header"},{}),
         ({"type":"PIN","id":"p1"},{"partId":"header","x":-20,"y":5,"length":10,"rotation":0}),
         ({"type":"ATTR"},{"partId":"header","parentId":"p1","key":"Pin Number","value":"1"})]
    sheet=[({"type":"COMPONENT","id":"objR33"},obj),
           ({"type":"ATTR"},{"key":"Designator","value":"R33","parentId":"objR33"}),
           ({"type":"ATTR"},{"key":"Symbol","value":"symbol","parentId":"objR33"}),
           ({"type":"LINE"},{"startX":520,"startY":45,"endX":570,"endY":45,"lineGroup":"w1","yAxisDirection":"up"})]
    sch=sample("3k")["boards"][0]["schematic"]
    p=sch["pages"][0]
    p["components"]["items"][0]["pins"]["items"][0]["id"]="objR33-p1"
    return sch, {("SYMBOL","symbol"):sym,("SCH_PAGE","page"):sheet}


class LocatorTest(unittest.TestCase):
    def setUp(self):
        self.sch,self.docs=fake_page()
        self.page=self.sch["pages"][0]
        self.row=dict(area="netlist",board="one",ref="R33",pin="1",page="demo",field="网络",after="NET",classification="outside")

    def get(self):
        return dict(page_view(self.page,self.docs,net_map(self.sch)),board="one")

    def test_exact_pin_location(self):
        sheet=self.get()
        _,point=lookup({"after":[sheet]},self.row,"after")
        self.assertEqual(point,(520,45))
        self.assertEqual(point,sheet["wires"][0][0])

    def test_no_cross_board(self):
        a=self.get()
        b=dict(a,board="two")
        self.assertIsNone(lookup({"after":[b]},self.row,"after"))
        self.assertIs(lookup({"after":[b,a]},self.row,"after")[0],a)
        self.assertIsNone(lookup({"after":[a,a]},self.row,"after"))

    def test_missing_pin_no_fallback_to_part(self):
        self.docs["SYMBOL","symbol"].pop()
        self.assertIsNone(lookup({"after":[self.get()]},self.row,"after"))

    def test_net_disagrees(self):
        self.assertIsNone(lookup({"after":[self.get()]},dict(self.row,after="ELSE"),"after"))

    def test_mirror_no_guess(self):
        self.docs["SCH_PAGE","page"][0][1]["isMirror"]=True
        self.assertIsNone(lookup({"after":[self.get()]},self.row,"after"))

    def test_rotation(self):
        base=dict(x=10,y=30,isMirror=False,yAxisDirection="up")
        for angle,expected in [(0,(12,31)),(90,(9,32)),(180,(8,29)),(270,(11,28))]:
            self.assertEqual(transform(dict(base,rotation=angle),(2,1)),expected)

    def test_duplicate_net_evidence(self):
        self.sch["exports"][0]["netlistCrossCheck"]["status"]="different"
        self.assertRaises(ValueError,net_map,self.sch)

    def test_navigation_keeps_pin_and_board(self):
        rows=[self.row,dict(self.row),dict(self.row,board="two"),dict(self.row,pin="2")]
        self.assertEqual(navigation(rows),[0,2,3])

    def test_null_group_only(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"test.esch2"
            header='{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","uuid":"p"}|\n'
            f.write_text(header+'{"type":"GROUP","id":"g"}|||',encoding="utf-8")
            self.assertEqual(documents(f),{("SCH_PAGE","p"):[]})
            f.write_text(header+'{"type":"COMPONENT","id":"g"}|||',encoding="utf-8")
            self.assertRaises(ValueError,documents,f)
