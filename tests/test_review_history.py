from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from test_schematic_pair import sample
from eda_pair import review_history as h
from eda_pair.native import Incomplete, fingerprint


class History(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        p = patch.object(h, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        self.field = dict(board="board-secret", area="netlist", ref="R33", pin="1", field="网络")
        self.first = dict(items=[dict(status="violated", board="board-secret", source="test-private")],
                          outside=[self.field], primary="blocked")
        self.next = dict(items=[dict(status="matched")], outside=[], primary="allowed")
        self.data = dict(versions=[fingerprint("a"), fingerprint("b")], first=self.first, second=self.next,
                         series=fingerprint("series"), drc=["pass"] * 3)

    def add(self):
        return "\n".join(h.history(self.data, True))

    def files(self):
        return list(self.root.rglob("*.json"))

    def test_view_only(self):
        self.assertIn("尚未加入", "".join(h.history(self.data)))
        self.assertFalse(list(self.root.iterdir()))

    def test_duplicate(self):
        self.add()
        self.assertIn("未重复计数", self.add())
        self.assertEqual(len(self.files()), 1)

    def test_conflict(self):
        self.add()
        self.next["primary"] = "blocked"
        with self.assertRaises(Incomplete):
            self.add()

    def test_recurrence(self):
        self.add()
        self.data["versions"][1] = fingerprint("c")
        self.data["second"] = self.first
        text = self.add()
        self.assertIn("test-private　复发", text)
        self.assertIn("R33.1 · netlist / 网络　复发", text)

    def test_pin_identity(self):
        self.add()
        self.data["versions"][1] = fingerprint("c")
        self.next["outside"] = [dict(self.field, pin="2")]
        self.assertIn("R33.2 · netlist / 网络　新增不符", self.add())

    def test_gaps(self):
        self.assertNotIn("复发", h.trend(["violated", "not_verified", "matched", "violated"]))
        self.assertIn("未验证", h.trend(["violated", "not_verified"]))

    def test_streak(self):
        self.assertEqual(h.trend(["matched", "violated", "violated", "violated"]), "连续 3 版不符")

    def test_no_raw_text(self):
        self.next["outside"] = [self.field]
        self.add()
        text = self.files()[0].read_text("utf8")
        for value in ("board-secret", "R33", "test-private", str(self.root)):
            self.assertNotIn(value, text)

    def test_changed_group(self):
        self.add()
        self.data["series"] = fingerprint("other")
        self.assertIn("尚未加入", "".join(h.history(self.data)))

    def test_corrupt(self):
        self.add()
        path = self.files()[0]
        path.write_text(path.read_text("utf8").replace("matched", "violated"), "utf8")
        with self.assertRaises(Incomplete):
            self.add()
        self.assertEqual(len(self.files()), 1)
