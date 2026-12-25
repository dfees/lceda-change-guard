from unittest import TestCase
from unittest.mock import patch, Mock
from test_repair import record
from eda_pair import closure
from eda_pair.native import Incomplete


class ClosureTests(TestCase):
    def setUp(self):
        self.args = ("base", "problem", "revision", "a", "history")
        self.first = record()
        self.second = record()
        self.second["binding"][1]["selectedPathSha256"] = "revision"
        self.second.update(origin="native_current", decision="allowed", changes=[], run="current")
        for name in ("local_project", "independent", "restore"):
            p = patch.object(closure, name)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)

    def test_capture_inherits_scope_and_supersedes_tag(self):
        self.restore.side_effect = [(self.first, None), (self.first, None), (self.second, None)]
        capture = Mock(return_value=self.second)
        result = closure.examine(self.args, self.first, capture)
        capture.assert_called_once_with(("base", "revision", "R9", "1k", "2k", "A"))
        self.assertEqual(result["runs"], ["a", "current"])
        self.assertEqual(result["counts"]["cleared"], 1)
        self.assertIn("未验证", closure.conclusion(result))

    def test_changed_first_stops_before_capture(self):
        self.restore.return_value = (dict(self.first, reason="changed"), None)
        capture = Mock()
        with self.assertRaises(Incomplete):
            closure.examine(self.args, self.first, capture)
        capture.assert_not_called()

    def test_during_capture(self):
        self.restore.side_effect = [(self.first, None), (dict(self.first, changes=[]), None)]
        with self.assertRaises(Incomplete):
            closure.examine(self.args, self.first, lambda _: self.second)

    def test_no_fallback_to_history(self):
        self.restore.return_value = self.first, None
        with self.assertRaises(Incomplete):
            closure.examine(self.args, self.first, lambda _: dict(self.second, origin="native_replay"))
        self.assertEqual(self.restore.call_count, 1)

    def test_changed_capture(self):
        self.restore.side_effect = [(self.first, None), (self.first, None), (self.second, None)]
        with self.assertRaises(Incomplete):
            closure.examine(self.args, self.first, lambda _: dict(self.second, reason="changed"))

    def test_drc_independent(self):
        ok = [dict(status="pass")]
        d = dict(status="allowed", targetReached=True, drc=[ok, ok, ok])
        self.assertIn("已闭环", closure.conclusion(d))
        for change in (dict(targetReached=False), dict(status="blocked"),
                       dict(drc=[ok, ok, [dict(status="violation")]]), dict(drc=[[], ok, ok])):
            self.assertNotIn("已闭环", closure.conclusion(dict(d, **change)))

    def test_history(self):
        self.restore.side_effect = [(self.first, None), (self.second, None)]
        result = closure.examine(self.args, self.first)
        self.assertEqual(self.restore.call_args.args[0], "history")
        self.assertIn("未重跑", " ".join(closure.overview(result, False)))
