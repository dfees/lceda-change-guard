"""Capture round-4 registered originals via separate disposable native EPRJ3 workspaces."""
import argparse
from pathlib import Path
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from baseline import ROOT
from copper import partitions
from copper_capture import capture_copper, copper_at
from dry_run import before_values
from eda_review.evidence import folder, project_path, readlocal, rel, verify_native
from eda_snapshot.client import Cli, bridge_lock, copy_fixture, editor_session, manifest, wait_for_tree, write_json
from eda_snapshot.native_drc import execute, project_targets
from eda_snapshot.review_capture import attest, capture


RUNS = ROOT / "evidence/change-guard/round4"
WORK = ROOT / "fixture/.change-guard-round4"


def fixture(entry):
    source = project_path(entry["project"])
    if not entry.get("ok") or not source.is_relative_to(WORK) or source.suffix.lower() != ".eprj3":
        raise ValueError("The test runner accepts only its project-owned round4 EPRJ3 fixture.")
    expected = manifest(source)
    if entry["sourceManifest"] != expected:
        raise ValueError("The registered project no longer matches the complete file manifest.")
    return source, expected


def capture_case(work, source, expected, evidence):
    evidence.mkdir()
    out = evidence / "capture"
    cli = Cli()
    try:
        with editor_session(cli, work, evidence) as session:
            tree = wait_for_tree(cli, session)
            targets, skipped = project_targets(tree)
            pages = [target for target in targets if target["kind"] == "schematic"]
            if skipped or len(targets) != 3 or len(pages) != 2 or len({t["schematicUuid"] for t in pages}) != 1:
                raise ValueError("The authored fixture no longer contains one schematic with two pages and one PCB.")
            capture(cli, session, tree, out, "eprj3")
            capture_copper(cli, session, tree, out)
            execute(cli, session, project_path("change-guard/tests/read_round4_pages.js"),
                    {"projectUuid":tree["uuid"], "pages":[t["uuid"] for t in pages]}, out / "pages.raw.json")
    finally:
        after = manifest(source)
        write_json(evidence / "input-integrity.json", {"source":rel(source), "beforeSha256":expected,
                    "afterSha256":after, "inputUnchanged":after == expected})
        if after != expected:
            raise ValueError("Registered source changed.")
    attest(evidence, [out])
    return out


def edit_case(work, source, expected, evidence, mode, work_manifest=None):
    evidence.mkdir()
    cli = Cli()
    try:
        if manifest(work) != (expected if work_manifest is None else work_manifest):
            raise ValueError("Working project does not match the initial source bytes.")
        with editor_session(cli, work, evidence) as session:
            tree = wait_for_tree(cli, session)
            targets, skipped = project_targets(tree)
            pages = [target for target in targets if target["kind"] == "schematic"]
            pcb, = [target for target in targets if target["kind"] == "pcb"]
            if skipped or len(pages) != 2 or [t["name"] for t in pages] != ["P1", "P2"]:
                raise ValueError("Unexpected test page identities.")
            args = {"projectUuid": tree["uuid"], "pages": [t["uuid"] for t in pages],
                    "schematicUuid": pages[0]["schematicUuid"], "pcbUuid": pcb["uuid"], "mode": mode}
            actual = execute(cli, session, project_path("change-guard/tests/edit_round4_fixture.js"),
                             args, evidence / "edit.raw.json")
            if actual.get("applied") is not True:
                raise ValueError("Fixture change was not saved.")
    finally:
        if manifest(source) != expected:
            raise ValueError("Registered original changed during test-only edit.")



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registration", required=True, type=Path)
    parser.add_argument("--mode", choices=("probe", "prepare"), default="probe")
    args = parser.parse_args()
    file = project_path(rel(args.registration.absolute()))
    if not file.is_relative_to(RUNS):
        parser.error("Use a local round4 fixture registration.")
    source, expected = fixture(readlocal(file))
    run = folder("evidence", "change-guard", "round4", f"baseline-{uuid4().hex[:8]}", create=True)
    print(f"Evidence: {rel(run)}", flush=True)
    result = {"ok":False, "registration":rel(file)}
    try:
        work = copy_fixture(source, run.name, expected, work_folder=".change-guard-round4")
        with bridge_lock():
            if args.mode == "prepare":
                edit_case(work, source, expected, run / "edit", "prepare")
            left = capture_case(work, source, expected, run / "before")
        snapshot = readlocal(left / "project.json")
        if args.mode == "prepare":
            old_values = {ref: before_values(snapshot, "Board1", ref)
                          for ref in ("R7", "R2", "C12", "R8")}
            required = {"R7":"10k", "R2":"22k", "C12":"100nF", "R8":"33k"}
            if any(set(values.values()) != {required[ref]} for ref, values in old_values.items()):
                raise ValueError("Prepared design has inconsistent target values.")
            native = verify_native(left / "project.json", snapshot, left / "drc.json")
            graph = partitions(copper_at(left / "project.json"), snapshot)
            result.update(project=rel(work), sourceManifest=manifest(work), values=old_values,
                          nativeStatuses={check["target"]["name"]:check["status"] for check in native},
                          padGroups=graph["padGroups"])
        result.update(ok=True, snapshot=rel(left / "project.json"), drc=rel(left / "drc.json"),
                      copper=rel(left / "copper-evidence.json"), pages=rel(left / "pages.raw.json"),
                      readIssues=snapshot["readIssues"])
    except Exception as error:
        result["error"] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        result["sourceUnchanged"] = manifest(source) == expected
        result["ok"] = result["ok"] and result["sourceUnchanged"]
        write_json(run / "result.json", result)
    print(f"Baseline: {rel(run / 'result.json')}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
