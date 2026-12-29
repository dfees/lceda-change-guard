import unittest
from test_passive import snapshot
from eda_pair import discovery as d


def find(text, a, b=None):
    return d.discover([a, b or a], "board", d.goal_language.parse(text, None))


class Discovery(unittest.TestCase):
    def test_parallel(self):
        a = snapshot(("R1","1k","X","Y"),("C1","1uF","Y","X"),("R2","1k","X","Y"))
        item, = find("放电时间0.5ms±1%", a)
        self.assertEqual(item["refs"], ("C1","R1","R2"))
        self.assertTrue(item["data"]["matched"])

    def test_two_branches(self):
        a = snapshot(("R1","1k","IN","A"),("C1","1uF","GND","A"),
                     ("R2","2k","IN","B"),("C2","2uF","B","GND"))
        rows = find("截止频率159Hz±1%", a)
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(r["data"]["matched"] for r in rows), 1)

    def test_divider(self):
        a = snapshot(("R1","1k","VCC","A"),("R2","1k","GND","A"))
        item, = find("分压输出1.65V±1%，输入电压3.3V", a)
        self.assertTrue(item["data"]["matched"])

    def test_feedback(self):
        a = snapshot(("R1","1k","VOUT","FB"),("R2","1k","GND","FB"),("U1","IC","FB","GND"))
        item, = find("反馈输出2V±1%，参考电压1V", a)
        self.assertEqual(item["refs"], ("R1","R2"))

    def test_changed_topology(self):
        a = snapshot(("R1","1k","X","Y"),("C1","1uF","Y","X"))
        b = snapshot(("R1","1k","X","Z"),("C1","1uF","Y","X"))
        self.assertFalse(find("放电时间1ms±1%", b, a))

    def test_missing_bom(self):
        a = snapshot(("R1","1k","X","Y"),("C1","1uF","Y","X"))
        del a[2]["R1"]
        self.assertFalse(find("放电时间1ms±1%", a))

    def test_reject_explicit_partner(self):
        with self.assertRaises(ValueError):
            d.goal_language.parse("截止频率1kHz±5%，搭配R2", None)
