"""Local authorization and promotion regressions with disposable synthetic files."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from change import expect, promote
from change_approval import Refused, consume, paths, propose, seal, tree_stamp
from eda_review.evidence import rel
from eda_snapshot.client import sha256, write_json


class ControlledTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix=".change-guard-unit-", dir=ROOT / "fixture")
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.original = self.temp / "source" / "test.eprj2"
        self.original.parent.mkdir()
        self.original.write_bytes(b"synthetic fixture")
        for key in ("plan", "constraints", "baseline"):
            (self.temp / f"{key}.json").write_text("{}", encoding="utf-8")
        self.binding = {"source": rel(self.original), "sourceManifest": {self.original.name: sha256(self.original)},
                        "plan": rel(self.temp / "plan.json"), "constraints": rel(self.temp / "constraints.json"),
                        "baseline": rel(self.temp / "baseline.json"), "canonicalPlanSha256": "plan-hash",
                        "change": {"board": "Board1", "ref": "R7", "field": "Value", "before": "10k", "after": "12k"}}
        for target, fn in (("change_approval.paths", self.location), ("change_approval.inspect_inputs", self.inspect)):
            control = patch(target, fn)
            control.start()
            self.addCleanup(control.stop)

    def inspect(self, *_):
        return self.binding.copy()

    def location(self, identifier, *, create=False):
        run, work = self.temp / f"logs-{identifier}", self.temp / f"work-{identifier}"
        if create:
            run.mkdir()
            work.mkdir()
        return run, work

    def prepare(self):
        return propose(*(ROOT / self.binding[key] for key in ("plan", "constraints", "baseline")))

    def refusal(self, record, code, error_code):
        with self.assertRaises(Refused) as fail:
            consume(record["id"], code)
        self.assertEqual(fail.exception.code, error_code)

    def test_missing_and_wrong_code_do_not_consume_or_write(self):
        first, code = self.prepare()
        second, _ = self.prepare()
        before = tree_stamp((ROOT / second["target"]).parent)
        self.refusal(second, None, "CONFIRMATION_REQUIRED")
        self.refusal(second, code, "CONFIRMATION_INVALID")
        self.assertEqual(before, tree_stamp((ROOT / second["target"]).parent))
        self.assertFalse((self.location(second["id"])[0] / "approval-receipt.json").exists())
        self.assertNotEqual(first["target"], second["target"])

    def test_same_code_is_consumed_once(self):
        record, code = self.prepare()
        consume(record["id"], code)
        self.refusal(record, code, "ALREADY_USED")
        self.refusal(record, None, "ALREADY_USED")
        run, _ = self.location(record["id"])
        self.assertNotIn(code, (run / "approval-receipt.json").read_text(encoding="utf-8"))

    def test_expired_confirmation_keeps_original_copy(self):
        with patch("change_approval.TTL", 0):
            record, code = self.prepare()
        self.refusal(record, code, "EXPIRED")
        self.assertEqual(sha256(ROOT / record["target"]), sha256(self.original))

    def test_proposal_tamper_and_input_drift(self):
        record, code = self.prepare()
        run, _ = self.location(record["id"])
        write_json(run / "proposal.json", record | {"canonicalPlanSha256": "new-hash"})
        self.refusal(record, code, "CONFIRMATION_INVALID")
        write_json(run / "proposal.json", record)
        self.binding["canonicalPlanSha256"] = "new-hash"
        self.refusal(record, code, "INPUT_CHANGED")

    def test_same_bytes_at_replaced_path_are_not_the_bound_file(self):
        record, code = self.prepare()
        target = ROOT / record["target"]
        other = target.with_name("temp")
        other.write_bytes(target.read_bytes())
        other.replace(target)
        self.refusal(record, code, "TARGET_CHANGED")
        self.assertEqual(self.original.read_bytes(), b"synthetic fixture")
        self.assertFalse((self.location(record["id"])[0] / "approval-receipt.json").exists())

    def test_target_cannot_be_a_path_alias_for_original(self):
        record, code = self.prepare()
        run, _ = self.location(record["id"])
        alias = record | {"target": rel(self.original)}
        write_json(run / "proposal.json", alias)
        write_json(run / "seal.json", {"seal": seal(alias, code)})
        self.refusal(alias, code, "PATH_ALIAS")

    def test_bound_copy_cannot_contain_hard_link(self):
        record, code = self.prepare()
        target = ROOT / record["target"]
        target.unlink()
        os.link(self.original, target)
        self.refusal(record, code, "PATH_ALIAS")
        self.assertEqual(self.original.read_bytes(), b"synthetic fixture")

    def test_live_old_value_is_checked_independently_of_file_hash(self):
        with patch("change.before_values", return_value={"schematic": "9k", "pcb": "10k",
                                                        "schematicBom": "9k", "pcbBom": "10k"}):
            with self.assertRaises(Refused) as fail:
                expect({}, self.binding["change"], "before")
        self.assertEqual(fail.exception.code, "OLD_VALUE_DRIFT")

    def test_failed_directory_promotion_keeps_the_bound_target(self):
        record, _ = self.prepare()
        target = (ROOT / record["target"]).parent
        staging, previous = (target.with_name(name) for name in ("staging", "previous"))
        staging.mkdir()
        (staging / self.original.name).write_bytes(b"changed")
        state = tree_stamp(target)
        original_rename = Path.rename

        def rename(source, destination):
            if source == staging:
                raise PermissionError("test lock")
            return original_rename(source, destination)

        with patch.object(Path, "rename", rename), self.assertRaises(PermissionError):
            promote(staging, target, previous, tree_stamp(staging), state)
        self.assertEqual(tree_stamp(target), state)
        self.assertFalse(previous.exists())


if __name__ == "__main__":
    unittest.main()
