"""Windows Tk interaction tests. No project data or model calls."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import tkinter as tk
except ImportError:
    tk = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@unittest.skipUnless(tk and sys.platform == "win32", "Windows Tk required")
class DesktopTests(unittest.TestCase):
    def setUp(self):
        from eda_pair.revision_app import RevisionApp
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.close)
        self.args = ("one/a.eprj3", "two/b.eprj3", "R33", "3k", "4k", "")
        self.app = RevisionApp(self.root, cases={
            "对照": lambda: (self.args, "a"*12), "缺记录": lambda: (self.args, None)})
        self.p = self.app.pair
        self.nav = self.app.replays.options

    def close(self):
        for callback in self.root.tk.call("after", "info"):
            self.root.after_cancel(callback)
        self.root.destroy()

    def test_return_preserves_draft_without_restoring_a_verdict(self):
        self.p.vars["old"].set("5k")
        self.p.pcb_switch.invoke()
        with patch.object(self.p, "submit") as submit:
            self.nav.buttons["对照"].invoke()
            submit.assert_called_once_with(saved="a"*12)
        self.assertEqual(self.p.inputs(), self.args)
        self.assertTrue(self.p.compare.instate(["disabled"]))
        self.app.replays.back.invoke()
        self.assertEqual(self.p.vars["old"].get(), "5k")
        self.assertTrue(self.p.placement.get())
        self.assertFalse(self.p.pcb_switch.instate(["disabled"]))
        self.assertIsNone(self.p.last)

    def test_no_fallback_to_live_comparison_or_stale_result(self):
        self.p.last = {"decision": "allowed"}
        with patch.object(self.p, "submit") as submit:
            self.nav.buttons["缺记录"].invoke()
            self.p.compare.invoke()
            submit.assert_not_called()
        self.assertIsNone(self.p.last)
        self.assertEqual(self.p.verdict["text"], "未验证")
        self.assertTrue(self.p.assist.instate(["disabled"]))

    def test_busy_disables_switching(self):
        self.app.busy = True
        self.app.controls()
        self.nav.buttons["对照"].invoke()
        self.assertEqual(self.nav.selected, "")
        self.assertEqual(self.p.inputs(), ("",)*6)

    def test_selected_values_and_scope_invalidation(self):
        rows = [dict(area="component", ref=ref, field="Value", before="3k",
                     after="4k", classification="outside") for ref in ("R33", "R34")]
        self.p.show(dict(run="synthetic", origin="native_replay", decision="blocked",
                         changes=rows, reason="test", drc=[[{"status":"pass"}]]*2))
        self.assertIn("历史", self.p.origin["text"])
        strip = self.p.focus_strip
        strip.step(1)
        self.root.update()
        self.assertEqual([c["text"] for c in strip.cells], ["R34", "3k", "4k"])
        self.p.pcb_switch.invoke()
        self.assertFalse(strip.winfo_manager())
        self.assertIsNone(self.p.last)
        self.assertEqual(self.p.verdict["text"], "未验证")

    def test_missing_copper_is_not_zero_changes(self):
        from eda_pair.zone_view import ZoneView
        view = ZoneView(self.root, {}, "example")
        view.window.withdraw()
        view.layers.buttons["2"].invoke()
        self.assertEqual(view.values[0].get(), "2")
        self.assertIsNone(view.current)
        self.assertTrue(view.button.instate(["disabled"]))
        for widget in (view.before, view.after):
            self.assertIn("未验证", widget["text"])
