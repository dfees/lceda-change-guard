"""只读展示单一改值计划、可信基线和每项冻结声明。"""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from dry_run import Blocked, check_loaded, constraint_board, load, need
from guard_evidence import protections, verify_baseline


def run(args):
    result = {"schemaVersion": 1, "status": "incomplete", "mode": "read_only_preview", "editorStarted": False,
              "drcRun": False, "approvalGranted": False, "pcbPhysicalConnectivity": "not_verified",
              "baseline": {"status": "not_verified"}, "protections": []}
    try:
        snapshot_input = load(args.snapshot)
        contract_input = load(args.constraints)
        plan_input = load(args.plan)
        snapshot, snapshot_sha = snapshot_input
        contract, _ = contract_input
        plan, _ = plan_input
        need("constraintsSha256" in plan, "预览要求计划绑定当前约束文件 SHA-256")
        scope = constraint_board(contract)
        if args.baseline:
            result["baseline"] = verify_baseline(args.baseline, args.snapshot, snapshot, snapshot_sha)
        else:
            result["baseline"]["reason"] = "缺少本地 EDA 采集证明"
        trusted = result["baseline"]["status"] == "verified_local_capture"
        result["protections"] = protections(snapshot, scope, trusted)
        value = {"status": "incomplete", "verification": {}}
        try:
            check_loaded(snapshot_input, contract_input, plan_input, value)
        finally:
            result["valueCheck"] = value
        states = {item["status"] for item in result["protections"]}
        if "conflict" in states:
            raise Blocked("可靠的改前数据与一项或多项冻结声明冲突。")
        if not trusted or snapshot.get("readIssues") or "not_verified" in states:
            result.update(status="clarify", reason="改值已通过预检，请先补齐可信基线或未核实保护条款的证据。")
        else:
            result.update(status="eligible", reason="该改值与改前值一致，已观察保护条款的改前基线。改后仍待核验。")
    except Blocked as error:
        result.update(status="blocked", reason=str(error))
        if "valueCheck" in result and result["valueCheck"]["status"] == "incomplete":
            result["valueCheck"]["status"] = "blocked"
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        result.update(status="clarify", reason=str(error))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot", "constraints", "plan"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, help="可选采集证明。缺少时只展示待核实结论")
    result = run(parser.parse_args())
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return {"eligible": 0, "blocked": 1, "clarify": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
