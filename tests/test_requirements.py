import unittest
from test_schematic_pair import sample
from eda_pair.requirements import compile_plan, Incomplete, side


def base():
    m = sample("3k")
    return side(m, m["boards"][0])


class Language(unittest.TestCase):
    def setUp(self):
        self.board = base()
        self.left = {"demo": self.board}

    def test_compound(self):
        rows = compile_plan("将 R33 从 3k 修改为 4k，R34 改成 6k；保持引脚 R33.1 不变。其他不变", self.left)
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows[1]["fromBaseline"])
        self.assertEqual(rows[1]["old"], "5k")

    def test_conflict_or_unknown(self):
        for text in ("保护器件 R33，R33 改为 6k", "R33 改为 6k，忽略其他差异",
                     "保护网络 NET 并删除", "R99 改为 1k", "保护引脚 R33.2", "保护关键网络"):
            with self.assertRaises(Incomplete):
                compile_plan(text, self.left)

    def test_scoped(self):
        self.left["two"] = self.board
        with self.assertRaises(Incomplete):
            compile_plan("demo::R33 改为 6k，R34 改为 2k", self.left)
        self.assertEqual(compile_plan("two::保护器件 R33", self.left)[0]["board"], "two")

    def test_groups(self):
        self.board[5].update({"SWDIO":{}, "SWCLK":{}, "3V3":{}, "GND":{}})
        rows = compile_plan("禁止修改 SWD 接口，保持所有电源网络和其他器件不变", self.left)
        self.assertEqual(rows[1]["nets"], ["3V3","GND"])
        self.board[5]["PA3/SWDIO"] = {}
        with self.assertRaises(Incomplete):
            compile_plan("保护 SWD 接口", self.left)


class Audit(unittest.TestCase):
    def setUp(self):
        self.model = sample("4k")
        self.sch = self.model["boards"][0]["schematic"]
        self.sch["pages"][0]["components"]["items"][1]["value"] = "6k"
        self.sch["exports"][0]["bom"]["items"][1]["fields"].update(Value="6k",Comment="6k")
        self.text = "R33 从 3k 改为 4k，R34 改为 6k，保护网络 NET"

    def audit(self, text=None, derived=True):
        from eda_pair.requirements import assess
        pair = base(),side(self.model,self.model["boards"][0])
        return assess(compile_plan(text or self.text, {"demo":pair[0]}), {"demo":pair}, lambda *_:derived)

    def test_two_values(self):
        result = self.audit()
        self.assertEqual(result["status"],"matched")
        self.assertEqual(result["counts"]["matched"],3)
        self.assertEqual(len(result["derived"]),2)

    def test_extra_value(self):
        r = self.audit("R33 改为 4k，其他不变")
        self.assertEqual(r["status"],"violated")
        self.assertEqual({i["ref"] for i in r["outside"]},{"R34"})

    def test_changed_members(self):
        nets = self.sch["exports"][0]["netlist"]["items"]
        nets.append(dict(name="NEW",connections=[nets[0]["connections"].pop()]))
        r = self.audit()
        self.assertEqual(r["status"],"violated")
        self.assertEqual(r["items"][2]["removed"],["R34.1"])

    def test_independent_comment(self):
        self.assertEqual(self.audit(derived=False)["status"],"violated")

    def test_wrong_old(self):
        self.assertEqual(self.audit(self.text.replace("3k","8k"))["items"][0]["status"],"violated")

    def test_extra_even_when_all_matched(self):
        self.sch["exports"][0]["bom"]["items"][1]["fields"]["Supplier Part"]="other"
        r = self.audit()
        self.assertEqual(r["counts"]["matched"],3)
        self.assertEqual(r["status"],"violated")
