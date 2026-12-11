"""Exercise the owned demo up to manual confirmation and verify a separately applied result."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "src")]

from change_approval import Refused, current, paths, proposal, propose, tree_stamp
from dry_run import before_values
from eco import native_delta
from eda_review.evidence import folder, project_path, readlocal, rel
from eda_snapshot.client import ReadError, manifest, sha256, write_json

BEIJING = timezone(timedelta(hours=8))
REQUEST = "请将 R7 的阻值由 10k 改为 20k。"
POLICY = "change-guard/examples/round8-r7-20k-constraints.json"


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def stamp():
    return datetime.now(BEIJING).isoformat(timespec="seconds")


def cli(run, name, *args, expected=0, json_result=False):
    command = [sys.executable, "-X", "utf8", "-B", *args]
    try:
        process = subprocess.run(command, cwd=ROOT, input=b"", capture_output=True, timeout=160, check=False)
    except subprocess.TimeoutExpired as error:
        (run / (name + ".stdout")).write_bytes(error.stdout or b"")
        (run / (name + ".stderr")).write_bytes(error.stderr or b"")
        raise
    (run / (name + ".stdout")).write_bytes(process.stdout)
    (run / (name + ".stderr")).write_bytes(process.stderr)
    need(process.returncode == expected, f"{name} exited with code {process.returncode}")
    text = process.stdout.decode("utf-8").replace("\r\n", "\n")
    return json.loads(text) if json_result else text


def confirm_controls(run, plan, policy, baseline):
    report = {}
    first, _ = propose(plan, policy, baseline)
    target = project_path(first["target"])
    evidence, work = paths(first["id"])
    initial = tree_stamp(target.parent)
    refused = cli(run, "noninteractive-refusal", "change-guard/change.py", "apply", first["id"], expected=2,
                  json_result=True)
    need(refused.get("code") == "CONFIRMATION_REQUIRED" and tree_stamp(target.parent) == initial
         and not (evidence / "approval-receipt.json").exists() and not (work / "staging").exists(),
         "The no-confirmation control changed a project or did not refuse")
    report["noninteractive"] = {"status": "pass", "code": refused["code"], "target": first["target"],
                                "proposalSha256": sha256(evidence / "proposal.json"), "targetUnchanged": True}

    second, _ = propose(plan, policy, baseline)
    evidence, work = paths(second["id"])
    target = project_path(second["target"])
    initial = tree_stamp(target.parent)
    current(second, work)
    extra = target.parent / "round8-test-drift.txt"
    with extra.open("x", encoding="ascii") as stream:
        stream.write("Round 8 disposable output identity control.\n")
    try:
        current(second, work)
    except Refused as error:
        need(error.code == "TARGET_CHANGED", "Drift produced an unexpected rejection")
        report["targetDrift"] = {"status": "pass", "code": error.code, "target": second["target"],
                                 "addedTestMarker": rel(extra), "markerSha256": sha256(extra)}
    else:
        raise ValueError("The target drift control did not refuse")
    after = tree_stamp(target.parent)
    need(after["files"].keys() - initial["files"].keys() == {extra.name}
         and all(actual == after["files"].get(name) for name, actual in initial["files"].items())
         and not (evidence / "approval-receipt.json").exists() and not (work / "staging").exists(),
         "Target-drift control changed registered project contents or used an approval")
    return report


def preview_demo(run, report):
    registry = readlocal(project_path("fixture/change-guard/t1-eprj3.json"))
    need(registry["ok"] and registry["kind"] == "native_t1_fixture"
         and registry.get("design") == "change-guard/examples/round8-design.json",
         "Round 8 requires the owned single-page test board")
    source = project_path(registry["generated"])
    policy = project_path(POLICY)
    original = manifest(source)
    need(original == registry["generatedManifest"], "Registered fixture has changed")
    try:
        log = cli(run, "baseline", "change-guard/baseline.py", "--fixture", "t1-eprj3")
        found = re.findall(r"^Baseline: (evidence/change-guard/weeks2-3/baselines/t1-eprj3-[0-9a-f]{8}/baseline\.json)$", log, re.M)
        need(len(found) == 1, "The baseline command did not identify freshly collected evidence")
        baseline = project_path(found[0])
        snapshot = baseline.with_name("snapshot.json")
        commands = ("change-guard/request_plan.py", "--snapshot", rel(snapshot), "--constraints", POLICY)
        model = cli(run, "qwen-request", *commands, "--request", REQUEST, json_result=True)
        need(model["status"] == "planned" and model["modelAttempted"] and model["modelReturned"]
             and not model["edaStarted"], "Local Qwen did not return a valid plan")
        model_path = project_path(model["evidence"])
        prompt = model_path.with_name("prompt.txt")
        output = model_path.with_name("model.stdout.raw")
        need(REQUEST in prompt.read_text(encoding="utf-8") and output.stat().st_size,
             "Actual Chinese prompt and model response are required")
        proposal_path = project_path(model["plan"])
        preview = cli(run, "preview", "change-guard/preview.py", "--snapshot", rel(snapshot), "--constraints", POLICY,
                      "--plan", rel(proposal_path), "--baseline", rel(baseline), json_result=True)
        need(preview["status"] == "eligible" and not preview["approvalGranted"] and not preview["editorStarted"]
             and all(row["status"] == "baseline_observed" for row in preview["protections"]),
             "The approved-value preflight did not verify all registered protection baselines")
        ambiguous = cli(run, "ambiguous", *commands, "--request", "把 R7 改大一点。", expected=2, json_result=True)
        need(ambiguous["status"] == "clarify" and not ambiguous["modelAttempted"] and "plan" not in ambiguous,
             "Missing values should trigger clarification before inferring")
        out = cli(run, "out-of-policy", *commands, "--request", "将 R2 的阻值由 22k 改为 33k。", expected=1, json_result=True)
        need(out["status"] == "blocked" and out["modelReturned"] and "plan" not in out,
             "A parsed but unapproved request must not produce an executable plan")
        report.update(baseline=rel(baseline), snapshot=rel(snapshot), constraint=POLICY, plan=rel(proposal_path),
                      source=rel(source), sourceManifest=original, model=model, modelPromptSha256=sha256(prompt),
                      modelOutputSha256=sha256(output), planSha256=sha256(proposal_path), preview=preview,
                      ambiguous=ambiguous, outsidePolicy=out)
        report["controls"] = confirm_controls(run, proposal_path, policy, baseline)
        report.update(status="awaiting_operator", approvedWrite="not_run", approvalReceiptIssued=False,
                      productionProjectWrite=False)
    finally:
        report["sourceUnchanged"] = manifest(source) == original
        need(report["sourceUnchanged"], "The registered round-8 source changed")


def check_applied(identifier):
    record, proposal_hash, run, work = proposal(identifier)
    receipt = readlocal(project_path(rel(run / "approval-receipt.json")))
    result = readlocal(project_path(rel(run / "result.json")))
    need(record["fixture"] == "t1-eprj3" and record["constraints"] == POLICY
         and readlocal(project_path("fixture/change-guard/t1-eprj3.json")).get("design")
         == "change-guard/examples/round8-design.json", "This is not the generated round-8 demo")
    need(receipt["kind"] == "explicit_one_time_confirmation" and receipt["proposalSha256"] == proposal_hash
         and receipt["canonicalPlanSha256"] == record["canonicalPlanSha256"]
         and receipt["target"] == record["target"] and receipt["targetStamp"] == record["targetStamp"]
         and record["issuedAtEpoch"] <= receipt["approvedAtEpoch"] < record["expiresAtEpoch"],
         "The applied result is missing a matching one-time approval")
    need(result["status"] == "applied" and result["sourceUnchanged"] is True and result["backupVerified"] is True,
         "Product did not deliver an integrity-verified copy")
    source, target = (project_path(record[key]) for key in ("source", "target"))
    need(manifest(source) == record["sourceManifest"] and manifest(target) == result["outputManifest"]
         and manifest(project_path(rel(work / "backup" / target.name))) == record["sourceManifest"],
         "Source, backup or delivered copy hashes differ")
    initial, reopened = (run / part / "capture/project.json" for part in ("initial", "reopened"))
    before, after = readlocal(initial), readlocal(reopened)
    original, changed = before_values(before, "Board1", "R7"), before_values(after, "Board1", "R7")
    need(set(original.values()) == {"10k"} and set(changed.values()) == {"20k"}, "Four native R7 readbacks are missing")
    eco = readlocal(project_path(result["eco"]))
    checks = native_delta(before, after, initial, reopened)
    need(len(eco["actual"]) == 4 and len(eco["expected"]) == 4 and not eco["outsideScope"] and not eco["missingExpected"]
         and not checks["added"] and not checks["unlocatedAfter"]
         and all({row["scope"]["name"]: row["status"] for row in checks[phase]}
                 == {"P1": "pass", "PCB1": "pass"} for phase in ("before", "after")),
         "ECO or raw native DRC does not match the confirmed R7-only change")
    return {"status": "applied_verified", "id": identifier, "target": record["target"], "source": record["source"],
            "receiptSha256": sha256(run / "approval-receipt.json"), "eco": result["eco"],
            "ecoSha256": sha256(project_path(result["eco"])), "before": original, "after": changed, "drc": checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--applied", help="Verify an operator-confirmed result without consuming the code again.")
    args = parser.parse_args()
    folder_name = "applied" if args.applied else "preflight"
    run = folder("evidence", "change-guard", "round8", create=True) / f"{folder_name}-{uuid4().hex[:8]}"
    run.mkdir()
    report = {"schemaVersion": 1, "startedBeijing": stamp(), "status": "not_verified"}
    try:
        if args.applied:
            report.update(check_applied(args.applied))
        else:
            preview_demo(run, report)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, ReadError, subprocess.SubprocessError) as error:
        report.update(status="not_verified", reason=str(error))
        print(str(error), file=sys.stderr)
    report["completedBeijing"] = stamp()
    write_json(run / "acceptance.json", report)
    print(f"Acceptance: {rel(run / 'acceptance.json')}", flush=True)
    return 0 if report["status"] in ("awaiting_operator", "applied_verified") else 1


if __name__ == "__main__":
    sys.exit(main())
