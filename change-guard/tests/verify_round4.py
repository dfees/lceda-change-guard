"""Run native T2/T3 fault injection on separate copies and verify genuine evidence."""
import argparse
from itertools import combinations
from pathlib import Path
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

from copper_capture import compare_copper
from dry_run import before_values
from eco import add_copper, compare, delta, facts, native_delta
from eda_review.evidence import folder, project_path, readlocal, rel
from eda_review.inventory import data_items
from eda_snapshot.client import bridge_lock, copy_fixture, manifest, write_json
from run_round4_fixture import RUNS, WORK, capture_case, edit_case, fixture


def groups(snapshot):
    board, = snapshot["boards"]
    sch = board["schematic"]
    scopes = {}
    for page in sch["pages"]:
        for row in data_items(page["components"], "page components"):
            if row["type"] == "part":
                name = row["designator"]
                if name in scopes:
                    raise ValueError(f"Ambiguous schematic designator {name}")
                scopes[name] = page["name"]
    sets = []
    for context in sch["exports"]:
        by_name = {}
        for net in data_items(context["netlist"], "native schematic netlist"):
            by_name[net["name"]] = sorted({f"{pin['designator']}.{pin['number']}" for pin in net["connections"]
                                         if pin.get("canvasMatch") == "matched" and pin["designator"] in scopes})
            if len(by_name[net["name"]]) != len(net["connections"]):
                raise ValueError("Schematic netlist endpoints are incomplete.")
        sets.append(by_name)
    if not sets or any(version != sets[0] for version in sets):
        raise ValueError("Native netlist exports disagree across sheets.")
    return {name: [{"pin":pin,"page":scopes[pin.rsplit(".",1)[0]]} for pin in members]
            for name,members in sets[0].items()}


def split_evidence(before, after):
    old, new = groups(before), groups(after)

    def across_pages(networks):
        return {tuple(sorted((a["pin"], b["pin"]))) for members in networks.values()
                for a, b in combinations(members, 2) if a["page"] != b["page"]}

    a, b = across_pages(old), across_pages(new)
    return {"before":old, "after":new, "removedCrossPagePairs":sorted(a-b), "addedCrossPagePairs":sorted(b-a)}


def logical_agreement(snapshot, schematic):
    board, = snapshot["boards"]
    expected = {}
    for net, members in schematic.items():
        for entry in members:
            pin = entry["pin"]
            if pin in expected:
                raise ValueError(f"Ambiguous schematic endpoint {pin}")
            expected[pin] = net
    actual = {}
    for part in data_items(board["pcb"]["components"], "pcb components"):
        for pad in data_items(part["pads"], "pcb component pads"):
            endpoint = f"{part['designator']}.{pad['number']}"
            if endpoint in actual:
                raise ValueError(f"Ambiguous PCB endpoint {endpoint}")
            actual[endpoint] = pad["net"] or None
    diff = [{"pin":pin,"schematic":expected.get(pin),"pcb":actual.get(pin)}
            for pin in sorted(expected.keys() | actual.keys())
            if pin not in actual or expected.get(pin) != actual.get(pin)]
    return {"status":"match" if not diff else "different", "schematic":expected, "pcb":actual,
            "differences":diff}



def native_class(native):
    scopes = []
    for side in ("before", "after"):
        rows = native[side]
        by_document = {(row["scope"]["kind"], row["scope"]["uuid"]): row["status"] for row in rows}
        if (len(by_document) != len(rows)
                or sum(kind == "pcb" for kind, _ in by_document) != 1
                or sum(kind == "schematic" for kind, _ in by_document) != 2
                or set(by_document.values()) - {"pass", "violation"}):
            return "not_verified"
        scopes.append(by_document)
    before, after = scopes
    if before.keys() != after.keys():
        return "not_verified"
    if "violation" in after.values():
        return "native_alerted"
    return "native_clear" if set(before.values()) == {"pass"} else "not_verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, choices=("pass", "t2", "t2-value", "t2-merge", "t3"))
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--resync-t3", action="store_true", help="Run an additional full native PCB synchronization before final capture.")
    parser.add_argument("--linked-control", type=Path,
                        help="Compare the native split with a native C12 control derived from the same clean ancestor.")
    args = parser.parse_args()
    if args.linked_control and args.case != "t2-merge":
        parser.error("--linked-control is limited to the independent T2 merge comparison.")
    if args.resync_t3 and args.case != "t3":
        parser.error("--resync-t3 is limited to the independent T3 fixture.")
    left_entry = project_path(rel(args.before.absolute()))
    if not left_entry.is_relative_to(RUNS):
        parser.error("Use a round4 prepared baseline.")
    baseline = readlocal(left_entry)
    if args.case == "t2-merge":
        split_source = project_path(baseline["candidateProject"])
        if (baseline.get("case") != "t3" or not baseline.get("ok")
                or baseline.get("nativeClassification") != "native_clear"
                or not split_source.is_relative_to(WORK) or split_source.suffix != ".eprj3"):
            parser.error("Use a native-clear split control from this round.")
        source, expected = split_source, manifest(split_source)
    else:
        source, expected = fixture(baseline)
        left_path = project_path(baseline["snapshot"])
    linked = None
    if args.linked_control:
        linked_entry = project_path(rel(args.linked_control.absolute()))
        if not linked_entry.is_relative_to(RUNS):
            parser.error("Use a linked control from this round.")
        linked = readlocal(linked_entry)
        if (linked.get("case") != "t2-value" or not linked.get("ok")
                or linked.get("nativeClassification") != "native_clear"
                or linked.get("baseline") != baseline.get("baseline")):
            parser.error("The linked control must be a successful native C12 control from the same clean ancestor.")
    evidence = folder("evidence", "change-guard", "round4", f"{args.case}-{uuid4().hex[:8]}", create=True)
    print(f"Evidence: {rel(evidence)}", flush=True)
    result = {"ok":False, "case":args.case, "baseline":rel(left_entry)}
    try:
        if linked is not None:
            left_path = project_path(baseline["after"])
            work = project_path(linked["candidateProject"])
            if not work.is_relative_to(WORK) or work.suffix != ".eprj3" or work == source:
                raise ValueError("The linked control is not a distinct registered native file.")
            right_path = project_path(linked["after"])
            result.update(construction="same_ancestor_independent_native_revisions",
                          commonBaseline=baseline["baseline"], linkedControl=rel(linked_entry))
        else:
            work = copy_fixture(source, evidence.name, expected, work_folder=".change-guard-round4")
            with bridge_lock():
                if args.case == "t2-merge":
                    left_path = capture_case(work, source, expected, evidence / "before") / "project.json"
                    edit_case(work, source, expected, evidence / "edit-merge", args.case)
                    edit_case(work, source, expected, evidence / "route", "t2-merge-route", work_manifest=manifest(work))
                    edit_case(work, source, expected, evidence / "edit-values", "t2-value", work_manifest=manifest(work))
                    edit_case(work, source, expected, evidence / "resync", "t3-resync", work_manifest=manifest(work))
                else:
                    edit_case(work, source, expected, evidence / "edit", args.case)
                if args.case == "t3":
                    edit_case(work, source, expected, evidence / "cleanup", "t3-cleanup", work_manifest=manifest(work))
                if args.resync_t3:
                    edit_case(work, source, expected, evidence / "resync", "t3-resync", work_manifest=manifest(work))
                right = capture_case(work, source, expected, evidence / "reopened")
            right_path = right / "project.json"
        old, new = readlocal(left_path), readlocal(right_path)
        split = split_evidence(old, new)
        copper = compare_copper(left_path, right_path, old, new)
        native = native_delta(old, new, left_path, right_path)
        logical = {"before":logical_agreement(old,split["before"]), "after":logical_agreement(new,split["after"])}
        if args.case != "t3":
            change = {"board":"Board1","ref":"R7","field":"Value","before":"10k","after":"12k"}
            # This intentionally applies an additional C12 edit and a physical short only in the test copy.
            eco = compare(old, new, change)
            expected_r7 = set(before_values(old,"Board1","R7").values()) == {"10k"} and set(
                before_values(new,"Board1","R7").values()) == {"12k"}
            old_values, new_values = (before_values(snapshot,"Board1","C12") for snapshot in (old,new))
            detected = {"approvedR7":expected_r7, "logicalNamesUnchanged":split["before"] == split["after"],
                        "schematicAndPcbAgree":all(row["status"] == "match" for row in logical.values())}
            if args.case == "t2-merge":
                expected_merge = {("C12.2","R2.2"),("C12.2","R7.2"),("R2.2","R8.2"),("R7.2","R8.2")}
                del detected["logicalNamesUnchanged"]
                detected["schematicMerge"] = (set(split["addedCrossPagePairs"]) == expected_merge
                    and not split["removedCrossPagePairs"] and "LINK_PAGE2" not in split["after"])
                detected["copperMerge"] = (set(copper.get("mergedPairs", [])) == expected_merge
                    and not copper.get("splitPairs"))
            if args.case in ("t2", "t2-value", "t2-merge"):
                detected["unapprovedC12"] = set(old_values.values()) == {"100nF"} and set(new_values.values()) == {"220nF"} and any(
                    row["area"] == "bom" and row["locator"] == "C12" for row in eco["outsideScope"])
            if args.case == "t2":
                detected["copperMerge"] = ("R7.1", "R7.2") in copper.get("mergedPairs", [])
            elif args.case != "t2-merge":
                detected["copperUnchanged"] = copper["status"] == "verified_two_layer_geometry" and not any(
                    copper[key] for key in ("mergedPairs","splitPairs","padsAdded","padsRemoved","geometryChanges"))
            if args.case == "pass":
                detected["noExtraEdits"] = not (eco["outsideScope"] or eco["missingExpected"])
        else:
            actual = list(delta(facts(old), facts(new)).values())
            eco = {"schemaVersion":1, "expected":[], "actual":actual, "outsideScope":actual[:], "missingExpected":[],
                   "unverified":["PCB 走线、过孔和铜皮构成的物理连通", "PCB 铜皮与禁改区坐标的几何交叉"]}
            expected_split = {("C12.2","R2.2"),("C12.2","R7.2"),("R2.2","R8.2"),("R7.2","R8.2")}
            detected = {"schematicCrossPageSplit": set(split["removedCrossPagePairs"]) == expected_split
                        and not split["addedCrossPagePairs"] and {"LINK","LINK_PAGE2"} <= split["after"].keys(),
                        "copperSplit": set(copper.get("splitPairs", [])) == expected_split and not copper.get("mergedPairs")}
            detected["schematicAndPcbAgree"] = all(row["status"] == "match" for row in logical.values())
        add_copper(eco, copper)
        intent = {"beforeNetworks":split["before"], "mustPreserveEndpointMembers":True,
                  "authorizedValueChange":{"ref":"R7","before":"10k","after":"12k"} if args.case != "t3" else None}
        eco.update(schematicCrossPage=split, logicalAgreement=logical, nativeDrc=native, detected=detected,
                   intent=intent, nativeClassification=native_class(native))
        if args.case == "pass":
            detected["nativeChecksClear"] = eco["nativeClassification"] == "native_clear"
        write_json(evidence / "eco.json", eco)
        result.update(ok=all(detected.values()), nativeClassification=eco["nativeClassification"],
                      independentFindings=detected, copperStatus=copper["status"], eco=rel(evidence / "eco.json"),
                      originalProject=rel(source), candidateProject=rel(work), before=rel(left_path), after=rel(right_path),
                      nativeEvidenceBefore=rel(left_path.with_name("drc.json")),
                      nativeEvidenceAfter=rel(right_path.with_name("drc.json")))
    except Exception as error:
        result["error"] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        result["sourceUnchanged"] = manifest(source) == expected
        result["ok"] = result["ok"] and result["sourceUnchanged"]
        write_json(evidence / "result.json", result)
    print(f"Case: {rel(evidence / 'result.json')}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
