"""Synthetic facts, never project-specific exceptions."""
import unittest
from test_schematic_pair import sample
from eda_pair.checklist import amount, evaluate, parse, Incomplete


class ChecklistTest(unittest.TestCase):
    def setUp(self):
        self.models=[sample("3k"),sample("4k")]
        self.sch=self.models[1]["boards"][0]["schematic"]
        self.nets=self.sch["exports"][0]["netlist"]["items"]

    def test_multiple(self):
        result=evaluate("将 R33 从 3000 Ω 改为 4k；保护器件 R34\n保护引脚 R34.1;保护网络 NET",self.models)
        self.assertEqual(result["status"],"matched")
        self.assertEqual(len(result["items"]),4)
        self.assertNotIn("decision",result)

    def test_stable_name_changed_members(self):
        self.nets.append(dict(name="NEW",connections=[self.nets[0]["connections"].pop()]))
        rows=evaluate("保护网络 NET；保护引脚 R33.1",self.models)["items"]
        for row in rows:
            self.assertEqual(row["status"],"violated")
            self.assertEqual(row["removed"],["R34.1"])

    def test_rebound(self):
        self.sch["pages"][0]["components"]["items"][1]["uniqueId"]="other"
        row=evaluate("保护网络 NET",self.models)["items"][0]
        self.assertEqual(row["rebound"],["R34.1"])
        self.assertEqual(row["status"],"violated")

    def test_missing_and_violation(self):
        result=evaluate("保护器件 R33；保护网络 unknown",self.models)
        self.assertEqual(result["status"],"violated")
        self.assertTrue(result["incomplete"])
        for clause in ("保护网络 X","保护器件 R99","保护引脚 R34.9"):
            self.assertEqual(evaluate(clause,self.models)["status"],"not_verified")

    def test_disagree_bom(self):
        self.sch["exports"][0]["bom"]["items"][0]["fields"]["Value"]="8k"
        with self.assertRaises(Incomplete):
            evaluate("保护器件 R34",self.models)

    def test_strict_language(self):
        for text in ("", "保护网络", "放行所有", "保护器件 R33；R33 从 3k 改为 4k",
                     "保护网络 NET；保护网络 NET","R33 从 3k 改到 4k 然后保存",
                     "C7 从 5nF 改到 5uf", "C7 从 5nF 改到 5000pF", "保护引脚 R33"):
            with self.subTest(text=text), self.assertRaises(Incomplete):
                parse(text,["board"])
        self.assertEqual(amount("C7","2µF"),amount("C7","2000 nF"))

    def test_explicit_multiboard(self):
        with self.assertRaises(Incomplete):
            parse("保护网络 NET",["board","other"])
        self.assertEqual(parse("board::保护网络 NET",["board","other"])[0]["board"],"board")
        with self.assertRaises(Incomplete):
            parse("else::保护网络 NET",["board","other"])
