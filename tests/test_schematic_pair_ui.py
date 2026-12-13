"""Synthetic Tk state regression. No native session or project files needed."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

try:
    import tkinter as tk
except ImportError:
    tk = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@unittest.skipUnless(tk and sys.platform == "win32", "Requires Windows Tk")
class PairInputTests(unittest.TestCase):
    def setUp(self):
        from eda_pair.revision_app import RevisionApp
        try:
            self.window = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.window.withdraw()
        self.addCleanup(self.close)
        self.app = RevisionApp(self.window)
        self.pane = self.app.pair
        for var, value in zip(self.pane.vars.values(), ("a/demo.eprj3", "b/demo.eprj3", "R33", "3k", "4k")):
            var.set(value)

    def close(self):
        self.pane.progress.stop()
        for callback in self.window.tk.call("after", "info"):
            self.window.after_cancel(callback)
        self.window.destroy()

    def test_worker_result_returns_and_stale_result_is_discarded(self):
        from time import monotonic, sleep

        def drain():
            end = monotonic() + 3
            while self.app.busy and monotonic() < end:
                self.window.update()
                sleep(.01)
            self.assertFalse(self.app.busy, "Tk did not deliver the completed worker result")

        report = {"run":"synthetic", "decision":"blocked", "reason":"synthetic",
                  "drc":[[{"status":"pass"}], [{"status":"pass"}]], "changes":[]}
        with patch("eda_pair.pair_pane.invoke", return_value=report):
            self.pane.compare.invoke()
            drain()
            self.assertEqual(self.pane.verdict["text"], "拦截")
            self.assertFalse(self.pane.compare.instate(["disabled"]))
            self.pane.compare.invoke()
            self.pane.vars["ref"].set("R35")
            drain()
            self.assertIsNone(self.pane.last)
            self.assertEqual(self.pane.verdict["text"], "未验证")
            self.assertFalse(self.pane.table.get_children())

    def test_same_path_never_ready_or_started(self):
        self.assertIn("准备就绪", self.pane.message["text"])
        for name in ("a/demo.eprj3", r"A\demo.eprj3"):
            with self.subTest(path=name), patch.object(self.app, "start") as start:
                self.pane.vars["after"].set(name)
                hint = self.pane.message["text"]
                self.pane.compare.invoke()
                start.assert_not_called()
                self.assertIn("不同", hint)
                self.assertEqual(self.pane.verdict["text"], "未验证")

    def test_cancel_keeps_result_and_edit_clears_it(self):
        for decision in ("allowed", "blocked"):
            with self.subTest(decision=decision):
                self.pane.vars["new"].set("4k")
                report = {"run": "synthetic", "decision": decision, "reason": "synthetic",
                          "drc": [[{"status": "pass"}], [{"status": "pass"}]],
                          "changes": [{"area": "component", "ref": "R33", "field": "value",
                                       "before": "3k", "after": "4k",
                                       "classification": "permitted" if decision == "allowed" else "outside"}]}
                self.pane.show(report)
                version = self.pane.version
                with patch("tkinter.filedialog.askopenfilename", return_value=""):
                    self.pane.pick("after")
                self.assertIs(self.pane.last, report)
                self.assertEqual(self.pane.version, version)
                self.pane.entries["new"].delete(0, "end")
                self.assertIsNone(self.pane.last)
                self.assertEqual(self.pane.verdict["text"], "未验证")
                self.assertEqual(self.pane.drc["text"].count("未运行"), 2)
                self.assertFalse(self.pane.table.get_children())
                self.assertNotIn("synthetic", self.app.status.get())
