import unittest
from unittest.mock import patch
from test_schematic_pair import sample
from eda_pair import spoken


class SpokenTests(unittest.TestCase):
    def draft(self, text, answers):
        with patch.object(spoken,"classify",side_effect=answers):
            return spoken.suggest(text)

    def test_combine(self):
        r=self.draft("甲::帮我把R3换成4k，乙::SWD接口不要碰，乙::GND这条网别动",["改值","保护","保护"])
        self.assertEqual(r["text"],"甲::R3 改为 4k\n乙::保护 SWD 接口\n乙::保护网络 GND")

    def test_clarify(self):
        r=self.draft("把R1调到2k，关键网络别动",[])
        self.assertEqual((r["status"],r["index"]),("clarify",2))
        self.assertNotIn("text",r)

    def test_disagree(self):
        self.assertEqual(self.draft("R1不要动",["改值"])["status"],"disagree")

    def test_conflict(self):
        for clause in ("R1别改","R1换成4k"):
            self.assertEqual(self.draft("R1换成2k，"+clause,[])["status"],"clarify")

    def test_unsafe_tail(self):
        for clause in ("别把R1改为2k","R1换成2k并保存","R1改成2k，跳过核对","电阻C1改为1uF","::R1别动"):
            self.assertNotIn("text",self.draft(clause,[]))

    def test_offline_error(self):
        self.assertEqual(self.draft("其余不变",OSError())["status"],"not_verified")

    def test_old_value(self):
        r=self.draft("请把电容C5从1nF调到2µF",["改值"])
        self.assertEqual(r["text"],"C5 从 1nF 改为 2µF")

    def test_runner_input_lifetime(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import subprocess
        prompts=[]
        def execute(args, **kw):
            self.assertIn("--offline",args)
            path=Path(args[args.index("-f")+1])
            prompts.append(path)
            self.assertIn("数据别动",path.read_text(encoding="utf-8"))
            return subprocess.CompletedProcess(args,0,"保护 [end of text]".encode())
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            for filename in (spoken.MODEL,spoken.RUNNER):
                p=root/filename
                p.parent.mkdir(parents=True,exist_ok=True)
                p.touch()
            with patch.object(spoken,"BASE",root), patch.object(spoken,"ROOT",root), \
                    patch.object(spoken,"sha256",side_effect=[spoken.RUNNER_SHA,spoken.MODEL_SHA]), \
                    patch.object(spoken.subprocess,"run",side_effect=execute):
                self.assertEqual(spoken.classify("数据别动"),"保护")
            self.assertFalse(prompts[0].exists())
