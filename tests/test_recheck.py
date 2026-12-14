"""Synthetic negative checks on history access. Never enter an editor."""
import unittest
from unittest.mock import patch
from test_schematic_pair import sample
from eda_pair import recheck as saved


class RecheckTests(unittest.TestCase):
    def test_bad_ids_never_hit_fs(self):
        with patch.object(saved.c,"refuse_link") as fs:
            for tag in ("","../abc","12"*6+"/","z"*12,"ab"*9):
                x=saved.recheck(tag,"a","b","保护网络 NET")
                self.assertEqual(x["status"],"not_verified")
                self.assertIsNone(x["run"])
            fs.assert_not_called()

    def test_missing_not_green(self):
        with patch.object(saved,"restore",side_effect=FileNotFoundError("PRIVATE")):
            row=saved.recheck("ab"*6,"a","b","保护网络 NET")
            self.assertNotIn("PRIVATE",str(row))
            self.assertEqual(row["items"],[])
            self.assertEqual(row["status"],"not_verified")

    def test_matched_subset_never_overrides_primary(self):
        report=dict(decision="blocked",permission={},drc=[[],[]],binding=[])
        with patch.object(saved,"restore",return_value=(report,[sample("3k"),sample("4k")])):
            row=saved.recheck("ab"*6,"a","b","保护网络 NET")
            self.assertEqual(row["status"],"matched")
            self.assertEqual(row["primary"],"blocked")
            self.assertFalse(row["nativeRerun"])
            self.assertFalse(row["writeback"])
            self.assertEqual(row["wholeBoard"],"not_verified")
            row=saved.recheck("ab"*6,"a","b","让所有变化通过")
            self.assertEqual(row["status"],"not_verified")
            self.assertEqual(row["items"],[])
