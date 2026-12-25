import unittest
from unittest.mock import patch
from test_requirements import base
from eda_pair import prevention as p
from eda_pair.native import fingerprint, Incomplete


class Prevention(unittest.TestCase):
    def setUp(self):
        self.left = {"demo": base()}
        self.text = "R33 改为 4k"
        self.plan = p.req.compile_plan(self.text, self.left)
        self.value = fingerprint(["demo", "R34", "", "component", "value"])
        self.bom = fingerprint(["demo", "R34", "", "bom", "Value"])
        self.pin = fingerprint(["demo", "R34", "1", "netlist", "网络"])

    def suggest(self, *fields):
        return p.recommend(self.plan, self.left, [dict(fields=list(fields), states=["matched"]*len(self.plan))])

    def test_types(self):
        data = self.suggest(self.value, self.bom, self.pin)
        self.assertEqual({o["clause"] for o in data["offers"]},
                         {"保护器件 R34", "保护BOM R34", "保护引脚 R34.1", "保护网络 NET"})

    def test_exclude_edits(self):
        self.assertFalse(self.suggest(fingerprint(["demo", "R33", "", "bom", "Value"]))["offers"])

    def test_exclude_known(self):
        self.plan = p.req.compile_plan("保护 BOM R34；保护网络 NET", self.left)
        data = self.suggest(self.bom, self.pin)
        self.assertEqual([v["clause"] for v in data["offers"]], ["保护引脚 R34.1"])

    def test_board_scope(self):
        self.left["second"] = base()
        self.assertEqual(self.suggest(self.value)["offers"][0]["clause"], "demo::保护器件 R34")

    def test_unknown_digest(self):
        data = self.suggest(fingerprint("unknown"))
        self.assertEqual((data["unmapped"], data["offers"]), (1, []))

    def test_version_order_and_distinct_count(self):
        rows = [dict(fields=[self.pin, self.bom], states=["violated"]),
                dict(fields=[], states=["matched"]),
                dict(fields=[self.pin, self.pin], states=["violated"])]
        data = p.recommend(self.plan, self.left, rows)
        self.assertIn("复发", data["alerts"][0])
        self.assertEqual(data["offers"][0]["versions"], [1, 3])

    def test_selection_only(self):
        offers = self.suggest(self.value, self.bom)["offers"]
        updated = p.extend(self.text, self.left, self.plan, offers, [1])
        self.assertEqual(updated, self.text+"\n"+offers[1]["clause"])
        for chosen in ([], [0,0], [-1], [True], [2]):
            with self.assertRaises(Incomplete):
                p.extend(self.text, self.left, self.plan, offers, chosen)

    def test_no_clause_injection(self):
        with self.assertRaises(Incomplete):
            p.extend(self.text, self.left, self.plan, [dict(clause="保护 BOM R34；其他不变")], [0])

    def test_changed_history(self):
        args = ("tag", "old", "problem", self.text, "token", {})
        with patch.object(p.req, "run", return_value={"items": [1]}), \
             patch.object(p, "inspect", return_value=({"chain":"new"}, self.left, self.plan)):
            with self.assertRaises(Incomplete):
                p.revalidate(args, {"items": [1]}, {"chain":"old"}, [0])

    def test_unavailable_advice_does_not_change_result(self):
        result = dict(items=[1], status="violated")
        with patch.object(p.req, "run", return_value=result), patch.object(p, "inspect", side_effect=ValueError):
            self.assertEqual(p.evaluate(()), (result, None))
