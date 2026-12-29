import unittest
from test_passive import snapshot
from eda_pair import auto_parts, goal_language, discovery, branch_power


def parse(text):
    return goal_language.parse(text, None)


class Power(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","X","Y"))
        self.text = "放电时间1.2ms±0%，初始电压5V，功耗上限"

    def test_limit_filters_cap(self):
        plan = parse(self.text+"2.1mW，优先复用BOM")
        result = auto_parts.select(self.board, ("C1","R1"), plan)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["best"][0]["changes"], {"R1":"12kΩ"})
        self.assertFalse(result["power"]["within"])

    def test_preview_boundary(self):
        item, = discovery.discover([self.board]*2, "board", parse(self.text+"2.5mW"))
        self.assertTrue(item["data"]["power"]["within"])
        self.assertFalse(item["data"]["matched"])

    def test_divider(self):
        s = snapshot(("R1","1k","VCC","A"),("R2","1k","GND","A"))
        plan = parse("分压输出1V±5%，输入电压2V，输入波动10%，电阻容差10%，功耗上限2.5mW")
        check, data = branch_power.budget(s, ("R1","R2"), plan)
        self.assertFalse(data["within"])
        self.assertAlmostEqual(float(data["mW"]), 4.84/1.8)
        self.assertTrue(check({"R1":2000})["within"])

    def test_parallel(self):
        s = snapshot(("R1","10k","X","Y"),("R2","10k","X","Y"),("C1","100nF","X","Y"))
        plan = parse(self.text+"5mW，电阻容差1%，电容容差2%")
        _, data = branch_power.budget(s, ("R1","R2","C1"), plan)
        self.assertAlmostEqual(float(data["mW"]), 5/0.99)
        self.assertFalse(data["within"])

    def test_fallback_power(self):
        result = auto_parts.select(self.board, ("C1","R1"), parse(self.text+"1.5mW，优先改一件"))
        self.assertTrue(result["joint"] and result["count"])
        self.assertTrue(all(float(k["mW"]) <= 1.5 for k in result["best"]))

    def test_reject(self):
        for text in ("截止频率100Hz±2%，功耗上限1mW","放电时间1ms±1%，功耗上限1mW",
                     "放电时间1ms±1%，初始电压5V",self.text+"0mW", self.text+"2V",
                     self.text+"1mW，支路功耗上限2mW", "分压输出1V±1%，输入电压2V，初始电压2V，功耗上限1mW"):
            with self.assertRaises(ValueError):
                parse(text)
