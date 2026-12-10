"""Run the team's native EPRJ3 acceptance matrix without historical fixtures or model files."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

from copper_capture import compare_copper
from create_round5_fixture import WORK_FOLDER, create
from dry_run import before_values
from eco import add_copper, compare, delta, facts, native_delta
from eda_review.evidence import folder, project_path, readlocal, rel, verify_native
from eda_snapshot.client import ReadError, bridge_lock, copy_fixture, manifest, write_json
from run_round4_fixture import capture_case, edit_case
from verify_round4 import groups, logical_agreement, native_class, split_evidence

R7 = {"board": "Board1", "ref": "R7", "field": "Value", "before": "10k", "after": "12k"}
C12 = ("100nF", "220nF")
CROSS_PAGE = {("C12.2", "R2.2"), ("C12.2", "R7.2"), ("R2.2", "R8.2"), ("R7.2", "R8.2")}
BEIJING = timezone(timedelta(hours=8))


def make_revision(run, label, registration, mode, *, resync=False):
    begin = perf_counter()
    evidence = run / label
    evidence.mkdir()
    registered = readlocal(registration)
    source = project_path(registered["project"])
    expected = registered["sourceManifest"]
    work = copy_fixture(source, f"{run.name}-{label}", expected, work_folder=WORK_FOLDER)
    try:
        with bridge_lock():
            edit_case(work, source, expected, evidence / "edit", mode)
            if resync:
                edit_case(work, source, expected, evidence / "sync", "t3-resync", work_manifest=manifest(work))
            captured = capture_case(work, source, expected, evidence / "reopened")
    finally:
        if manifest(source) != expected:
            raise ValueError(f"{label} changed its registered input.")
    snapshot = captured / "project.json"
    native = verify_native(snapshot, readlocal(snapshot), captured / "drc.json")
    return {"nativeFormat": "eprj3", "source": rel(source), "sourceUnchanged": True, "project": rel(work),
            "projectSha256": manifest(work), "registration": rel(registration), "snapshot": rel(snapshot),
            "nativeStatuses": {row["target"]["name"]: row["status"] for row in native},
            "edaVersion": readlocal(captured.parent / "session.json")["started"]["bridgeVersion"],
            "elapsedSeconds": round(perf_counter() - begin, 3)}


def changed_value(old, new, ref, expected):
    return all(set(before_values(snapshot, "Board1", ref).values()) == {value}
               for snapshot, value in zip((old, new), expected))


def measured_case(run, name, left, right, expected_alerts, expected_native):
    begin = perf_counter()
    left_path, right_path = (project_path(x["snapshot"]) for x in (left, right))
    old, new = readlocal(left_path), readlocal(right_path)
    networks = split_evidence(old, new)
    geometry = compare_copper(left_path, right_path, old, new)
    if name == "T3":
        actual = list(delta(facts(old), facts(new)).values())
        changes = {"schemaVersion": 1, "expected": [], "actual":actual, "outsideScope":actual[:],
                   "missingExpected": [], "unverified": ["PCB 走线、过孔和铜皮构成的物理连通", "PCB 铜皮与禁改区坐标的几何交叉"]}
    else:
        changes = compare(old, new, R7)
    add_copper(changes, geometry)
    agreement = {side: logical_agreement(snapshot, groups(snapshot))
                 for side, snapshot in (("before", old), ("after", new))}
    diagnosis = native_delta(old, new, left_path, right_path)
    native = native_class(diagnosis)

    physical = geometry["status"] == "verified_two_layer_geometry"
    alerts = set()
    if any(change.get("ref", change.get("locator")) == "C12" and change.get("field") in ("value", "Value")
           for change in changes["outsideScope"]):
        alerts.add("C12_VALUE")
    for direction, logical, actual in (("MERGED", "addedCrossPagePairs", "mergedPairs"),
                                        ("SPLIT", "removedCrossPagePairs", "splitPairs")):
        alerts.update(f"SCH_{direction}:{a}–{b}" for a, b in networks[logical])
        if physical:
            alerts.update(f"PCB_{direction}:{a}–{b}" for a, b in geometry[actual])
    if name == "T1" and changes["outsideScope"] and not alerts:
        alerts.add("UNEXPECTED_ECO")
    value_readback = name == "T3" or changed_value(old, new, "R7", ("10k", "12k"))
    if "C12_VALUE" in expected_alerts:
        value_readback = value_readback and changed_value(old, new, "C12", C12)
    complete = native != "not_verified" and physical and all(x["status"] == "match" for x in agreement.values())
    false_positive = sorted(alerts - expected_alerts)
    missed = sorted(expected_alerts - alerts) if complete else None
    outcome = ("not_verified" if not complete else "pass" if
               not false_positive and not missed and value_readback and not changes["missingExpected"]
               and native == expected_native else "fail")
    changes.update(schematicNetworks=networks, logicalAgreement=agreement, nativeDrc=diagnosis, nativeClassification=native)
    eco_file = run / f"{name}-eco.json"
    write_json(eco_file, changes)
    return {
        "status": outcome, "format": "eprj3", "edaVersions": [left["edaVersion"], right["edaVersion"]],
        "scope": {"logic": "native_schematic_endpoint_membership", "physical": geometry["status"]},
        "before": left["snapshot"], "after": right["snapshot"], "nativeClassification": native,
        "expectedNative": expected_native, "nativeBeforeAfter": {phase: diagnosis[phase] for phase in ("before", "after")},
        "nativeDiagnostics": diagnosis["added"], "eco": rel(eco_file), "reportDecision": (
            "not_verified" if not complete else "blocked" if changes["outsideScope"] else "allowed"),
        "expectedFindings": sorted(expected_alerts), "detected": sorted(alerts & expected_alerts),
        "falsePositives": false_positive, "missed": missed, "valueReadback": value_readback,
        "elapsedSeconds": round(perf_counter() - begin, 3),
        "acquisitionSeconds": {"before": left["elapsedSeconds"], "after": right["elapsedSeconds"]},
    }


def endpoint_expectations(direction):
    return {f"{side}_{direction}:{a}–{b}" for a, b in CROSS_PAGE for side in ("SCH", "PCB")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("T1", "T2", "T3", "T2-short"), action="append", help="Repeat to select cases. Default: all.")
    args = parser.parse_args()
    selected = set(args.case or ("T1", "T2", "T3", "T2-short"))
    (HERE.parent / "evidence").mkdir(exist_ok=True)
    run = folder("evidence", "change-guard", "round5", f"matrix-{uuid4().hex[:8]}", create=True)
    print(f"Matrix: {rel(run)}", flush=True)
    begin = perf_counter()
    report = {"schemaVersion": 1, "evidenceKind": "local_native_eprj3",
              "startedBeijing": datetime.now(BEIJING).isoformat(timespec="seconds"),
              "modelUsed": False, "cases": {}, "revisions": {}, "registrations": {}, "errors": {}}

    def revision(name, maker):
        print(f"Revision: {name}", flush=True)
        try:
            item = maker()
        except (ValueError, KeyError, OSError, RuntimeError, ReadError) as error:
            report["errors"][name] = str(error)
            return
        report["revisions"][name] = item

    def case(name, left, right, findings, native):
        a, b = [report["revisions"].get(key) for key in (left, right)]
        row = {"status": "not_verified", "nativeClassification": "not_verified",
               "expectedFindings": sorted(findings), "missed": None, "falsePositives": None}
        if a and b:
            row.update(before=a["snapshot"], after=b["snapshot"], edaVersions=[a["edaVersion"], b["edaVersion"]],
                       capturedNativeStatuses={"before":a["nativeStatuses"], "after":b["nativeStatuses"]})
            try:
                row = measured_case(run, name, a, b, findings, native)
            except (ValueError, KeyError, OSError, RuntimeError, ReadError) as error:
                row["reason"] = str(error)
        else:
            row["missingRevisions"] = [key for key, x in ((left, a), (right, b)) if not x]
        report["cases"][name] = row
        print(f"{name}: {row['status']}", flush=True)

    def construct(label, split=False):
        result = create(split)
        report["registrations"][label] = rel(result)
        item = make_revision(run, label, result, "prepare-owned", resync=True)
        write_json(run / f"{label}-registration.json", {"project":item["project"], "sourceManifest":item["projectSha256"]})
        return item

    try:
        revision("linked", lambda: construct("linked"))
        if "T1" in selected and "linked" in report["revisions"]:
            revision("r7-only", lambda: make_revision(run, "r7-only", run / "linked-registration.json", "pass-owned"))
        if selected & {"T2", "T3"}:
            revision("split", lambda: construct("split", True))
        if "T2" in selected and "linked" in report["revisions"]:
            revision("linked-c12", lambda: make_revision(run, "linked-c12",
                                                         run / "linked-registration.json", "t2-value-owned"))
        if "T2-short" in selected and "linked" in report["revisions"]:
            revision("linked-c12-short", lambda: make_revision(run, "linked-c12-short",
                                                               run / "linked-registration.json", "t2-owned"))
        if "T1" in selected:
            case("T1", "linked", "r7-only", set(), "native_clear")
        if "T2" in selected:
            case("T2", "split", "linked-c12", endpoint_expectations("MERGED") | {"C12_VALUE"}, "native_clear")
        if "T3" in selected:
            case("T3", "linked", "split", endpoint_expectations("SPLIT"), "native_clear")
        if "T2-short" in selected:
            refs = ("C12", "R2", "R7", "R8")
            short = {f"PCB_MERGED:{a}–{b}" for left in refs for right in refs
                     for a, b in [sorted((f"{left}.1", f"{right}.2"))]}
            case("T2-short", "linked", "linked-c12-short", short | {"C12_VALUE"}, "native_alerted")
    finally:
        report["elapsedSeconds"] = round(perf_counter() - begin, 3)
        report["completedBeijing"] = datetime.now(BEIJING).isoformat(timespec="seconds")
        report["ok"] = selected == report["cases"].keys() and all(row["status"] == "pass" for row in report["cases"].values())
        write_json(run / "acceptance.json", report)
    print(f"Acceptance: {rel(run / 'acceptance.json')}", flush=True)
    return 0 if report["ok"] else 1



if __name__ == "__main__":
    sys.exit(main())
