"""Synthetic tests of partition joins, fail-closed coverage and release privacy."""
import copy
from itertools import combinations, product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import brief, crosscheck as cc


def schematic(linked):
    parts = []
    nets = {}
    for ref in ("A1", "B1"):
        parts.append(dict(type="part", uniqueId=ref, designator=ref, includeInPcb=True,
                          pins=dict(status="ok", items=[dict(number="1", noConnect=False)])))
        net = "N" if linked else ref
        nets.setdefault(net, []).append(dict(designator=ref, number="1", canvasMatch="matched"))
    export = dict(activePageUuid="p", netlistCrossCheck=dict(status="match"),
                  netlist=dict(status="ok", items=[dict(name=k, connections=v) for k,v in nets.items()]))
    return dict(status="ok", uuid="s", pages=[dict(uuid="p", components=dict(status="ok", items=parts))],
                exports=[export])


def inputs():
    inv = dict(identity=["s", "p"], items={
        name: dict(ref=name, pads={"pad":["1", "N"]}) for name in ("A1", "B1")})
    sides = {k:dict(boards={"X":dict(inventory=copy.deepcopy(inv))}) for k in ("before", "after")}
    delta = dict(status=cc.VERIFIED, padsAdded=[], padsRemoved=[],
                 splitPairs=[("B1.1", "A1.1")], mergedPairs=[])
    return [schematic(True), schematic(False)], sides, {"X":delta}


def sample():
    report = dict(decision="blocked", changes=[dict(classification="outside")],
                  drc=[[{"status":"pass"}], [{"status":"pass"}]], origin="native_replay",
                  scope="schematic_only", wholeBoard="not_verified", writeback=False)
    return dict(report=report, boards=[cc.correlate("X", *inputs())])


class Partitions(unittest.TestCase):
    def test_partition_changes_match_naive_pairs_including_pure_rename(self):
        for old, new in product(product("xy", repeat=4), repeat=2):
            expected = {}
            for i,j in combinations(range(4), 2):
                if (old[i] == old[j]) != (new[i] == new[j]):
                    expected[i,j] = "split" if old[i] == old[j] else "merge"
            self.assertEqual(expected, cc.changed_pairs(dict(enumerate(old)), dict(enumerate(new))))

    def test_incomplete_or_excessive_sets(self):
        for old, new in [({}, {}), ({"x":"1"}, {}), ({"x":"1"}, {"x":""})]:
            with self.assertRaises(ValueError):
                cc.changed_pairs(old, new)
        with patch.object(cc, "LIMIT", 1), self.assertRaises(ValueError):
            cc.changed_pairs(dict.fromkeys("abc", "A"), dict(zip("abc", "ABC")))

    def test_different_directions_on_same_pair(self):
        sch, sides, copper = inputs()
        result = cc.correlate("X", sch[::-1], sides, copper)
        self.assertEqual(result["rows"][0], dict(pair=("A1.1","B1.1"), schematic="merge",
                                               copper="split", relation="different"))

    def test_copper_only_and_logical_only(self):
        sch, sides, copper = inputs()
        result = cc.correlate("X", [sch[0]]*2, sides, copper)
        self.assertEqual(result["rows"][0]["schematic"], "stable")
        self.assertEqual(result["rows"][0]["relation"], "different")
        copper["X"]["splitPairs"] = []
        result = cc.correlate("X", sch, sides, copper)
        self.assertEqual(result["rows"][0]["copper"], "stable")
        self.assertEqual(result["rows"][0]["relation"], "different")

    def test_same_names_never_cross_board_boundaries(self):
        sch, sides, copper = inputs()
        for key in ("before", "after"):
            sides[key]["boards"]["Y"] = copy.deepcopy(sides[key]["boards"]["X"])
        first = cc.correlate("X", sch, sides, copper)
        second = cc.correlate("Y", sch, sides, copper)
        self.assertEqual(first["rows"][0]["relation"], "matched")
        self.assertEqual(second["rows"][0]["relation"], "unknown")
        self.assertEqual(second["status"], "not_verified")

    def test_missing_or_ambiguous_evidence_is_not_stable(self):
        for issue in ("pad", "doc", "missing", "duplicate", "pin", "netlist", "new_pad"):
            sch, sides, copper = inputs()
            inv = sides["after"]["boards"]["X"]["inventory"]
            if issue == "pad":
                inv["items"]["B1"]["pads"]["dup"] = ["1", "N"]
            elif issue == "doc":
                inv["identity"][0] = "other"
            elif issue == "missing":
                del copper["X"]
            elif issue == "duplicate":
                copper["X"]["mergedPairs"] = [("A1.1", "B1.1")]
            elif issue == "pin":
                sch[1]["pages"][0]["components"]["items"][0]["uniqueId"] = "other"
            elif issue == "netlist":
                sch[1]["exports"][0]["netlist"]["status"] = "error"
            else:
                copper["X"]["padsAdded"] = ["Z1.1"]
            with self.subTest(issue=issue):
                result = cc.correlate("X", sch, sides, copper)
                self.assertEqual(result["status"], "not_verified")
                self.assertTrue(all(x["relation"] == "unknown" for x in result["rows"]))


class Brief(unittest.TestCase):
    def test_only_counts_and_fixed_labels_leave_the_review(self):
        bundle = sample()
        text = brief.render(bundle)
        self.assertIn("两版原理图 DRC 均通过", text)
        self.assertIn("许可拦截", text)
        self.assertIn("1 对", text)
        secret = "PRIVATE<script>embedded</script>"
        bundle["report"].update(reason=secret, run=secret, permission=secret, localPath=secret)
        bundle["report"]["changes"][0]["after"] = secret
        bundle["boards"][0].update(board=secret)
        bundle["boards"][0]["rows"][0]["pair"] = [secret, secret]
        self.assertEqual(text, brief.render(bundle))
        self.assertNotIn("A1.1", text)
        self.assertIn("default-src 'none'", text)

    def test_coverage_gap_and_partial_counts(self):
        bundle = sample()
        sch, sides, _ = inputs()
        bundle["boards"].append(cc.correlate("X", sch, sides, {}))
        self.assertIn("1 对（部分）", brief.render(bundle))
        bundle["boards"].pop(0)
        text = brief.render(bundle)
        self.assertIn("联查未验证", text)
        self.assertNotIn("0 对", text)

    def test_incomplete_drc_does_not_claim_silent_change(self):
        for checks in (None, [], [[], []], [[dict(status="error")], [dict(status="pass")]]):
            bundle = sample()
            bundle["report"]["drc"] = checks
            self.assertNotIn("均通过", brief.render(bundle))

    def test_conflicting_permission_cannot_show_a_pass(self):
        bundle = sample()
        bundle["report"].update(decision="allowed", targetMatched=True, remainingSourceEquivalent=True)
        self.assertIn("许可未验证", brief.render(bundle))
        bundle["report"].update(changes=[dict(classification="permitted")], reviewGaps=["missing"])
        self.assertIn("许可未验证", brief.render(bundle))

    def test_writeback_or_changed_record_rejected(self):
        bundle = sample()
        bundle["report"]["writeback"] = True
        with self.assertRaises(ValueError):
            brief.render(bundle)
        with patch.object(brief, "check", return_value={"binding":"changed"}), self.assertRaises(ValueError):
            brief.revalidate((), "original")
