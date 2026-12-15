from pathlib import Path
import sys
import unittest
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"src"),str(root/"change-guard/tests")]
from test_copper import sample
from eda_pair.copper_guard import board_delta, zone, audit, VERIFIED


def side(link):
    raw,snapshot=sample()
    raw["pours"]=dict(status="ok",value=[])
    inventory=dict(identity=["sch","pcb"],items={})
    for c in snapshot["boards"][0]["pcb"]["components"]["items"]:
        inventory["items"][c["id"]]=dict(ref=c["designator"])
        c["pads"]["items"][0]["parentId"]=c["id"]
        c["pads"]["items"][0]["net"]="ONE"
    if link:
        raw["tracks"]["value"].append(dict(id="line",layer=1,a=[0,0],b=[50,0],width=8))
        raw["census"]["value"]["1"].append(dict(primitiveId="line",type="Line",layerId=1))
    return dict(inventory=inventory,geometry=raw,snapshot=snapshot)


def compare(a,b):
    return audit(dict(checked=[dict(board="A")],gaps=[],physicalConnectivity="not_verified"),
                 dict(before=dict(boards={"A":a}),after=dict(boards={"A":b})))


class Guard(unittest.TestCase):
    def setUp(self):
        self.result=compare(side(True),side(False))

    def test_same_net_split(self):
        r=self.result["copper"]["A"]
        self.assertEqual(self.result["physicalConnectivity"],VERIFIED)
        self.assertEqual(r["splitPairs"],[("R1.1","R2.1")])
        self.assertEqual(zone(self.result,"A","1",20,-1,30,1)["hits"][0]["side"],"before")

    def test_width_boundary_and_layer(self):
        for layer,y,status in (("1",4,"blocked"),("1",4.1,"clear"),("2",0,"clear")):
            self.assertEqual(zone(self.result,"A",layer,20,y,30,5)["status"],status)

    def test_new_and_unchanged(self):
        result=compare(side(False),side(True))
        self.assertEqual(zone(result,"A","1",20,-1,30,1)["hits"][0]["side"],"after")
        self.assertEqual(zone(compare(side(True),side(True)),"A","1",20,-1,30,1)["status"],"clear")

    def test_bad_zone(self):
        for key in [("A","3",0,0,1,1),("B","1",0,0,1,1),("A","1",1,0,1,1),("A","1",0,0,"nan",1)]:
            self.assertEqual(zone(self.result,*key)["status"],"not_verified")

    def test_absent_unsupported_or_mismatched(self):
        for field in ("pours","census","stackup","before"):
            new=side(False)
            if field=="pours":
                new["geometry"][field]["value"].append({"id":"extra"})
            else:
                new["geometry"].pop(field)
            self.assertEqual(zone(compare(side(True),new),"A","1",1,1,2,2)["status"],"not_verified")

    def test_pad_overlap_and_round_via(self):
        from eda_pair.copper_guard import intersects
        rect=((0,0),(2,0),(2,2),(0,2))
        pad=dict(kind="pad",layers=[1],points=[(-1,-1),(3,-1),(3,3),(-1,3)])
        self.assertTrue(intersects(pad,1,rect))
        via=dict(kind="via",layers=[1,2],radius=1,points=[(3,3)])
        self.assertFalse(intersects(via,2,rect))
        via["points"]=[(3,2)]
        self.assertTrue(intersects(via,2,rect))

    def test_mismatched_uid(self):
        b=side(False)
        b["inventory"]["items"]["R1"]["ref"]="X"
        with self.assertRaises(ValueError):
            board_delta(side(True),b)

    @unittest.skipUnless(sys.platform=="win32","Windows Tk")
    def test_window(self):
        try:
            import tkinter as tk
        except ImportError:
            self.skipTest("Tk unavailable")
        from eda_pair.zone_view import ZoneView
        root=tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        original=tk.Toplevel.__init__
        def hidden(w,*args,**kwargs):
            original(w,*args,**kwargs)
            w.attributes("-alpha",0.0)
        with patch.object(tk.Toplevel,"__init__",hidden):
            v=ZoneView(root,self.result,"A")
        v.window.geometry("520x440")
        root.update()
        for field,value in zip(v.values,["1","20","-1","30","1"]):
            field.set(value)
        v.button.invoke()
        self.assertEqual(v.current["status"],"blocked")
        self.assertTrue(v.canvas.find_withtag("before"))
        self.assertTrue(v.canvas.find_withtag("zone"))
        v.values[0].set("2")
        self.assertIsNone(v.current)
        self.assertFalse(v.canvas.find_withtag("zone"))
        v.button.invoke()
        self.assertEqual(v.current["status"],"clear")
