import unittest
from copy import deepcopy
from test_requirements import base
from eda_pair import multi_closure as mc, requirements as req
from eda_pair.native import Incomplete


class MultiClosure(unittest.TestCase):
    def setUp(self):
        self.board = base()
        self.left = {"demo": self.board}
        self.plan = req.compile_plan("R33 改为 4k；保护 BOM R34；保护网络 NET；保护引脚 R33.1", self.left)
        self.first = dict(scope="schematic_exported_fields", primary="blocked", run="first",
                          status="violated", outside=[], writeback=False, wholeBoard="not_verified",
                          drc=[[dict(status="pass")], [dict(status="pass")]],
                          items=[dict(v, status="violated") for v in self.plan])
        self.second = dict(self.first, primary="allowed", run="second", status="matched",
                           items=[dict(v, status="matched") for v in self.plan])

    def check(self):
        return mc.compare(self.first, self.second, self.plan)

    def test_resolved(self):
        self.assertTrue(self.check()["complete"])
        self.assertEqual(self.check()["states"], ["resolved"] * 4)

    def test_unresolved(self):
        for a, b, expected in (("violated", "violated", "remaining"), ("matched", "violated", "new"),
                               ("violated", "not_verified", "unknown"), ("matched", "matched", "stable"),
                               ("not_verified", "matched", "confirmed")):
            self.assertEqual(mc.transition(a, b), expected)

    def test_permission_and_drc_gates(self):
        for patch in [dict(primary="blocked"), dict(drc=[[], []]),
                      dict(drc=[[dict(status="pass")], [dict(status="violation")]])]:
            self.assertFalse(mc.compare(self.first, dict(self.second, **patch), self.plan)["complete"])

    def test_not_verified_item(self):
        self.second["items"][1]["status"] = "not_verified"
        self.assertFalse(self.check()["complete"])

    def test_plan_change(self):
        self.second["items"][0]["new"] = "7k"
        with self.assertRaises(Incomplete):
            self.check()

    def test_outside_by_board(self):
        row = dict(board="demo", ref="R34", field="value", area="component", before="5k")
        self.first["outside"] = [row]
        self.second["outside"] = [dict(row, board="other")]
        self.assertEqual([s for _, s in self.check()["changes"]], ["resolved", "new"])
        self.assertFalse(self.check()["complete"])

    def test_bom_conflict(self):
        for text in ("保护 BOM R34，R34 改成 8k", "R34 改为 8k，冻结BOM R34", "保护 BOM R99"):
            with self.assertRaises(Incomplete):
                req.compile_plan(text, self.left)

    def test_bom_field(self):
        other = deepcopy(self.board)
        other[2]["R34"]["Comment"] = "changed"
        item = req.frozen_bom("R34", (self.board, other))
        self.assertEqual(item["status"], "violated")
        self.assertEqual(item["fields"], ["Comment"])

    def test_bom_missing_or_replaced(self):
        for i in (1, 2):
            other = deepcopy(self.board)
            if i == 1:
                other[1]["R34"]["id"] = "replacement"
            else:
                del other[2]["R34"]
            result = req.assess([self.plan[1]], {"demo": (self.board, other)}, lambda *_: False)
            self.assertEqual(result["items"][0]["status"], "not_verified")

    def test_isolated_baseline(self):
        from test_schematic_pair import sample
        model = sample("3k")
        binding = dict(manifestSha256="same", selectedPathSha256="path", projectIdSha256="session1")
        def stamp(**kw):
            return mc.baseline(dict(binding=[dict(binding, **kw)]), model)
        a = stamp()
        self.assertEqual(a, stamp(projectIdSha256="session2"))
        self.assertNotEqual(a, stamp(selectedPathSha256="elsewhere"))
        self.assertNotEqual(a, stamp(manifestSha256="changed"))
        model["boards"][0]["schematic"]["uuid"] = "different"
        self.assertNotEqual(a, stamp())
