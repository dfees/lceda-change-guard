"""Exercise UI invalidation and cancellation without project files."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

try:
    import tkinter as tk
except ImportError:
    tk = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@unittest.skipUnless(tk and sys.platform == "win32", "Windows Tk required")
class BriefViewTests(unittest.TestCase):
    def setUp(self):
        from eda_pair.revision_app import RevisionApp
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.close)
        self.app = RevisionApp(self.root)
        self.p = self.app.pair
        self.report = dict(origin="native_replay", decision="blocked", reason="test",
                           drc=[[dict(status="pass")]]*2, changes=[], writeback=False,
                           scope="schematic_only", wholeBoard="not_verified",
                           run="synthetic", permission={"ref":"R33"})
        self.p.show(self.report)
        self.data = dict(report=self.report, binding="bound", boards=[
            dict(board="X", logical=False, copper=False, status="not_verified", rows=[], gap="缺证据")])

    def close(self):
        for callback in self.root.tk.call("after", "info"):
            self.root.after_cancel(callback)
        self.root.destroy()

    def preview(self):
        with patch.object(self.app, "start") as start:
            self.p.brief_button.invoke()
            start.call_args.args[1](self.data, None)
        return self.p.brief

    def test_edit_closes_preview_and_discards_export(self):
        view = self.preview()
        with patch.object(self.app, "start") as start, patch("eda_pair.brief.save") as save:
            view.save.invoke()
            self.p.vars["new"].set("5k")
            self.assertFalse(view.window.winfo_exists())
            start.call_args.args[1]("stale", None)
            save.assert_not_called()
        self.assertTrue(self.p.brief_button.instate(["disabled"]))
        self.assertIsNone(self.p.last)

    def test_close_cancels_pending_export(self):
        view = self.preview()
        with patch.object(self.app, "start") as start, patch("eda_pair.brief.save") as save:
            view.save.invoke()
            view.window.destroy()
            start.call_args.args[1]("stale", None)
            save.assert_not_called()

    def test_invalid_export_evidence_clears_old_decision(self):
        view = self.preview()
        with patch.object(self.app, "start") as start, patch("eda_pair.brief.save") as save:
            view.save.invoke()
            start.call_args.args[1](None, ValueError("changed"))
            save.assert_not_called()
        self.assertEqual(self.p.verdict["text"], "未验证")
        self.assertIsNone(self.p.last)

    def test_diagnosis_requires_same_binding_and_current_inputs(self):
        view = self.preview()
        with patch.object(self.app, "start") as start, patch("eda_pair.diagnosis_view.check",
                                                            return_value={"binding":"other"}):
            view.explain.invoke()
            task, callback, _ = start.call_args.args
            with self.assertRaises(ValueError):
                task()
            callback(None, ValueError("changed"))
        self.assertIsNone(self.p.last)
        self.assertIsNone(view.diagnosis)

    def test_closed_brief_drops_pending_diagnosis(self):
        view = self.preview()
        with patch.object(self.app, "start") as start:
            view.explain.invoke()
            view.window.destroy()
            start.call_args.args[1]({"items":[]}, None)
        self.assertIsNone(view.diagnosis)

    def open_panel(self):
        view = self.preview()
        item = dict(kind="review", title="复核", board="X", facts=[], rows=[],
                    impact="", action="", verify="")
        with patch.object(self.app, "start") as start:
            view.explain.invoke()
            start.call_args.args[1](dict(target="test", items=[item]), None)
        return view.diagnosis

    def test_late_reply_is_dropped(self):
        panel = self.open_panel()
        with patch.object(self.app, "start") as start:
            panel.agent.invoke()
            self.p.vars["new"].set("6k")
            start.call_args.args[1]({"binding": "bound"}, None)
        self.assertFalse(panel.window.winfo_exists())
        self.assertEqual(panel.timeline.total, 0)
        self.assertIsNone(self.p.last)

    def test_history_binding_mismatch_invalidates(self):
        panel = self.open_panel()
        with patch.object(self.app, "start") as start:
            panel.agent.invoke()
            start.call_args.args[1]({"binding": "changed"}, None)
        self.assertFalse(panel.window.winfo_exists())
        self.assertIsNone(self.p.last)
        self.assertEqual(panel.timeline.total, 0)


@unittest.skipUnless(tk, "Tk module required")
class FocusTests(unittest.TestCase):
    def setUp(self):
        from eda_pair.diagnosis_view import answer_evidence
        self.focus = answer_evidence
        part = dict(area="component", ref="C81", field="value", before="10n", after="33n", page="A")
        self.rows = [part, dict(part, area="bom", field="Value")]
        self.data = dict(items=[dict(kind="field", rows=self.rows, board="Alpha", impact="条件影响")])
        self.report = dict(status="review", answers=dict(fields="keep"))

    def test_focus(self):
        lines = self.focus(self.data, self.report)
        self.assertIn("Alpha / C81", lines[0])
        self.assertIn("10n → 33n", lines[0])
        self.assertIn("BOM 改值一致", lines[0])
        self.assertIn("冲突", lines[0])
        self.assertEqual(lines[1], "条件影响")

    def test_unknown_and_unanswered(self):
        for report in (dict(self.report, status="not_verified"), dict(self.report, answers={})):
            self.assertFalse(self.focus(self.data, report))

    def test_ambiguous_bom(self):
        self.rows.append(self.rows[1])
        self.assertIn("未取得唯一", self.focus(self.data, self.report)[0])
        del self.rows[1:]
        self.assertIn("未取得唯一", self.focus(self.data, self.report)[0])

    def test_other_value_not_equated(self):
        self.rows[1]["after"] = "330n"
        self.report["answers"]["fields"] = "planned"
        line = self.focus(self.data, self.report)[0]
        self.assertIn("另记", line)
        self.assertIn("超出许可", line)
