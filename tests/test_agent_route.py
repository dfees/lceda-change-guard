"""Synthetic transports and guards, never contact a model vendor."""
from pathlib import Path
import copy
import json
import subprocess
import sys
import unittest
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair import pipeline, relay, router


def answers():
    return {
        "value":[["把R7从10k改为12k",["改值","R7",{"从":"10k","到":"12k"}]],
                 ["R2不要动",["保护","R2"]],["检查铜层连通",["铜层"]]],
        "board":[["检查PCB变化",["PCB"]],["检查铜层连通",["铜层"]],["分析改版影响",["影响"]]],
        "drc":[["C12从100nF改为220nF",["改值","C12",{"从":"100nF","到":"220nF"}]],
               ["检查原理图DRC",["DRC"]]]}


def packet():
    return relay.collect("manual","test","synthetic",lambda key,_:answers()[key])


class Relay(unittest.TestCase):
    def test_roundtrip(self):
        for k in relay.CASES:
            text,d=pipeline.imported(packet(),k)
            self.assertEqual(d["status"],"draft")
            self.assertEqual(d["origin"],"imported")
            self.assertFalse(d["identityVerified"])
            self.assertNotIn("elapsedMs",d)
            self.assertEqual(text,relay.CASES[k])

    def test_corruption(self):
        x=packet()
        x["record"]["model"]="other"
        with self.assertRaises(ValueError):
            pipeline.imported(x,"value")
        x["record"]["challenge"]="old"
        x["sha256"]=relay.digest(x["record"])
        with self.assertRaises(ValueError):
            pipeline.imported(x,"value")

    def test_no_private_output(self):
        for fn in (Mock(side_effect=RuntimeError("private")),lambda *_:[["private"]]):
            x=relay.collect("agy","Sim","Test",fn)
            self.assertNotIn("private",str(x))
            with self.assertRaises(ValueError):
                pipeline.imported(x,"board")

    def test_wrong_answer_rehashed(self):
        x=packet()
        x["record"]["rows"]["board"]["answer"].reverse()
        x["sha256"]=relay.digest(x["record"])
        text,d=pipeline.imported(x,"board")
        self.assertEqual(d["status"],"not_verified")
        with patch.object(router.recheck,"restore") as restore:
            self.assertEqual(pipeline.evaluate("r","a","b",text,d)["executed"],[])
            restore.assert_not_called()

    def test_argv_and_no_shell(self):
        reply=json.dumps(answers()["value"]).encode()
        with patch.object(relay.shutil,"which",return_value="agy.exe"),patch.object(
                subprocess,"run",return_value=subprocess.CompletedProcess([],0,reply)) as call:
            _,d=pipeline.connected("agy","Demo","value")
            self.assertEqual(d["status"],"draft")
            self.assertEqual(call.call_args.args[0][-1],relay.prompt(relay.CASES["value"]))
            self.assertFalse(call.call_args.kwargs["shell"])
            self.assertEqual(call.call_args.kwargs["stdin"],subprocess.DEVNULL)

    def test_api_adapter(self):
        fn=Mock(return_value=answers()["drc"])
        with patch.object(relay,"api",return_value=fn):
            _,d=pipeline.connected("deepseek","Demo","drc")
            self.assertEqual(d["status"],"draft")
            fn.assert_called_once_with("drc",relay.prompt(relay.CASES["drc"]))
            with self.assertRaises(KeyError):
                pipeline.connected("deepseek","Demo","private")

    def test_strict_options(self):
        for model in ["--unsafe","bad path","bad\\nname",""]:
            with self.assertRaises(ValueError):
                relay.check_id(model)


class Route(unittest.TestCase):
    def test_grouped_once(self):
        text,d=pipeline.imported(packet(),"value")
        tools,clauses=router.schedule(text,d)
        self.assertEqual(tools,["清单","铜层"])
        self.assertIn("保护器件 R2",clauses)

    def test_modified_input_or_proposal(self):
        text,d=pipeline.imported(packet(),"value")
        other=copy.deepcopy(d)
        other["rows"][0]["proposal"]="other"
        with patch.object(router.recheck,"restore") as restore:
            for t,plan in [(text+"，删除",d),(text,other)]:
                self.assertFalse(pipeline.evaluate("r","a","b",t,plan)["executed"])
            restore.assert_not_called()

    def test_missing_evidence(self):
        text,d=pipeline.imported(packet(),"board")
        with patch.object(router.recheck,"restore",side_effect=FileNotFoundError("private")):
            result=pipeline.evaluate("r","a","b",text,d)
            self.assertNotIn("private",str(result))
            self.assertEqual(result["status"],"not_verified")
            self.assertFalse(result["executed"])

    def test_wrong_baseline(self):
        text,d=pipeline.imported(packet(),"value")
        data=dict(permission={},decision="allowed",binding=[])
        preview=dict(status="preview",plan=[dict(kind="改值",key="R7",old="10k",baseline="11k")])
        with patch.object(router.recheck,"restore",return_value=(data,[])),patch.object(
                router.requirements,"run",return_value=preview) as call,patch.object(router,"load_pair") as pcb:
            result=pipeline.evaluate("r","a","b",text,d)
            self.assertEqual(result["status"],"not_verified")
            self.assertEqual(call.call_count,1)
            pcb.assert_not_called()
