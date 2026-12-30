import unittest
from unittest.mock import patch
from eda_pair import choice_agent as agent, goal_language


class Agent(unittest.TestCase):
    def setUp(self):
        self.base = goal_language.parse("放电时间1ms±2%，初始电压5V，功耗上限5mW",None)
        self.refs = ("R1","C1")

    def plan(self, text, history=()):
        return agent.plan(text,self.base,self.refs,history)

    def test_bind(self):
        with patch.object(agent.spoken,"generate",side_effect=["评审","锁定","功耗","解围"]):
            route = self.plan("生成评审报告，别动R1，功耗低于3mW，诊断冲突")
        self.assertEqual(route["steps"],("锁定R1","功耗低于3mW","如何解围","生成评审报告"))
        self.assertNotIn("locked",self.base)

    def test_invalid(self):
        with patch.object(agent.spoken,"generate") as gen:
            for t in ("锁定R1，执行写回","锁定C2","功耗低于8mW","功耗低于2 3mW","性能优先，优先复用BOM","别动R1，别动R1","放宽一点"):
                with self.assertRaises(ValueError):
                    self.plan(t)
            gen.assert_not_called()

    def test_history(self):
        with self.assertRaises(ValueError):
            self.plan("功耗低于3mW",("功耗低于2mW",))

    def test_disagree(self):
        for bad in ("锁定","生成报告","功耗低于1mW","", "澄清"):
            with patch.object(agent.spoken,"generate",side_effect=["锁定",bad]):
                with self.assertRaises(ValueError):
                    self.plan("锁定C1，功耗低于2mW")

    def test_fail_closed(self):
        with patch.object(agent.spoken,"generate",side_effect=TimeoutError()):
            with self.assertRaises(ValueError):
                self.plan("生成评审报告")

    def test_no_project_content(self):
        with patch.object(agent.spoken,"generate",return_value="复用") as gen:
            self.plan("尽量不增加新物料",("锁定C1",))
            self.assertNotIn("C1",gen.call_args.args[0])
