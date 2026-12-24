"""History controls using synthetic summaries only."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair.timeline import Timeline, LIMIT
from eda_pair.native import Incomplete


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.history = Timeline("bound")
        self.report = dict(binding="bound", decision="blocked", writeback=False,
                           origin="native_replay", nativeRerun=False, wholeBoard="not_verified",
                           status="review", answers={}, steps=[])

    def test_frozen(self):
        self.history.record(self.report)
        self.report["steps"].append("extra")
        self.assertEqual(self.history.rounds[0]["steps"], [])

    def test_changed_binding_or_verdict(self):
        self.history.record(self.report)
        for patch in (dict(binding="other"), dict(decision="allowed"), dict(writeback=True),
                      dict(nativeRerun=True), dict(wholeBoard="pass"), dict(answers={"pcb": "pass"})):
            with self.assertRaises(Incomplete):
                self.history.record(dict(self.report, **patch))
        self.assertEqual(self.history.total, 1)

    def test_amend_and_clear(self):
        for answer in ({"links": "keep"}, {"links": "planned"}, {}):
            self.history.record(dict(self.report, answers=answer))
        self.assertIn("端点必须保持 → 有意改变", self.history.changes(1)[0])
        self.assertIn("已清除", self.history.changes(2)[0])

    def test_failure_then_recovery(self):
        for status in ("review", "not_verified", "review"):
            self.history.record(dict(self.report, status=status))
        self.assertIn("不能沿用", self.history.changes(1)[1])
        self.assertIn("未验证 → 需复核", self.history.changes(2)[1])

    def test_history_bound(self):
        for _ in range(LIMIT + 1):
            self.history.record(self.report)
        self.assertEqual(len(self.history.rounds), LIMIT)
        self.assertEqual(self.history.total, LIMIT+1)
        self.assertIn("最早", self.history.changes(0)[0])
