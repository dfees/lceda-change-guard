import copy
import unittest
from test_passive import snapshot
from eda_pair import auto_parts, goal_language, relief, follow


class Relief(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","X","Y"))
        self.refs = ("R1","C1")

    def options(self, text, **kw):
        plan = dict(goal_language.parse(text,None), **kw)
        result = auto_parts.select(self.board,self.refs,plan)
        before = copy.deepcopy((self.board, plan, result))
        options = relief.explore(self.board,self.refs,plan,result)
        self.assertEqual(before,(self.board,plan,result))
        return options

    def test_power_and_unlock(self):
        power, unlock, joint = self.options("放电时间1.2ms±0%，初始电压5V，功耗上限2.5mW",
                                            locked=("R1",), strict=True)
        self.assertEqual(power["example"]["changes"],{"C1":"120nF"})
        self.assertEqual(unlock["example"]["changes"],{"R1":"12kΩ"})
        self.assertIsNone(joint["example"])

    def test_no_combined_unlock(self):
        a,b,joint = self.options("放电时间1.1ms±0%",locked=self.refs)
        self.assertTrue(a["count"])
        self.assertFalse(b["count"] or joint["count"])
        self.assertEqual(a["locked"],("C1",))

    def test_joint(self):
        joint, = self.options("放电时间1.65ms±0%")
        self.assertEqual(len(joint["example"]["changes"]),2)

    def test_no_repeat(self):
        self.assertEqual(self.options("放电时间1000ms±0%，优先改一件"),[])

    def test_feasible(self):
        with self.assertRaises(ValueError):
            self.options("放电时间1.1ms±0%")

    def test_request(self):
        self.assertEqual(follow.refine({},self.refs,"如何解围？"),({},"relief"))
        with self.assertRaises(ValueError):
            follow.refine({},self.refs,"如何解围并自动应用")

    def test_single(self):
        a,b = self.options("放电时间1.2ms±0%，双件优化",locked=("R1",))
        self.assertTrue(b["count"])
        self.assertEqual(b["locked"],("R1",))
