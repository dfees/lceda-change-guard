"""Run the actual approval CLI with console responses supplied only for registered test copies."""
import argparse
from contextlib import redirect_stdout, nullcontext
from io import StringIO
import json
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import change
from change_approval import hashes, tree_stamp
from eda_snapshot.client import manifest, write_json

BASELINES = ROOT / "evidence/change-guard/weeks2-3/baselines"
PREVIOUS = ROOT / "evidence/change-guard/weeks2-3/acceptance/d9fd51ed302f/acceptance.json"
TRIALS = {
    "resistor": ("resistor-eprj2-94d08d68", "resistor-eprj2-constraints.json"),
    "official": ("official-eprj3-008a1626", "official-eprj3-constraints.json"),
}


def read(path):
    return json.loads(path.read_bytes())


def run_cli(args, code=None, *, reject_after_save=False):
    buffer = StringIO()
    original_rename = Path.rename

    def reject_staging_move(source, destination):
        if source.name == "staging" and Path(destination).name == "output":
            raise change.Refused("INJECTED_PROMOTION", "Test-induced move failure after real save and reopen")
        return original_rename(source, destination)

    with patch.object(sys, "argv", [str(HERE / "change.py"), *map(str, args)]), redirect_stdout(buffer):
        if code is None:
            with patch.object(sys, 'stdin', StringIO()):
                exit_code = change.main()
        else:
            mock_stdin = StringIO()
            with (patch.object(sys, "stdin", mock_stdin), patch.object(mock_stdin, "isatty", return_value=True),
                  patch.object(change, "getpass", return_value=code),
                  patch.object(Path, "rename", reject_staging_move) if reject_after_save else nullcontext()):
                exit_code = change.main()
    return exit_code, buffer.getvalue()


def trial(key, *, rollback=False, t1_baseline=None, t1_plan=None):
    if key == "t1":
        base, plan = t1_baseline, t1_plan
        policy = HERE / "examples/t1-eprj3-constraints.json"
    else:
        name, constraint = TRIALS[key]
        previous = read(PREVIOUS)["cases"][key]
        plan = ROOT / read(ROOT / previous["request"])["plan"]
        policy = HERE / "examples" / constraint
        base = BASELINES / name / "baseline.json"
    initial_exit, initial = run_cli(("prepare", "--plan", plan, "--constraints", policy, "--baseline", base))
    if initial_exit:
        raise RuntimeError(initial)
    text, code_text = initial.rsplit("一次性确认码（不要写进日志） ", 1)
    approval = json.loads(text)
    code = code_text.strip()
    target = ROOT / approval["target"]
    target_before = tree_stamp(target.parent)
    no_exit, no_code = run_cli(("apply", approval["id"]))
    assert no_exit == 2 and json.loads(no_code)["code"] == "CONFIRMATION_REQUIRED"
    assert target_before == tree_stamp(target.parent)

    exit_code, raw = run_cli(("apply", approval["id"]), code, reject_after_save=rollback)
    run = ROOT / "evidence/change-guard/controlled" / approval["id"]
    result_file = run / "result.json"
    if not result_file.exists():
        raise RuntimeError(raw)
    result = read(result_file)
    assert result["sourceUnchanged"] and result["backupVerified"]
    assert code not in (run / "proposal.json").read_text(encoding="utf-8")
    assert code not in (run / "approval-receipt.json").read_text(encoding="utf-8")
    assert code not in (run / "seal.json").read_text(encoding="utf-8")
    replay_exit, replay = run_cli(("apply", approval["id"]), code)
    assert replay_exit == 2 and json.loads(replay.splitlines()[-1])["code"] == "ALREADY_USED", replay
    if exit_code == 0:
        assert not rollback and result["status"] == "applied" and not result["targetStillOriginal"]
        assert manifest(target) == result["outputManifest"]
        assert hashes(target_before) == hashes(tree_stamp(ROOT / result["backup"]))
    else:
        assert result["status"] == "failed" and result["targetStillOriginal"] and target_before == tree_stamp(target.parent)
        if rollback:
            assert result["errorCode"] == "INJECTED_PROMOTION", result
        print(f"{key} failure: {result.get('errorCode')} {result.get('reason')}", flush=True)
    evidence = {"name": key, "status": result["status"], "result": result_file.relative_to(ROOT).as_posix(),
                "directNoConfirmationRejected": True, "replayRejected": True, "injectedFailure": rollback}
    if result.get("values"):
        evidence["values"] = result["values"]
    if result.get("errorCode"):
        evidence["errorCode"] = result["errorCode"]
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("resistor", "official", "rollback", "t1"), required=True)
    parser.add_argument("--t1-baseline", type=Path)
    parser.add_argument("--t1-plan", type=Path)
    args = parser.parse_args()
    if args.case == "t1" and (not args.t1_baseline or not args.t1_plan):
        parser.error("T1 requires the registered fixture baseline and approved plan paths.")
    folder = ROOT / "evidence/change-guard/controlled-acceptance" / f"{args.case}-{uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    output = folder / "acceptance.json"
    print(f"Evidence: {output.relative_to(ROOT)}", flush=True)
    row = trial("resistor" if args.case == "rollback" else args.case, rollback=args.case == "rollback",
                t1_baseline=args.t1_baseline, t1_plan=args.t1_plan)
    write_json(output, row)
    print(json.dumps(row, ensure_ascii=False))
    return 0 if row["status"] == "applied" or args.case == "rollback" else 1


if __name__ == "__main__":
    sys.exit(main())
