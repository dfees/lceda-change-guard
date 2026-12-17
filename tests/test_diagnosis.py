"""Synthetic copper and netlist controls, without opening a native project."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import diagnosis as d, track_reason as tr


def track(name, y=0, layer=1):
    return tr.geo.Shape(name, "track", (layer,), ((0, y), (20, y)), 1)


def layout(*tracks):
    objects, pads = {}, {}
    for key, x in (("l", 0), ("r", 20)):
        points = ((x-3, -3), (x+3, -3), (x+3, 3), (x-3, 3))
        objects[key] = tr.geo.Shape(key, "pad", (1,), points)
        pads[key] = {"pin": key + ".1"}
    objects.update((t.id, t) for t in tracks)
    return objects, pads


class Counterfactual(unittest.TestCase):
    def test_removed_added_and_moved_track(self):
        for left, right, presence in [
            (layout(track("x")), layout(), (True, False)),
            (layout(), layout(track("x")), (False, True)),
            (layout(track("x")), layout(track("x", 10)), (True, True)),
        ]:
            frozen = deepcopy((left, right))
            result = tr.test_tracks(left, right)
            self.assertEqual(result["status"], "single")
            self.assertEqual((bool(result["before"]), bool(result["after"])), presence)
            self.assertEqual(frozen, (left, right))

    def test_irrelevant_track_is_not_chosen(self):
        result = tr.test_tracks(layout(track("x"), track("y", 12)), layout())
        self.assertEqual((result["trials"], result["matches"]), (2, 1))
        self.assertEqual(result["before"]["id"], "x")

    def test_alternative_and_insufficient_single_changes(self):
        paths = layout(track("x", -1.5), track("y", 1.5))
        for a,b,state in [(paths, layout(), "ambiguous"), (layout(), paths, "insufficient")]:
            result = tr.test_tracks(a, b)
            self.assertEqual(result["status"], state)
            self.assertNotIn("before", result)
            self.assertNotIn("after", result)

    def test_tangent_parallel_tracks_are_not_a_proven_cause(self):
        with self.assertRaisesRegex(ValueError, "容差"):
            tr.test_tracks(layout(track("x"), track("y", 2)), layout())

    def test_tolerance_missing_identity_and_no_partition_change(self):
        wrong = layout()
        wrong[1]["l"]["pin"] = "alien"
        for a,b in [(layout(track("x", 4)), layout()), (wrong, layout(track("x"))),
                    (layout(track("x", layer=2)), layout())]:
            with self.assertRaises(ValueError):
                tr.test_tracks(a, b)

    def test_pad_changes_and_excessive_trials_not_supported(self):
        changed = layout(track("x"))
        changed[0]["l"] = tr.geo.Shape("l", "pad", (2,), changed[0]["l"].points)
        for right in (changed, layout(*(track(str(i), i) for i in range(7)))):
            with self.assertRaises(ValueError):
                tr.test_tracks(layout(), right)
        with patch.object(tr, "MAX_SHAPES", 2), self.assertRaises(ValueError):
            tr.test_tracks(layout(), layout(track("x")))

    def test_missing_copper_cannot_trigger_trial(self):
        with patch.object(tr.geo, "normalized") as read:
            self.assertEqual(tr.trial({"copper":False}, {}, {})["status"], "not_verified")
            read.assert_not_called()


def sheet(name):
    port = dict(type="netport", name=name, id="port")
    return dict(uuid="schematic", pages=[dict(name="page", uuid="page-id",
                                             components=dict(items=[port]))])


def changed():
    base = dict(board="X", page="page", before="A", after="B", classification="outside")
    return [dict(base, area="component", ref="port", field="name"),
            dict(base, area="netlist", ref="Z1", field="网络", pin="2")]


class Reasons(unittest.TestCase):
    def test_cross_page_identity_and_changed_pin_required(self):
        self.assertEqual(len(d.port_candidates(sheet("A"), sheet("B"), changed(), {"Z1.2"})), 1)
        for flaw in ("identity", "duplicate", "page", "other", "object", "nonport"):
            before, after = sheet("A"), sheet("B")
            page = after["pages"][0]
            rows = changed()
            if flaw == "identity":
                page["uuid"] = "new"
            elif flaw == "duplicate":
                page["components"]["items"].append(dict(type="netport", id="two", name="B"))
            elif flaw == "page":
                rows[1]["page"] = "other"
            elif flaw == "other":
                rows[1]["pin"] = "1"
            elif flaw == "object":
                rows[0]["ref"] = "different"
            else:
                page["components"]["items"][0]["type"] = "part"
            with self.subTest(flaw=flaw):
                self.assertEqual(d.port_candidates(before, after, rows, {"Z1.2"}), [])

    def test_partial_and_different_are_not_synchronous(self):
        for copper, relation, title in [(False, "unknown", "铜层待核"), (True, "different", "不同步")]:
            row = dict(pair=("Z1.2", "A.1"), schematic="split", copper="stable", relation=relation)
            item = d.connection(dict(board="X", rows=[row], copper=copper), changed(),
                                sheet("A"), sheet("B"), dict(status="not_verified"))
            self.assertIn(title, item["title"])
            self.assertIn("未验证", item["experiment"])

    def test_failed_target_is_independent_of_network(self):
        group = dict(rows=[], board="X", copper=True)
        target = dict(matches=False, evidence=[dict(value="3k"), dict(value="3k")])
        r = dict(permission=dict(ref="R33", before="3k", after="4k"), scopedTargetMatched=False,
                 decision="blocked", boardEvidence=[dict(board="X", inScope=True, target=target)])
        with patch.object(d, "boards", return_value={"X":{}}), patch.object(d.effects, "analyze", return_value=[]):
            results = d.diagnose(r, [{}, {}], [group], {}, {})
            self.assertEqual(results["items"][0]["kind"], "target")
            self.assertIn("3k → 3k", results["target"])
            self.assertFalse(results["writeback"])
            r["ambiguousTarget"] = True
            results = d.diagnose(r, [{}, {}], [group], {}, {})
            self.assertEqual(results["items"][0]["kind"], "gap")
            self.assertNotIn("值已达到", results["target"])

    def test_capacitor_requires_two_consistent_assembled_values(self):
        def snapshot(value, **kw):
            return (None, {"C3":dict(id="p", uniqueId="u", value=value, **kw)},
                    {"C3":{"Value":value}})
        a = snapshot("1nF")
        self.assertIn("2 倍", d.capacitor_hint("C3", [a,snapshot("2nF")]))
        for flaw in ("dnp", "uid", "bom"):
            b = snapshot("2nF", dnp=(flaw=="dnp"))
            if flaw=="uid":
                b[1]["C3"]["uniqueId"] = "other"
            if flaw=="bom":
                b[2]["C3"]["Value"] = "3nF"
            self.assertIsNone(d.capacitor_hint("C3", [a,b]))

    def test_component_and_bom_grouped_with_separate_evidence(self):
        rows = [dict(ref="C3", before="1nF", after="2nF", area=area, field=field)
                for area,field in (("bom","Value"),("component","value"))]
        item, = d.field_findings("X", rows, {"ref":"R9"}, [], None)
        self.assertEqual(len(item["facts"]), 2)
        self.assertEqual(item["rows"][0]["area"], "component")
        self.assertIn("1nF", item["action"])
