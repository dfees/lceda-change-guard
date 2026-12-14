"""Synthetic fixtures only. No private sources and no live EDA."""
import json
from pathlib import Path
import tempfile
import unittest
from test_schematic_pair import sample
from eda_pair.policy import permission
from eda_pair.review import review
from eda_pair.inspector import overview


def net_board(name, value, inherited):
    model = sample(value)
    board = model["boards"][0]
    board.update(name=name)
    s = board["schematic"]
    s["uuid"] = "sch-" + name
    page = s["pages"][0]
    page["uuid"] = name
    export = s["exports"][0]
    export["activePageUuid"] = name
    for p in export["netlist"]["items"][0]["connections"]:
        p["canvasCandidates"][0]["pageUuid"] = name
    def line(kind, uid, **data):
        return json.dumps(dict(type=kind,id=uid))+"||"+json.dumps(data)+"|"
    lines = [line("DOCHEAD", "s", docType="SCH_PAGE", uuid=name)]
    for key,v in (("Designator","R33"),("Device","dev"),("Value",None if inherited else value)):
        lines.append(line("ATTR",key,parentId="objR33",key=key,value=v))
    lines += [line("DOCHEAD","device",docType="DEVICE",uuid="dev"),
              line("META","meta",attributes={"Value":"3k"})]
    return board, "\n".join(lines)


class BoardReview(unittest.TestCase):
    def compare(self, one="4k", two=None, board="", inherited=False, tamper=False, extra=False, no_value=False):
        with tempfile.TemporaryDirectory() as td:
            paths, models, manifests = [], [], []
            for side in range(2):
                directory = Path(td)/str(side)
                directory.mkdir()
                paths.append(directory/"sample.eprj3")
                model = sample("3k")
                model["boards"] = []
                files = {}
                for name, value in [("A",one),("B",two)]:
                    if value is None:
                        continue
                    b,s = net_board(name,value if side else "3k",inherited and not side)
                    if tamper and not side:
                        s = s.replace('"Value": "3k"', '"Value": "9k"')
                    if extra and side and name=="A":
                        b["schematic"]["exports"][0]["bom"]["items"][0]["fields"]["Supplier Part"]="other"
                    if no_value:
                        b["schematic"]["pages"][0]["components"]["items"][1]["value"]=None
                        b["schematic"]["exports"][0]["bom"]["items"][1]["fields"]["Value"]=""
                    model["boards"].append(b)
                    filename=name+".esch2"
                    (directory/filename).write_text(s,encoding="utf-8")
                    files[filename]="test"
                models.append(model)
                manifests.append(files)
            return review(*models,paths,manifests,permission("R33","3k","4k",board))

    def test_strict_positive(self):
        self.assertEqual(self.compare()["decision"],"allowed")

    def test_other_board_changed(self):
        r=self.compare(two="3k",board="B")
        self.assertEqual(r["decision"],"blocked")
        self.assertFalse(r["scopedTargetMatched"])
        self.assertIn("另一块板",r["reason"])
        self.assertEqual({x["board"] for x in r["changes"]},{"A","B"})

    def test_duplicate_reference_no_permission(self):
        r=self.compare(two="3k")
        self.assertTrue(r["ambiguousTarget"])
        self.assertEqual(r["decision"],"not_verified")

    def test_missing_board(self):
        self.assertEqual(self.compare(board="unknown")["decision"],"not_verified")

    def test_board_explicit_does_not_grant_multiboard(self):
        r=self.compare(two="3k",board="A")
        self.assertTrue(r["scopedTargetMatched"])
        self.assertEqual(r["decision"],"not_verified")

    def test_inheritance_incomplete_strict(self):
        r=self.compare(inherited=True)
        self.assertEqual(r["decision"],"not_verified")
        self.assertTrue(r["scopedTargetMatched"])
        self.assertIn("内嵌器件库默认值", overview(r))

    def test_library_disagreement(self):
        r=self.compare(inherited=True,tamper=True)
        self.assertEqual(r["decision"],"not_verified")
        self.assertFalse(r["boardEvidence"])

    def test_no_grant_on_missing_values(self):
        r=self.compare(no_value=True)
        self.assertEqual(r["decision"],"not_verified")

    def test_new_supplier_even_with_gaps(self):
        r=self.compare(no_value=True,extra=True)
        self.assertEqual(r["decision"],"blocked")
        self.assertTrue(any(x["field"]=="Supplier Part" and x["classification"]=="outside" for x in r["changes"]))

    def test_two_changes_while_only_one_allowed(self):
        r=self.compare(two="4k",board="A")
        self.assertEqual(r["decision"],"blocked")
        self.assertTrue(r["scopedTargetMatched"])
        self.assertTrue(all(x["board"]=="B" for x in r["changes"] if x["classification"]=="outside"))
