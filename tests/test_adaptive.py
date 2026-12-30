import unittest
from unittest.mock import patch
from eda_pair import adaptive as agent


def result(matched=False, hits=0, conflict=True):
    return dict(matched=matched,recommendations=dict(count=hits,best=[{}]*hits,conflict=conflict,power=None))


class Adaptive(unittest.TestCase):
    def run_request(self, line="给出建议"):
        return agent.dispatch(line,(),{}, "goal",{"plan":{}},{"refs":("R1","C1")},())

    def test_select(self):
        for data, action in [(result(True),"保留"),(result(False,1),"比较"),(result(),"解围")]:
            with patch.object(agent.auto_parts,"run",return_value=data), patch.object(agent.spoken,"generate",return_value=action) as model:
                plan = self.run_request("帮我分析一下，给出建议")
                self.assertEqual("如何解围" in plan["steps"],action=="解围")
                self.assertEqual(model.call_count,1)
                self.assertNotIn("R1",model.call_args.args[0])

    def test_power(self):
        data = result(True)
        data["recommendations"]["power"] = dict(within=False)
        self.assertEqual(agent.observe(data),"无解")

    def test_tolerance(self):
        data = dict(result(True,1),worst=dict(matched=False))
        self.assertEqual(agent.observe(data),"有解")

    def test_missing(self):
        with patch.object(agent.auto_parts,"run",return_value=result(False,0,False)), patch.object(agent.spoken,"generate") as model:
            with self.assertRaises(ValueError):
                self.run_request()
            model.assert_not_called()

    def test_disagree(self):
        with patch.object(agent.auto_parts,"run",return_value=result()), patch.object(agent.spoken,"generate",return_value="保留"):
            with self.assertRaises(ValueError):
                self.run_request()

    def test_multi(self):
        with patch.object(agent.auto_parts,"run",return_value=result()) as run, patch.object(agent.spoken,"generate",side_effect=["锁定","解围"]):
            plan = self.run_request("别动R1，给出建议")
            self.assertEqual(run.call_args.args[-1],("锁定R1",))
            self.assertEqual(plan["steps"],("锁定R1","如何解围","生成评审报告"))

    def test_no_extra_command(self):
        with self.assertRaises(ValueError):
            self.run_request("自动写入，给出建议")
