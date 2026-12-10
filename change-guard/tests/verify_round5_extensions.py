"""Native extension controls for a footprint/catalog replacement and a moved return pour."""
import argparse
from datetime import datetime
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

from copper_capture import compare_copper, compare_pours
from create_round5_fixture import WORK_FOLDER, create
from eco import add_pour_definitions, delta, facts, footprint_catalog_changes, native_delta
from eda_review.evidence import folder, project_path, readlocal, rel
from eda_snapshot.client import Cli, ReadError, bridge_lock, copy_fixture, editor_session, manifest, wait_for_tree, write_json
from eda_snapshot.native_drc import execute, project_targets
from run_round4_fixture import capture_case
from verify_round4 import groups, logical_agreement, native_class
from verify_round5 import BEIJING, make_revision


def catalogue(run):
    started = perf_counter()
    first, second = [make_revision(run, label, create(metadata=variant), "prepare-owned", resync=True)
                     for label, variant in (("T4-before","original"), ("T4-after","changed"))]
    before_path, after_path = [project_path(row["snapshot"]) for row in (first, second)]
    old, new = readlocal(before_path), readlocal(after_path)
    old_facts, new_facts = facts(old), facts(new)
    changes = list(delta(old_facts, new_facts).values())
    findings = footprint_catalog_changes(old_facts, new_facts, changes)
    native = native_delta(old, new, before_path, after_path)
    concordance = [logical_agreement(row,groups(row))["status"] for row in (old,new)]
    locate = {rule: sorted({row["side"] for row in findings
                            if row["ruleId"] == rule and row["ref"] == "C12" and row["evidenceStatus"] == "observed"})
              for rule in ("FOOTPRINT_CHANGED","LCSC_PART_CHANGED")}
    details = {"revisions":[first,second],"findings":findings,"native":native,
               "edaVersions":[row["edaVersion"] for row in (first,second)],"logicalAgreement":concordance,
               "nativeClassification":native_class(native),"locatedSides":locate,
               "physical":compare_copper(before_path, after_path, old, new),
               "catalogScope":"native_fixture_bom_fields; purchase suitability not tested"}
    details["status"] = "pass" if all(value == ["pcb","schematic"] for value in locate.values()) else "not_verified"
    details["elapsedSeconds"] = round(perf_counter()-started,3)
    return details


def pour_revision(run, label, source, expected, mode, primitive_id=None):
    working = copy_fixture(source, f"{run.name}-{label}", expected, work_folder=WORK_FOLDER)
    location = run / label
    location.mkdir()
    editor = location / "edit"
    editor.mkdir()
    cli = Cli()
    try:
        with bridge_lock():
            with editor_session(cli, working, editor) as session:
                tree = wait_for_tree(cli, session)
                targets, skipped = project_targets(tree)
                pcb, = [item for item in targets if item["kind"] == "pcb"]
                if skipped or pcb["name"] != "PCB1":
                    raise ValueError("Unexpected Round 5 pour design.")
                edit = execute(cli, session, HERE / "tests/edit_round5_pour.js",
                               {"projectUuid":tree["uuid"], "pcbUuid":pcb["uuid"], "mode":mode,
                                "primitiveId":primitive_id}, editor / "edit.raw.json")
            capture = capture_case(working, source, expected, location / "reopened")
    finally:
        if manifest(source) != expected:
            raise ValueError("Round 5 pour source changed")
    return working, capture / "project.json", edit


def poured(run, registration):
    started = perf_counter()
    if registration is None:
        seed = make_revision(run, "T5-seed", create(), "prepare-owned", resync=True)
        source = project_path(seed["project"])
        expected = seed["projectSha256"]
    else:
        stored = readlocal(registration)
        source = project_path(stored["project"])
        if not source.is_relative_to(HERE.parent / "fixture" / WORK_FOLDER) or source.suffix != ".eprj3":
            raise ValueError("Only a Round 5 registered native fixture can be used.")
        expected = stored["sourceManifest"]
    before_copy, left, initial_edit = pour_revision(run, "T5-before", source, expected, "create")
    frozen = manifest(before_copy)
    after_copy, right, changed_edit = pour_revision(run, "T5-after", before_copy, frozen, "move", initial_edit["id"])
    old, new = readlocal(left), readlocal(right)
    definitions = compare_pours(left, right, old, new)
    native = native_delta(old, new, left, right)
    copper = compare_copper(left, right, old, new)
    eco = {"outsideScope": [], "unverified": [], "nativeDrc":native}
    add_pour_definitions(eco, definitions)
    rows = definitions.get("changes", [])
    moved = (len(rows) == 1 and all(isinstance(rows[0].get(side), dict) and rows[0][side]["net"] == "RETURN" and
                                  rows[0][side]["layer"] == 1 for side in ("before","after"))
             and rows[0]["before"]["polygon"] != rows[0]["after"]["polygon"])
    return {
        "status": "pass" if moved else "not_verified", "before":rel(left),"after":rel(right),
        "nativeClassification":native_class(native), "nativeDrc":native,
        "edaVersions":[readlocal(row.parent.parent / "session.json")["started"]["bridgeVersion"] for row in (left,right)],
        "pourDefinitions":definitions, "actualCopperPartitions":copper, "eco":eco,
        "editReadback":{"before":initial_edit,"after":changed_edit},
        "sourceUnchanged":manifest(source) == expected and manifest(before_copy) == frozen,
        "candidateProject":rel(after_copy),"elapsedSeconds":round(perf_counter()-started,3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("T4","T5"), action="append")
    parser.add_argument("--linked-registration", type=Path, help="Reuse a registered Round 5 linked base for T5.")
    args = parser.parse_args()
    (HERE.parent / "evidence").mkdir(exist_ok=True)
    run = folder("evidence","change-guard","round5",f"extensions-{uuid4().hex[:8]}",create=True)
    print(f"Extensions: {rel(run)}",flush=True)
    begin = perf_counter()
    selected = args.case or ["T4","T5"]
    report = {"schemaVersion":1,"evidenceKind":"local_native_eprj3","cases":{}}
    for case in dict.fromkeys(selected):
        try:
            row = catalogue(run) if case == "T4" else poured(run,args.linked_registration)
        except (ReadError, OSError, ValueError, KeyError) as error:
            row = {"status":"not_verified","reason":str(error)}
        report["cases"][case] = row
        print(f"{case}: {row['status']}",flush=True)
    report["completedBeijing"] = datetime.now(BEIJING).isoformat(timespec="seconds")
    report["elapsedSeconds"] = round(perf_counter()-begin,3)
    report["ok"] = all(row["status"] == "pass" for row in report["cases"].values())
    write_json(run/"acceptance.json",report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
