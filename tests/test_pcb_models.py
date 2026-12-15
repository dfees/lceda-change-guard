import copy
import unittest
from unittest.mock import Mock
from test_schematic_pair import sample
from eda_pair import providers, spoken
from eda_pair.pcb_review import RECORDS, compare, describe, inventory


class Providers(unittest.TestCase):
    def test_only_prompt(self):
        fn=Mock(return_value="改值")
        result=spoken.suggest("测试板::R33换成4k",provider=providers.Provider("fake","demo","1",fn))
        self.assertEqual(result["text"],"测试板::R33 改为 4k")
        fn.assert_called_once_with(providers.prompt("R33换成4k"))

    def test_no_invented_edits(self):
        for label,status in [("保护","disagree"),("改值 R3","not_verified"),({}, "not_verified")]:
            p=providers.Provider("fake","demo","1",lambda _:label)
            result=spoken.suggest("R33换成4k",provider=p)
            self.assertEqual(result["status"],status)
            self.assertNotIn("text",result)

    def test_no_call_for_ambiguity(self):
        fn=Mock()
        p=providers.Provider("fake","demo","1",fn)
        self.assertEqual(spoken.suggest("关键网络别动",provider=p)["status"],"clarify")
        fn.assert_not_called()

    def test_benchmark(self):
        answers=[expected for _,expected in providers.CASES]
        answers[:3]=[RuntimeError("sensitive"),"改值","sensitive"]
        result=providers.benchmark(providers.Provider("fake","test","1",Mock(side_effect=answers)))
        self.assertEqual(result["counts"],dict(correct=5,wrong=1,invalid=1,error=1))
        self.assertEqual(result["inputSha256"],providers.inputs()["sha256"])
        self.assertNotIn("sensitive",str(result))
        self.assertEqual(result["accuracy"],5/8)


class Pcb(unittest.TestCase):
    def setUp(self):
        pins=[dict(id=k,parentId="obj",number="1",net=n) for k,n in (("x","GND"),("y",""))]
        self.part=dict(uniqueId="key",designator="R33",id="obj",footprint=dict(uuid="a",name="0402"),
                       pads=dict(status="ok",items=pins))
        self.data=dict(pcb="pcb",schematic="sch",components=dict(items=[self.part]))
        self.raw=dict(parts={"obj":(0,1)},**{k:["a"] for k in RECORDS})
        self.before=self.read()
        self.after=copy.deepcopy(self.before)
        self.item=self.after["items"]["key"]

    def read(self):
        return inventory(self.data,{"obj":("key",0,1)},self.raw)

    def compare(self, names=("A",)):
        return compare({k:dict(boards={"A":dict(inventory=v)}) for k,v in
                        [("before",self.before),("after",self.after)]},names)

    def test_layout(self):
        self.item.update(angle=90,layer=2,point=[2,4],footprint=["0603","b"])
        r=self.compare()
        self.assertEqual(r["status"],"changed")
        self.assertEqual({v["field"] for v in r["rows"]},{"angle","layer","point","footprint"})
        self.assertIn("中心","".join(describe(r)))

    def test_duplicate_pad_number(self):
        self.item["pads"]["y"][1]="N"
        self.assertEqual(self.compare()["rows"][0]["before"],["1",""])
        self.assertEqual(self.compare()["rows"][0]["padId"],"y")

    def test_equal_counts(self):
        self.after["records"]["LINE"]=["b"]
        row=self.compare()["rows"][0]
        self.assertEqual((row["added"],row["removed"]),(1,1))

    def test_no_coverage(self):
        self.assertEqual(self.compare()["status"],"unchanged")
        self.assertEqual(self.compare()["physicalConnectivity"],"not_verified")
        self.assertEqual(self.compare(("A","B"))["status"],"not_verified")
        self.after["identity"][1]="other"
        self.assertEqual(self.compare()["status"],"not_verified")

    def test_damaged(self):
        self.part["pads"]["items"][0]["parentId"]="unknown"
        with self.assertRaises(ValueError):
            self.read()

    def test_identity_change(self):
        self.after["items"]["new"]=self.after["items"].pop("key")
        self.assertEqual(len(self.compare()["rows"]),2)
