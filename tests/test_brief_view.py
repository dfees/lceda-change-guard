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
