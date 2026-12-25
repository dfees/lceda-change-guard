from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import report_center as rc
from eda_pair.native import Incomplete


class ReportTests(unittest.TestCase):
    def setUp(self):
        secret = "<script>private_marker</script>"
        row = dict(board=secret, ref="R89", classification="outside")
        report = dict(origin="native_replay", writeback=False, scope="schematic_only",
                      wholeBoard="not_verified", decision="blocked", changes=[row],
                      drc=[[dict(status="pass")], [dict(status="pass")]])
        self.cross = dict(report=report, boards=[], binding="sample",
                          diagnosis=dict(target=secret, items=[dict(board=secret, title="test",
                                         facts=[secret], impact="impact", action="inspect", verify="test")]))
        self.bundle = dict(report=report, risks=[dict(row, level="P1")])

    def prepare(self, binding="sample"):
        with patch.object(rc.crosscheck, "check", return_value=self.cross), \
             patch.object(rc.dossier, "build", return_value=self.bundle), \
             patch.object(rc.local_report, "render", return_value="<header></header>"):
            return rc.prepare((), binding, {"fields": "planned"}, "stamp")

    def test_handoff_never_contains_project_or_answers(self):
        data = self.prepare()
        for text in data["brief"]:
            for marker in ("private_marker", "R89", "有意修改", "<script>"):
                self.assertNotIn(marker, text)
            self.assertIn("许可拦截", text)
            self.assertIn("P1 优先排查 1", text)
        self.assertIn("有意修改", data["local"][0])
        self.assertIn("&lt;script&gt;", data["local"][1])
        self.assertNotIn("<script>", data["local"][1])

    def test_stale_binding(self):
        with self.assertRaises(Incomplete):
            self.prepare("other")

    def test_no_green_on_conflicting_permission(self):
        self.cross["report"]["decision"] = "allowed"
        with self.assertRaises(Incomplete):
            self.prepare()

    def test_missing_risk_object(self):
        self.bundle["risks"] = []
        with self.assertRaises(Incomplete):
            self.prepare()

    def test_missing_drc(self):
        self.cross["report"]["drc"] = [[], []]
        self.assertIn("未验证 → 未验证", self.prepare()["brief"][0])

    def test_changed_preview_no_file(self):
        with patch.object(rc.brief, "save") as save, self.assertRaises(Incomplete):
            rc.save("brief", self.prepare(), {})
        save.assert_not_called()

    def test_no_free_text(self):
        with self.assertRaises(Incomplete):
            rc.actions(self.cross["diagnosis"], {"fields": "free text"})
