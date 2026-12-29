import unittest
from unittest.mock import patch
from test_passive import snapshot
from eda_pair import auto_parts as auto, goal_language


class AutoParts(unittest.TestCase):
    def setUp(self):
        self.board = snapshot(("R1","10k","X","Y"),("C1","100nF","Y","X"))

    def choose(self, text):
        return auto.select(self.board, ("C1","R1"), goal_language.parse(text, None))

    def test_default_does_not_expand(self):
        result = self.choose("放电时间1.65ms±0%")
        self.assertFalse(result["joint"])
        self.assertFalse(result["best"])

    def test_fallback(self):
        result = self.choose("放电时间1.65ms±0%，尽量只修改一个元件")
        self.assertEqual(len(result["steps"]), 2)
        self.assertEqual(result["best"][0]["nominal"], "1.65")
        self.assertEqual(set(result["best"][0]["changes"]), {"C1","R1"})
        self.assertEqual(self.board[1]["R1"]["value"], "10k")

    def test_stop_after_single(self):
        result = self.choose("放电时间1.1ms±0%，优先改一件")
        self.assertEqual(len(result["steps"]), 1)
        self.assertEqual(result["best"][0]["changes"], {"R1":"11kΩ"})

    def test_joint_only(self):
        result = self.choose("放电时间1.65ms±1%，双件优化")
        self.assertTrue(result["joint"])
        self.assertEqual(len(result["steps"]), 1)
        self.assertTrue(all(len(item["changes"]) == 2 for item in result["best"]))

    def test_all_refs(self):
        result = self.choose("放电时间1.2ms±0%")
        self.assertEqual([list(item["changes"]) for item in result["best"]], [["C1"], ["R1"]])

    def test_worst_case(self):
        self.assertFalse(self.choose("放电时间1.2ms±1%，电阻容差1%，电容容差1%")["best"])

    def test_scope(self):
        with self.assertRaises(ValueError):
            auto.select(self.board, tuple(range(7)), goal_language.parse("放电时间1ms±1%", None))

    def test_revalidate(self):
        with patch.object(auto.discovery, "scan", return_value=({"found":[]}, {})):
            for previous in (None, {"found":[]}):
                with self.assertRaises(ValueError):
                    auto.run((), {}, "", previous, {})

    def test_divider_orientation(self):
        board = snapshot(("R1","1k","VCC","A"),("R2","1k","GND","A"))
        plan = goal_language.parse("分压输出1V±0%，输入电压3V", None)
        choices = auto.select(board, ("R1","R2"), plan)["best"]
        self.assertEqual(choices[0]["changes"], {"R1":"2kΩ"})
