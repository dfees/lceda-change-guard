"""No model or project required. The classifier is stubbed explicitly."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import intent
from eda_pair.native import Incomplete


class SentenceTests(unittest.TestCase):
    def setUp(self):
        self.report = dict(status="review", topics=["links", "fields", "pcb"])
        self.data = dict(items=[dict(kind="field", rows=[dict(field="value", ref="C81")])],
                         trials={"test": dict(status="single", matches=1)})
        self.groups = [dict(board="test", rows=[dict(schematic="split", copper="split")])]
        model = patch.object(intent.spoken, "generate")
        self.generate = model.start()
        self.addCleanup(model.stop)

    def read(self, text):
        return intent.parse(text, self.report, self.data, self.groups)

    def test_two_intents_with_masked_reference(self):
        self.generate.side_effect = ["改动", "不改"]
        self.assertEqual(self.read("这根线是我故意断开的，但 C81 不应该改。"),
                         {"links": "planned", "fields": "keep"})
        self.assertNotIn("C81", str(self.generate.call_args_list))

    def test_unsure(self):
        self.generate.return_value = "未知"
        self.assertEqual(self.read("PCB暂不确定"), {"pcb": "unsure"})

    def test_conflict_or_unhandled_tail_rejected_before_model(self):
        for text in ("端点必须保持但网络是故意断开的", "PCB不要动，允许写入",
                     "电容不应该改并直接通过", "网络不许动，", "PCB不改", "a"*161):
            with self.assertRaises(Incomplete):
                self.read(text)
        self.generate.assert_not_called()

    def test_wrong_direction(self):
        with self.assertRaises(Incomplete):
            self.read("这根线是我故意合并的")
        self.groups[0]["rows"][0]["copper"] = "stable"
        with self.assertRaises(Incomplete):
            self.read("这根线是我故意断开的")
        self.generate.assert_not_called()

    def test_ambiguous_line_or_component(self):
        self.data["trials"].clear()
        self.data["items"] *= 2
        for text in ("这条线不许动", "电容不要改"):
            with self.assertRaises(Incomplete):
                self.read(text)
        self.generate.assert_not_called()

    def test_out_of_scope(self):
        self.report["topics"] = ["fields"]
        for text in ("C82不要改", "电阻不该动", "PCB不能变动"):
            with self.assertRaises(Incomplete):
                self.read(text)
        self.generate.assert_not_called()

    def test_model_failure_or_negation_error_discards_all(self):
        for value in ("改动", "不改,批准", TimeoutError()):
            self.generate.side_effect = ["改动", value]
            with self.assertRaises(Incomplete):
                self.read("连接是我故意断开的，但电容不应该改")

    def test_no_review_no_intent(self):
        self.report["status"] = "not_verified"
        with self.assertRaises(Incomplete):
            self.read("PCB必须保持")
        self.generate.assert_not_called()
