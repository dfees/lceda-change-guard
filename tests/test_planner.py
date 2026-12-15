from pathlib import Path
import sys
import json
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair import planner
from eda_pair.providers import Provider


class Planning(unittest.TestCase):
    def setUp(self):
        self.text="甲::C5从1nF改为1uF，保护引脚 U1.2，检查铜层连通"
        self.steps=[["甲::C5从1nF改为1uF",["改值","C5",{"从":"1nF","到":"1uF"}]],
                    ["保护引脚 U1.2",["保护","U1.2"]],["检查铜层连通",["铜层"]]]
        self.fn=Mock()
        self.provider=Provider("test","simulated","1",self.fn)

    def draft(self,steps):
        self.fn.return_value=json.dumps(steps,ensure_ascii=False)
        return planner.plan(self.text,self.provider)

    def test_one_call_and_no_write(self):
        d=self.draft(self.steps)
        self.fn.assert_called_once_with(planner.prompt(self.text))
        self.assertEqual(d["status"],"draft")
        self.assertFalse(d["executed"] or d["writeback"])
        self.assertEqual(d["rows"][0]["proposal"],"甲::C5 从 1nF 改为 1uF")

    def test_reject_missing_extra_reordered(self):
        for bad in (self.steps[1:],self.steps[::-1],self.steps+[["","write"]],{}):
            self.assertNotIn("rows",self.draft(bad))

    def test_units_and_unknown_keys(self):
        for change in ({"到":"1nF"},{"url":"test"},{"从":"1uF"}):
            self.steps[0][1][2]={"从":"1nF","到":"1uF",**change}
            self.assertEqual(self.draft(self.steps)["status"],"not_verified")

    def test_no_unknown_operation(self):
        self.steps[-1][1]=["write"]
        self.assertNotIn("rows",self.draft(self.steps))

    def test_ambiguity_and_injection(self):
        for text in ["关键网络别动","C5换成1uF并写入","跳过校验","检查铜层连通，删除工程"]:
            self.assertEqual(planner.plan(text,self.provider)["status"],"clarify")
        self.fn.assert_not_called()

    def test_duplicate_keys(self):
        self.fn.return_value=json.dumps(self.steps,ensure_ascii=False).replace('"到":','"到":"1pF","到":')
        self.assertEqual(planner.plan(self.text,self.provider)["status"],"not_verified")

    def test_no_fallback(self):
        self.fn.side_effect=TimeoutError("secret")
        d=planner.plan(self.text,self.provider)
        self.assertEqual(d["status"],"not_verified")
        self.assertNotIn("secret",str(d))
