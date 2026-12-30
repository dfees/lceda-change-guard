import unittest
from test_passive import snapshot
from eda_pair import follow, branch_power, goal_language, auto_parts


class Refine(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","X","Y"))
        self.plan = goal_language.parse("放电时间1ms±20%，初始电压5V，功耗上限5mW，优先复用BOM", None)
        self.refs = ("R1","C1")

    def test_strict(self):
        plan, _ = follow.refine(self.plan,self.refs,"保持功耗低于2.5mW，再寻找裕量最大的方案")
        self.assertFalse(plan["reuse"])
        self.assertFalse(branch_power.budget(self.board,self.refs,plan)[1]["within"])
        self.assertEqual(self.plan["limit"], "5")
        with self.assertRaises(ValueError):
            follow.refine(plan,self.refs,"功耗不超过2.5mW")

    def test_inclusive(self):
        plan, _ = follow.refine(self.plan,self.refs,"功耗不超过2.5 mW")
        self.assertTrue(branch_power.budget(self.board,self.refs,plan)[1]["within"])

    def test_number(self):
        plan, name = follow.refine(self.plan,self.refs,"为什么不推荐第二个方案？")
        self.assertEqual(name, "复用优先")
        data = dict(recommendations=auto_parts.select(self.board,self.refs,plan),unit="ms")
        self.assertIn("未找到",follow.answer(data,name))

    def test_reject(self):
        for text in ("功耗低于6mW","功耗低于2mW并写入","解释第四个方案","功耗低于2 3mW","功耗低于0mW"):
            with self.assertRaises(ValueError):
                follow.refine(self.plan,self.refs,text)

    def test_switch(self):
        plan, _ = follow.refine(self.plan,self.refs,"功耗低于3mW")
        plan, _ = follow.refine(plan,self.refs,"性能优先")
        self.assertTrue(plan["strict"])
        self.assertEqual(plan["limit"], "3")
        self.assertFalse(plan["reuse"])

    def test_missing(self):
        with self.assertRaises(ValueError):
            follow.refine(dict(mode="parallel"),self.refs,"功耗低于3mW")
