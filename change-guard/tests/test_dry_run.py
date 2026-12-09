"""Run the packaged CLI while refusing filesystem mutations and child processes."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
DRY_RUN = ROOT / "dry_run.py"
AUDITED_RUN = """
import os, runpy, sys

def hook(event, args):
    if event == 'open':
        flags = args[2]
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
            raise RuntimeError(f'unexpected write {args!r}')
    elif event in {'os.mkdir', 'os.rmdir', 'os.remove', 'os.rename', 'os.link', 'os.symlink',
                   'os.chmod', 'os.utime', 'os.truncate', 'os.startfile', 'os.system',
                   'subprocess.Popen', 'socket.connect', 'socket.bind'}:
        raise RuntimeError(f'unexpected side effect {event}')
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
sys.addaudithook(hook)
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class DryRunTests(unittest.TestCase):
    def invoke(self, *, change_plan=None, change_snapshot=None, change_constraints=None):
        with TemporaryDirectory(prefix=".dry-run-", dir=Path(__file__).resolve().parent) as tmp:
            work = Path(tmp)
            paths = [work / name for name in ("baseline-synthetic.json", "constraints.json", "plan.json")]
            for path in paths:
                path.write_bytes((EXAMPLES / path.name).read_bytes())
            if change_snapshot:
                baseline = json.loads(paths[0].read_bytes())
                change_snapshot(baseline)
                paths[0].write_text(json.dumps(baseline), encoding="utf-8")
            if change_plan or change_snapshot:
                plan = json.loads(paths[2].read_bytes())
                plan["baselineSha256"] = digest(paths[0])
                if change_plan:
                    change_plan(plan)
                paths[2].write_text(json.dumps(plan), encoding="utf-8")
            if change_constraints:
                constraints = json.loads(paths[1].read_bytes())
                change_constraints(constraints)
                paths[1].write_text(json.dumps(constraints), encoding="utf-8")
            previous = {path.name: digest(path) for path in paths}
            args = [sys.executable, "-X", "utf8", "-B", "-c", AUDITED_RUN, str(DRY_RUN)]
            for flag, path in zip(("--snapshot", "--constraints", "--plan"), paths, strict=True):
                args.extend((flag, str(path)))
            result = subprocess.run(args, cwd=work, capture_output=True, encoding="utf-8", timeout=10)
            self.assertFalse(result.stderr, result.stderr)
            self.assertEqual({path.name: digest(path) for path in work.iterdir()}, previous)
            output = json.loads(result.stdout)
            self.assertFalse(output["editorStarted"])
            self.assertFalse(output["drcRun"])
            self.assertFalse(output["approvalGranted"])
            return result.returncode, output

    def test_allowed_value_has_four_matching_baselines(self):
        code, proof = self.invoke()
        self.assertEqual((code, proof["status"]), (0, "eligible"))
        self.assertEqual(list(proof["observedBefore"].values()), ["10k"] * 4)
        self.assertEqual(proof["verification"]["frozenNets"], "not_evaluated")

    def test_extra_action_is_blocked(self):
        code, proof = self.invoke(change_plan=lambda plan: plan["changes"].append({
            "board": "Board1", "ref": "C12", "field": "Value", "before": "100nF", "after": "220nF"}))
        self.assertEqual((code, proof["status"]), (1, "blocked"))

    def test_unauthorized_target_or_field_is_blocked(self):
        for delta in ({"ref": "C12"}, {"field": "Footprint"}, {"after": "22k"}):
            with self.subTest(delta=delta):
                code, proof = self.invoke(change_plan=lambda plan: plan["changes"][0].update(delta))
                self.assertEqual((code, proof["status"]), (1, "blocked"))

    def test_wrong_before_and_forged_hash(self):
        def wrong_pcb(snapshot):
            snapshot["boards"][0]["pcb"]["components"]["items"][0]["value"] = "9k"
        self.assertEqual(self.invoke(change_snapshot=wrong_pcb)[0], 1)
        self.assertEqual(self.invoke(change_plan=lambda plan: plan.update(baselineSha256="0" * 64))[0], 2)

    def test_missing_bom_duplicate_board_and_invalid_keepout_stop(self):
        def missing_bom(snapshot):
            del snapshot["boards"][0]["pcb"]["bom"]
        def duplicate_board(snapshot):
            snapshot["boards"].append(snapshot["boards"][0])
        def invalid_region(constraints):
            constraints["board"]["pcbKeepouts"][0]["rect"] = [20, 10, 10, 5]
        for callback in (missing_bom, duplicate_board):
            with self.subTest(callback=callback):
                self.assertEqual(self.invoke(change_snapshot=callback)[0], 2)
        self.assertEqual(self.invoke(change_constraints=invalid_region)[0], 2)


if __name__ == "__main__":
    unittest.main()
