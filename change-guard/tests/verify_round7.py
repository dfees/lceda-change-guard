"""Audit owned native revisions against plans from the pinned offline Qwen."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "src")]

from copper_capture import compare_copper
from dry_run import check_loaded, constraint_board, load, need
from eco import add_copper, compare, native_delta
from eda_review.evidence import folder, project_path, readlocal, rel, verify_native
from eda_snapshot.client import manifest, sha256, write_json
from guard_evidence import protections
from verify_round4 import groups, logical_agreement, native_class, split_evidence

BEIJING = timezone(timedelta(hours=8))
REQUEST = "请将 R7 的阻值由 10k 改为 12k。"
POLICY = {
    "schemaVersion": 1,
    "board": {
        "name": "Board1", "frozenNets": ["LINK", "RETURN"], "catalogLocks": [], "pcbKeepouts": [],
        "bomInvariants": {"requiredRefs": ["R7", "R2", "C12", "R8"],
                          "preserveDesignatorSet": True, "preserveQuantities": True},
    },
    "allowedValueChanges": [{"board": "Board1", "ref": "R7", "field": "Value", "before": "10k", "after": "12k"}],
}


def local(path):
    return project_path(path if isinstance(path, str) else path.absolute())


def run_model(request, snapshot, policy, output):
    started = perf_counter()
    invocation = subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(HERE / "request_plan.py"), "--request", request,
         "--snapshot", str(snapshot), "--constraints", str(policy)],
        cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=160, check=False,
    )
    (output / "request.stdout.json").write_bytes(invocation.stdout)
    (output / "request.stderr.log").write_bytes(invocation.stderr)
    report = json.loads(invocation.stdout)
    model_record = local(report["evidence"])
    model_base = ROOT / "evidence/change-guard/weeks2-3/requests"
    need(model_record.parent.parent == model_base and model_record.name == "result.json"
         and report == readlocal(model_record), "中文入口的过程证据不匹配")
    need(report["edaStarted"] is False, "中文解析阶段意外启动 EDA")
    prompt_file = model_record.with_name("prompt.txt")
    model_stdout = model_record.with_name("model.stdout.raw")
    if report["modelReturned"]:
        need(request in prompt_file.read_text(encoding="utf-8") and model_stdout.stat().st_size,
             "未找到本次中文输入或实际模型回包")
    raw = {name: {"path": rel(file), "sha256": sha256(file)} for name, file in
           (("prompt", prompt_file), ("stdout", model_stdout)) if file.is_file()}
    return report, {"elapsedSeconds": round(perf_counter() - started, 3), "exitCode": invocation.returncode,
                    "input": request, "raw": raw}


def audit(before, after, policy, model_report):
    model_path = local(model_report["plan"])
    need(model_path == local(model_report["evidence"]).with_name("plan.json"), "计划与本次模型证据不在同一目录")
    old, new = load(before)[0], load(after)[0]
    plan, plan_digest = load(model_path)
    contract = load(policy)
    preflight = {"verification": {}}
    check_loaded(load(before), contract, (plan, plan_digest), preflight)
    change, = plan["changes"]
    need(change == model_report["change"], "模型计划与结构化记录不一致")
    need(all(snapshot["source"]["format"] == "eprj3" and not snapshot["readIssues"] for snapshot in (old, new)),
         "原生 .eprj3 快照格式错误或数据不完整")
    drc = native_delta(old, new, before, after)
    native = native_class(drc)
    need(native in ("native_clear", "native_alerted"), "前后两端原生 DRC 证据不完整")
    needed_scopes = {"P1", "P2", "PCB1"}
    need(all({row["scope"]["name"] for row in drc[stage]} == needed_scopes for stage in ("before", "after")),
         "原生原理图页或 PCB 检查缺失")
    scope = constraint_board(contract[0])
    guards = {phase: protections(snapshot, scope, True) for phase, snapshot in (("before", old), ("after", new))}
    need(all(row["status"] == "baseline_observed" for phases in guards.values() for row in phases),
         "冻结网络或必要 BOM 缺少可信数据")
    guard_changes = [{"before": left, "after": right} for left, right in zip(guards["before"], guards["after"])
                     if left["observed"] != right["observed"]]
    geometry = compare_copper(before, after, old, new)
    need(geometry["status"] == "verified_two_layer_geometry", "板上物理连通证据不完整")
    logic = {phase: logical_agreement(snapshot, groups(snapshot))
             for phase, snapshot in (("before", old), ("after", new))}
    need(all(row["status"] == "match" for row in logic.values()), "原理图和 PCB 网标证据未对齐")
    eco = add_copper(compare(old, new, change), geometry)
    eco.update(preflight=preflight, protectionObservations=guards, protectionChanges=guard_changes,
               schematicNetworks=split_evidence(old, new), logicalAgreement=logic, nativeDrc=drc,
               nativeClassification=native, planSha256=plan_digest)
    eco["decision"] = ("blocked" if eco["outsideScope"] or eco["missingExpected"] or guard_changes
                       or native != "native_clear" else "allowed")
    return eco


def verified_files(matrix):
    need(matrix.get("ok") is True and matrix.get("evidenceKind") == "local_native_eprj3"
         and matrix.get("modelUsed") is False, "缺少真实自有测试矩阵")
    files = {}
    snapshots = set()
    for row in matrix["revisions"].values():
        project = local(row["project"])
        source = local(row["source"])
        fixture = ROOT / "fixture/.change-guard-round5"
        need(all(p.is_relative_to(fixture) and p.suffix == ".eprj3" for p in (project, source)),
             "矩阵只接受生成的自有试件")
        source_manifest = readlocal(local(row["registration"]))["sourceManifest"]
        for path, digest in ((project, row["projectSha256"]), (source, source_manifest)):
            need(manifest(path) == digest, "原生试件哈希与矩阵不符")
            files[path] = digest
        snapshot = local(row["snapshot"])
        verify_native(snapshot, readlocal(snapshot), snapshot.with_name("drc.json"))
        need(snapshot.parent.parent.parent.name in matrix["revisions"], "未登记的设计修订")
        snapshots.add(snapshot)
    return files, snapshots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, required=True, help="本目录新生成的原生矩阵验收 JSON")
    args = parser.parse_args()
    matrix_path = local(args.matrix)
    matrix = readlocal(matrix_path)
    files, snapshots = verified_files(matrix)
    run = folder("evidence", "change-guard", "round7", create=True) / f"model-review-{uuid4().hex[:8]}"
    run.mkdir()
    policy = run / "constraints.json"
    write_json(policy, POLICY)
    report = {"schemaVersion": 1, "evidenceKind": "local_qwen_and_native_eprj3_read_only_review",
              "startedBeijing": datetime.now(BEIJING).isoformat(timespec="seconds"),
              "nativeMatrix": rel(matrix_path), "nativeMatrixSha256": sha256(matrix_path),
              "constraints": rel(policy), "constraintsSha256": sha256(policy), "cases": {},
              "edaStartedByReview": False, "confirmationGranted": False, "projectWriteByReview": False}
    scenarios = [("T1", REQUEST, "planned", "allowed"), ("T2", REQUEST, "planned", "blocked"),
                 ("T3", REQUEST, "planned", "blocked"),
                 ("ambiguous", "把 R7 改大一点。", "clarify", None),
                 ("outside-policy", "请将 C12 的容值由 100nF 改为 220nF。", "blocked", None)]
    try:
        for name, request, parse_expected, decision_expected in scenarios:
            started = perf_counter()
            output = run / name
            output.mkdir()
            item = {"status": "not_verified", "expectedRequestStatus": parse_expected,
                    "expectedReviewDecision": decision_expected}
            report["cases"][name] = item
            try:
                case = matrix["cases"][name if name in ("T2", "T3") else "T1"]
                before, after = (local(case[phase]) for phase in ("before", "after"))
                need({before, after} <= snapshots, "审查快照未在本次矩阵中登记")
                model_report, invocation = run_model(request, before, policy, output)
                item.update(request=model_report, invocation=invocation)
                attempted = name != "ambiguous"
                need(model_report["status"] == parse_expected and model_report["modelAttempted"] is attempted
                     and model_report["modelReturned"] is attempted, "模型入口结果与验收条件不符")
                need(invocation["exitCode"] == {"planned": 0, "blocked": 1, "clarify": 2}[parse_expected],
                     "中文入口退出状态不符")
                if decision_expected:
                    result = audit(before, after, policy, model_report)
                    path = output / "eco.json"
                    write_json(path, result)
                    item.update(reviewDecision=result["decision"], native=result["nativeClassification"],
                                eco=rel(path), ecoSha256=sha256(path), before=rel(before), after=rel(after))
                    need(result["decision"] == decision_expected and result["nativeClassification"] == "native_clear",
                         "约束或原生检查结论不符")
                    if name == "T1":
                        need(len(result["actual"]) == 4 and not result["missingExpected"], "T1 四处读回不足")
                    elif name == "T2":
                        logical_pairs = {tuple(pair) for pair in result["schematicNetworks"]["addedCrossPagePairs"]}
                        physical_pairs = {tuple(pair) for pair in result["pcbPhysicalCopper"]["mergedPairs"]}
                        need(len(logical_pairs) == 4 and logical_pairs == physical_pairs
                             and ("C12.2", "R7.2") in physical_pairs
                             and any(row.get("ref", row.get("locator")) == "C12" and row.get("after") == "220nF"
                                     and row.get("before") == "100nF" for row in result["outsideScope"]),
                             "T2 缺少定位到器件误值及保护网络合并的证据")
                    else:
                        need(len(result["pcbPhysicalCopper"]["splitPairs"]) == 4
                             and len(result["schematicNetworks"]["removedCrossPagePairs"]) == 4
                             and len(result["missingExpected"]) == 4, "T3 缺少跨页断连或计划未落实证据")
                else:
                    item["reviewDecision"] = "not_run"
                    need("plan" not in model_report, "被拒请求不应生成可用计划")
                item["status"] = "pass"
            except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
                item["reason"] = str(error)
            item["elapsedSeconds"] = round(perf_counter() - started, 3)
            print(f"{name}: {item['status']}", flush=True)
    finally:
        report["protectedFixtureFilesUnchanged"] = all(manifest(path) == digest for path, digest in files.items())
        report["fixturesChecked"] = len(files)
        report["completedBeijing"] = datetime.now(BEIJING).isoformat(timespec="seconds")
        report["ok"] = (report["protectedFixtureFilesUnchanged"] and len(report["cases"]) == len(scenarios)
                        and all(item["status"] == "pass" for item in report["cases"].values()))
        write_json(run / "acceptance.json", report)
        print(f"Acceptance: {rel(run / 'acceptance.json')}", flush=True)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
