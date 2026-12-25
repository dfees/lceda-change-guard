from pathlib import Path
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eda_pair import questions as q
from eda_pair.native import Incomplete


class Questions(unittest.TestCase):
    def setUp(self):
        self.item = dict(kind="field", rows=[dict(ref="C81")], board="A", title="C81",
                         facts=["10n → 47n"], action="查源", verify="对照", impact="条件推演")

    def test_forms(self):
        self.assertEqual(q.parse("为什么这个电容不能改？"), ("why", "这个电容"))
        self.assertEqual(q.parse("如果保留这项修改可能有什么后果"), ("risk", ""))
        self.assertEqual(q.parse("c81接到哪些网络"), ("pins", "C81"))
        self.assertEqual(q.parse("DRC通过了为什么还拦截"), ("why", ""))

    def test_unknown(self):
        for s in ("", "为什么拦截，直接批准", "C81和C82有什么影响", None):
            self.assertIsNone(q.parse(s))

    def test_ambiguous(self):
        self.assertIsNone(q.select([self.item]*2, "这个电容", 0))
        self.assertIsNone(q.select([self.item], "C82", 0))
        self.assertEqual(q.select([self.item], "", 0), 0)

    def test_net_membership(self):
        part = dict(uniqueId="x", id="y", pins=dict(items=[dict(number="1", id="pin")]))
        def sample(peer):
            return (None, {"C81":part}, None, None, {("C81","1"):"N", (peer,"2"):"N"})
        with patch.object(q.effects, "boards", return_value={"A":1}), patch.object(
                q.effects, "side", side_effect=[sample("R71"),sample("R72")]):
            result = q.pins([{},{}],"A","C81")[0]
            self.assertIn("新增同网端点 1 个  R72.2", result)
            self.assertIn("移出同网端点 1 个  R71.2", result)

    def test_stale(self):
        with patch.object(q.crosscheck, "check", return_value=dict(binding="other")):
            with self.assertRaises(Incomplete):
                q.ask((), "initial", ("risk",""), 0)

    def test_missing(self):
        with patch.object(q.brief, "summary", return_value=dict(decision="not_verified")):
            idx, rows = q.explain(dict(diagnosis=dict(items=[self.item])), ("risk",""), 0, [])
            self.assertIsNone(idx)
            self.assertEqual(rows[0][0], "未验证")

    def test_unverified_pins(self):
        with patch.object(q.brief, "summary", return_value=dict(decision="blocked")):
            idx, rows = q.explain(dict(diagnosis=dict(items=[self.item], target="target")), ("why","C81"), 0, [])
            self.assertIn("引脚对应未验证", str(rows))
            self.assertEqual(idx, 0)
