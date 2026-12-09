"""Geometric contact tests are synthetic and never claim native EDA coverage."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from copper import Shape, contact, copper_delta, partitions, Unverified


def collection(value):
    return {"status": "ok", "value": value}


def sample():
    project = {"uuid": "sample"}
    pad = lambda identity, x, net: {"id": identity, "layer": 1, "number": "1", "net": net, "x": x, "y": 0,
               "rotation": 0, "shape": ["RECT", 10, 10, 0], "hole": None, "special": [], "padType": 0}
    left, right = pad("a", 0, "A"), pad("b", 50, "B")
    components = [{"id": name, "designator": name, "pads": {"status": "ok", "items": [row]}}
                  for name, row in (("R1", left), ("R2", right))]
    snapshot = {"project": project, "boards": [{"pcb": {"uuid": "pcb", "pads": {"status":"ok","items":[left,right]},
                                                          "components":{"status":"ok","items":components}}}]}
    scope = {"projectUuid":"sample","pcbUuid":"pcb"}
    raw = {"before":scope,"after":scope,"units":"mil",
           "stackup":collection({"layers":[{"layerId":1,"kind":"copper"},{"layerId":2,"kind":"copper"}]}),
           "pads":collection([left,right]), "tracks":collection([]),"vias":collection([]),
           "census":collection({"1":[{"primitiveId":name,"type":"Pad","layerId":1} for name in ("a","b")],"2":[],"12":[]})}
    return raw, snapshot


class CopperTests(unittest.TestCase):
    def test_overlap_on_same_layer_and_separation_between_layers(self):
        track = Shape("a", "track", (1,), ((0, 0), (50, 0)), 4)
        other = Shape("b", "track", (2,), ((25, -10), (25, 10)), 4)
        self.assertFalse(contact(track, other))
        self.assertTrue(contact(track, Shape("b", "track", (1,), other.points, 4)))

    def test_via_bore_does_not_count_as_copper(self):
        via = Shape("v", "via", (1, 2), ((0, 0),), 13, 6)
        self.assertFalse(contact(via, Shape("a", "track", (1,), ((0, 0), (1, 0)), 2)))
        self.assertTrue(contact(via, Shape("a", "track", (2,), ((0, 0), (20, 0)), 2)))

    def test_border_case_does_not_create_false_union(self):
        a = Shape("a", "track", (1,), ((0, 0), (50, 0)), 5)
        b = Shape("b", "track", (1,), ((0, 10), (50, 10)), 5)
        self.assertIsNone(contact(a, b))

    def test_unchanged_net_names_do_not_hide_merge_or_split(self):
        old, before = sample()
        new, after = sample()
        new["tracks"]["value"].append({"id":"track","layer":1,"a":[0,0],"b":[50,0],"width":8,"net":"A"})
        new["census"]["value"]["1"].append({"primitiveId":"track","type":"Line","layerId":1})
        result = copper_delta(old,new,before,after)
        self.assertEqual(result["mergedPairs"], [("R1.1","R2.1")])
        self.assertEqual(len(result["crossNetCopperAfter"]), 1)
        self.assertEqual(copper_delta(new,old,after,before)["splitPairs"], [("R1.1","R2.1")])

    def test_unknown_copper_or_census_mismatch_downgrades(self):
        raw, project = sample()
        for kind in ("Pour", "Pad"):
            with self.subTest(kind=kind):
                raw["census"]["value"]["1"].append({"primitiveId":"extra","type":kind,"layerId":1})
                with self.assertRaises(Unverified):
                    partitions(raw,project)
                raw["census"]["value"]["1"].pop()


if __name__ == "__main__":
    unittest.main()
