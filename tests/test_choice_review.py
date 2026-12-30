import unittest
from test_passive import snapshot
from eda_pair import auto_parts, choice_review, follow, goal_language


class Lock(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","X","Y"))
        self.plan = goal_language.parse("放电时间1.2ms±0%，初始电压5V，功耗上限3mW",None)
        self.refs = ("R1","C1")

    def choose(self,*texts):
        plan = self.plan
        for line in texts:
            plan, _ = follow.refine(plan,self.refs,line)
        return auto_parts.select(self.board,self.refs,plan)

    def test_locked_load(self):
        item, = self.choose("不能修改R1，重新帮我优化")["best"]
        self.assertEqual(item["changes"], {"C1":"120nF"})
        self.assertEqual(item["mW"],"2.5")

    def test_locked_cap(self):
        result = self.choose("锁定C1")
        self.assertEqual(result["decisions"]["margin"]["changes"],{"R1":"12kΩ"})

    def test_none(self):
        result = self.choose("锁定R1","保持C1不变")
        self.assertEqual(result["tested"],0)
        self.assertFalse(result["decisions"])

    def test_joint(self):
        self.plan["strategy"]="joint"
        self.assertFalse(self.choose("锁定C1")["count"])

    def test_invalid(self):
        for line in ("锁定R2","锁定R1并写入","禁止修改R1和C1"):
            with self.assertRaises(ValueError):
                self.choose(line)

    def test_review(self):
        for locked in [("锁定R1",), ("锁定C1","锁定R1")]:
            result = self.choose(*locked)
            data = dict(recommendations=result,unit="ms",board="B",title="放电",path="X",limits=["1.2","1.2"],matched=False)
            text = " ".join(choice_review.review(data))
            self.assertIn("R1",text)
            self.assertIn("未写入",text)
            self.assertIn("未找到可行" if not result["count"] else "比最低值多",text)

    def test_divider(self):
        board = snapshot(("R1","1k","VCC","A"),("R2","1k","GND","A"))
        plan = goal_language.parse("分压输出1V±0%，输入电压3V",None)
        result = auto_parts.select(board,("R1","R2"),dict(plan,locked=("R2",)))
        self.assertEqual(result["best"][0]["changes"],{"R1":"2kΩ"})
