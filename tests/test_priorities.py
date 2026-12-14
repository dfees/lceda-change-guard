"""No EDA, fabricated identifiers and facts."""
import unittest
from test_schematic_pair import sample
from eda_pair.priorities import priorities,ratio


class PriorityTest(unittest.TestCase):
    def test_scales(self):
        self.assertIn("1000 倍",ratio("C8","1nF","1μF"))
        self.assertIn("1/10",ratio("R8","2k","200Ω"))
        for ref,x,y in (("C4","1nF","1000pF"),("C4","1nf","4mF"),("U1","1","100"),
                        ("R4","0","12k"),("R4","1k","12.5k")):
            self.assertEqual(ratio(ref,x,y),"")

    def test_pairing_by_board(self):
        value=dict(area="component",classification="outside",field="value",ref="R99",before="1k",after="15k")
        rows=[dict(value,board="left"),dict(value,board="right")]
        report=dict(permission={"board":"left"},boardEvidence=[dict(board="right",inScope=False,
                    target=dict(matches=True,changed=True,ref="R99"))],changes=rows)
        code,anchor,title=priorities(report)[0]
        self.assertEqual(code,"other_board")
        self.assertIs(anchor,rows[1])
        self.assertEqual(report["permission"],{"board":"left"})

    def test_add_and_catalog(self):
        obj=dict(ref="C8",board="x",area="component",classification="outside",before=None)
        rows=[dict(obj,field="designator",after="C8"),dict(obj,field="value",after="3nF"),
              dict(obj,area="netlist",field="网络",pin="9",after="BUS"),
              dict(obj,board="y",area="bom",field="Supplier Part",before="C123",after="")]
        hints=priorities(dict(changes=rows))
        self.assertEqual([x[0] for x in hints],["part","catalog"])
        self.assertIn("9 脚接 BUS",hints[0][2])
