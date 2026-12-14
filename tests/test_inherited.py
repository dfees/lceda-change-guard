"""Synthetic: exercise inherited Value without using real projects or private labels."""
import json
from pathlib import Path
import tempfile
import unittest

from test_board_review import net_board
from test_schematic_pair import sample
from eda_pair.native import native_files
from eda_pair.review import review
from eda_pair.policy import permission


def record(kind, uid, **fields):
    return json.dumps({"type":kind, "id":uid}) + "||" + json.dumps(fields) + "|"


class Inherited(unittest.TestCase):
    def compare(self, problem=""):
        inputs, models = [], []
        with tempfile.TemporaryDirectory() as tmp:
            for n, val in enumerate(("3k","4k")):
                m = sample(val)
                b,_ = net_board("sheet", val, not n)
                m["boards"] = [b]
                sch = b["schematic"]
                parts = sch["pages"][0]["components"]["items"]
                bom = sch["exports"][0]["bom"]["items"]
                parts[1]["value"] = None
                bom[1]["fields"].update(Value="", Comment="", **{"No.":str(n+1)})
                if n and problem == "missing_bom":
                    bom.pop()
                if n and problem == "count":
                    bom[1]["quantity"] = 2
                if n and problem == "supplier":
                    bom[1]["fields"]["Supplier Part"] = "case"
                if n and problem == "peer_id":
                    parts[1]["uniqueId"] += "2"
                if n and problem == "footprint":
                    bom[1]["fields"]["Footprint"] = "new"
                if n and problem == "moved_pin":
                    nets = sch["exports"][0]["netlist"]["items"]
                    nets.append(dict(name="other", connections=[nets[0]["connections"].pop()]))
                raw = [record("DOCHEAD","h",docType="SCH_PAGE", uuid="sheet")]
                for i,p in enumerate(parts):
                    ref = p["designator"]
                    p["footprint"] = "test"
                    raw.append(record("COMPONENT",p["id"],attrs={}))
                    for k,v in (("Designator",ref),("Device",ref),("Symbol","sym")):
                        raw.append(record("ATTR",ref+k,key=k,value=v,parentId=p["id"]))
                    if i==0:
                        raw.append(record("ATTR","value",parentId=p["id"],key="Value",
                                          value=val if n else None, x=1 if problem=="positioned" else None,
                                          y=None, keyVisible=None, valueVisible=None, rotation=None,
                                          zIndex=7+n*(2 if problem=="layer" else 1)))
                    elif problem=="peer_override":
                        raw.append(record("ATTR","peer",parentId=p["id"],key="Value",value="5k"))
                for i,p in enumerate(parts):
                    ref=p["designator"]
                    if i and problem=="missing_device":
                        continue
                    raw.append(record("DOCHEAD","device",docType="DEVICE",uuid=ref))
                    attrs={"Symbol":"sym","Footprint":"test"}
                    if not i:
                        attrs["Value"]="6k" if problem=="wrong_default" else "3k"
                    elif problem=="unknown_value":
                        attrs["Value"]="5k"
                    raw.append(record("META","m",attributes=attrs))
                    if problem=="ambiguous":
                        raw.append(raw[-1])
                if n and problem=="text":
                    raw.append(record("TEXT","q",text="unapproved"))
                root = Path(tmp)/str(n)
                root.mkdir()
                (root/"sch.esch2").write_text("\n".join(raw),encoding="utf-8")
                path=root/"board.eprj3"
                path.write_bytes(b"{}")
                inputs.append(path)
                models.append(m)
            return review(*models,inputs,[native_files(p) for p in inputs],permission("R33","3k","4k"))

    def test_inheritance_and_no_value_proved(self):
        r=self.compare()
        self.assertEqual(r["decision"],"allowed")
        self.assertEqual(r["strictProof"]["unchangedValueless"],["R34"])
        self.assertEqual(r["strictProof"]["zIndex"],[7,8])

    def test_bad_evidence_never_allows(self):
        for problem in ("missing_bom","count","wrong_default","missing_device","ambiguous",
                        "unknown_value","peer_override","layer","text","positioned"):
            with self.subTest(problem=problem):
                self.assertNotEqual(self.compare(problem)["decision"],"allowed")

    def test_concrete_outside_change(self):
        for problem in ("supplier","peer_id","footprint","moved_pin"):
            with self.subTest(problem=problem):
                self.assertEqual(self.compare(problem)["decision"],"blocked")
