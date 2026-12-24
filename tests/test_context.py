"""Synthetic history only, without model weights or design files."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import context
from eda_pair.native import Incomplete


def record(**answers):
    return dict(binding="a", status="review", topics=["pcb", "links", "fields"], answers=answers)


class ContextTests(unittest.TestCase):
    def test_single_change(self):
        previous = record(links="keep")
        current = record(links="keep", pcb="planned")
        text, choices, _ = context.resolve("刚才说错了，上一项改为暂不确定", [previous, current])
        self.assertEqual(text, "PCB暂不确定")
        self.assertFalse(choices)

    def test_multi_change_must_ask(self):
        a, b = record(), record(links="keep", pcb="planned")
        text, choices, pos = context.resolve("上一项不能改", [a, b])
        self.assertIsNone(text)
        self.assertEqual(pos, 1)
        self.assertEqual(choices["links"], "连接不能改")
        self.assertEqual(len(choices), 3)

    def test_unspecified_subject_preserves_other_clause(self):
        text, options, pos = context.resolve("器件不能改，但它应该不变", [record()])
        self.assertIsNone(text)
        self.assertEqual(pos, 2)
        self.assertEqual(options["pcb"], "器件不能改，PCB应该不变")

    def test_no_stale_context(self):
        now = record(pcb="keep")
        for earlier in (dict(record(), binding="other"), dict(record(), status="not_verified"), now):
            self.assertIsNone(context.prior([earlier, now]))
        self.assertIsNone(context.prior([now, record()]))

    def test_malformed_text(self):
        for raw in ("更正一下，", "C1 2不要动", "PCB不动\n别改", "x"*161):
            with self.assertRaises(Incomplete):
                context.resolve(raw, [record()])

    def test_explicit_subject_wins(self):
        value, choices, _ = context.resolve("更正：连接必须保持", [record(), record(pcb="planned")])
        self.assertEqual(value, "连接必须保持")
        self.assertFalse(choices)

    def test_preview_names_actual_component(self):
        data = dict(items=[dict(kind="field", board="Example", rows=[dict(ref="R91")])])
        line = context.changes(dict(fields="keep"), record(fields="planned"), data)
        self.assertIn("Example / R91", line)
        self.assertIn("有意修改 → 应保持原值", line)
