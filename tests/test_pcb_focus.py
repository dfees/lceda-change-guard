from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.pcb_review import compare, RECORDS


def demo():
    def board(items, line):
        inv=dict(identity=["s","p"],items=items,records={k:[line] if k=="LINE" else [] for k in RECORDS})
        return dict(inventory=inv)
    def part(ref,x,layer,net):
        return dict(ref=ref,point=[x,30],angle=90,layer=layer,footprint=["0603","f"],pads={"pin":["2",net]})
    old = {"1":part("R33",2,1,""),"2":part("R34",80,1,"A")}
    new = {"1":part("R34",20,2,"A"),"2":part("R33",80,1,"A")}
    sides = {key:dict(boards={"A":board(items,key),"B":board(old,"same")})
             for key,items in (("before",old),("after",new))}
    return dict(compare(sides,{"A","B","C"}),run="000000000001"),sides


class Identity(unittest.TestCase):
    def test_ref_swap(self):
        r,s=demo()
        self.assertEqual(r["status"],"not_verified")
        self.assertEqual(r["gaps"],["C"])
        pad,=[x for x in r["rows"] if x["field"]=="pad"]
        self.assertEqual((pad["ref"],pad["componentId"]),("R34","1"))
        self.assertEqual(s["before"]["boards"]["A"]["inventory"]["items"][pad["componentId"]]["ref"],"R33")


@unittest.skipUnless(sys.platform=="win32","Windows Tk")
class Focus(unittest.TestCase):
    def setUp(self):
        try:
            import tkinter as tk
        except ImportError:
            self.skipTest("Tk unavailable")
        from eda_pair.pcb_focus import PcbFocus
        self.root=tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        with patch.object(tk.Toplevel,"__init__",self.hidden(tk.Toplevel.__init__)):
            self.focus=PcbFocus(self.root,*demo())
        self.root.update()

    @staticmethod
    def hidden(init):
        def start(w,*args,**kw):
            init(w,*args,**kw)
            w.attributes("-alpha",0.0)
        return start

    def choose(self,field):
        v=self.focus
        i=next(i for i,row in enumerate(v.rows) if row["field"]==field)
        v.listing.selection_set(str(i))
        self.root.update()
        return v.note.get("1.0","end")

    def test_swap_zoom(self):
        v=self.focus
        v.window.geometry("520x440")
        self.root.update()
        note=self.choose("point")
        self.assertIn("R33",note)
        self.assertIn("R34",note)
        self.assertGreater(v.canvas.winfo_height(),65)
        arrow=v.canvas.coords("movement")
        self.assertGreater(arrow[2],arrow[0])
        v.toggle.invoke()
        moved=v.canvas.coords("movement")
        self.assertGreater(moved[2]-moved[0],arrow[2]-arrow[0])
        self.assertIn("层 2",self.choose("layer"))

    def test_pad_and_line(self):
        v=self.focus
        self.assertIn("空网名",self.choose("pad"))
        self.assertTrue(v.canvas.find_withtag("target"))
        self.assertIn("新增 1",self.choose("LINE"))
        self.assertFalse(v.canvas.find_withtag("target"))

    def test_change_board(self):
        v=self.focus
        for i in [1,2,0]:
            v.board.current(i)
            v.board.event_generate("<<ComboboxSelected>>")
            self.root.update()
            self.assertEqual(bool(v.canvas.find_withtag("target")),i!=2)
            if i==2:
                self.assertEqual(v.state["text"],"未验证")
                self.assertFalse(v.listing.get_children())
