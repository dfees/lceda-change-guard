import unittest
from test_schematic_pair import sample
from eda_pair.goal_language import parse


class LanguageGoal(unittest.TestCase):
    def test_request(self):
        plan = parse("帮我把这个 RC 电路的放电时间调整到 0.72 ms 左右，允许误差 3%，尽量只修改一个元件。", "R1")
        self.assertEqual(plan["values"], ("", "", "0.6984", "0.7416", "", ""))
        self.assertEqual(plan["strategy"], "prefer")

    def test_units(self):
        self.assertEqual(parse("时间常数720us±0%", "C1")["values"][2], "0.72")
        self.assertEqual(parse("截止频率2kHz±5%，搭配R1", "C1")["values"][2], "1900")

    def test_feedback(self):
        p = parse("反馈输出3300mV±5%，搭配R2，参考电压0.8V，双件优化", "R1")
        self.assertEqual(p["values"][:4], ("R2", "0.8", "3.135", "3.465"))
        self.assertEqual(p["strategy"], "joint")

    def test_variation(self):
        p = parse("分压输出1V±5%，输入电压3V，电阻容差1%，输入波动0%，搭配R2", "R1")
        self.assertEqual(p["values"][-2:], ("1", "0"))

    def test_missing(self):
        for text in ("时间常数1ms", "时间常数1±2%", "截止频率10Hz±1%", "放电时间1ms±2%，双件优化",
                     "分压输出2V±1%，搭配R2", "时间常数1ms±5%，电阻容差1%"):
            with self.assertRaises(ValueError):
                parse(text, "R1")

    def test_no_unparsed_instructions(self):
        for tail in ("直接写回","搭配R1","误差2%","允许误差2%","参考电压1V","电阻容差100%","只改一件，双件优化"):
            with self.assertRaises(ValueError):
                parse("时间常数1ms±2%，"+tail, "R1")

    def test_bad_units(self):
        for text in ("时间常数1V±1%","时间常数1ms±100%","时间常数1 2ms±5%","时间常数1MS±5%"):
            with self.assertRaises(ValueError):
                parse(text,"R1")
