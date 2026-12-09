"""Construct an isolated native T1 input from the licensed-design resistor test board."""
from pathlib import Path
import sys
from uuid import uuid4

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from baseline import source_fixture
from dry_run import before_values
from eda_review.evidence import folder, project_path, readlocal, rel, verify_native
from eda_snapshot.client import Cli, bridge_lock, copy_fixture, editor_session, fixture_files, manifest, wait_for_tree, write_json
from eda_snapshot.native_drc import execute, project_targets
from eda_snapshot.review_capture import attest, capture
from guard_evidence import verify_network


def main():
    name = f"t1-{uuid4().hex[:12]}"
    dest = folder("fixture", ".change-guard-t1", name, create=True)
    evidence = folder("evidence", "change-guard", "controlled-acceptance", name, create=True)
    print(f"Evidence: {rel(evidence)}", flush=True)
    result = {"ok": False}
    registry = folder("fixture", "change-guard", create=True) / "t1-eprj3.json"
    if registry.exists() or registry.is_symlink():
        raise ValueError("T1 fixture already registered; preserve the validated original.")
    source, expected = source_fixture("resistor-eprj2")
    if manifest(source) != expected:
        raise ValueError("Independent source hash drifted.")
    cli = Cli()
    try:
        queries = {}
        for role in ("SCH_PrimitiveComponent", "PCB_PrimitiveComponent"):
            queries[role] = cli.command("doc", "api", "--class-name", role, "--method-name", "modify")
            if "designator" not in queries[role]["params"][1]["typeFields"]:
                raise ValueError("Installed documentation does not advertise an editable designator.")
        for role, method in (("SYS_FileManager", "getProjectFile"),
                             ("SYS_FileManager", "importProjectByProjectFile")):
            queries[method] = cli.command("doc", "api", "--class-name", role, "--method-name", method)
        write_json(evidence / "api.json", queries)
        renamed = copy_fixture(source, name, expected, work_folder=".change-guard-work")
        create, check = evidence / "generate", evidence / "verified"
        create.mkdir()
        check.mkdir()
        with bridge_lock():
            with editor_session(cli, renamed, create) as session:
                tree = wait_for_tree(cli, session)
                docs, skipped = project_targets(tree)
                if skipped or len(docs) != 2 or {row["boardName"] for row in docs} != {"Board1"}:
                    raise ValueError("Unexpected independent three-resistor documents.")
                sch, = [target for target in docs if target["kind"] == "schematic"]
                pcb, = [target for target in docs if target["kind"] == "pcb"]
                convert = execute(cli, session, project_path("change-guard/tests/create_t1.js"),
                                  {"projectUuid": tree["uuid"], "page": sch["uuid"], "schematicUuid": sch["schematicUuid"],
                                   "pcb": pcb["uuid"], "destination": dest.as_posix()}, create / "native-conversion.json")
                if not (convert.get("imported") or {}).get("uuid"):
                    raise ValueError("The vendor importer did not identify a native EPRJ3 project.")
            generated, = [file for file in fixture_files(dest) if file.suffix.lower() == ".eprj3"]
            initial = manifest(generated)
            if not any(path.endswith(".esch2") for path in initial) or not any(path.endswith(".epcb2") for path in initial):
                raise ValueError("Official import did not produce both native documents.")
            result.update(generated=rel(generated), importEvidence=rel(create / "native-conversion.json"))
            work = copy_fixture(generated, name + "-check", initial, work_folder=".change-guard-work")
            with editor_session(cli, work, check) as session:
                capture(cli, session, wait_for_tree(cli, session), check / "capture", "eprj3")
        after = manifest(generated)
        write_json(check / "input-integrity.json", {"source": rel(generated), "beforeSha256": initial,
                                                   "afterSha256": after, "inputUnchanged": initial == after})
        attest(check, [check / "capture"])
        project = check / "capture/project.json"
        snapshot = readlocal(project)
        values = before_values(snapshot, "Board1", "R7")
        checks = verify_native(project, snapshot, project.with_name("drc.json"))
        baseline = {net: verify_network(snapshot["boards"][0], net) for net in ("LINK", "RETURN")}
        if (initial != after or manifest(source) != expected or snapshot["readIssues"] or set(values.values()) != {"10k"}
                or len(checks) != 2 or any(row["status"] != "pass" for row in checks)
                or any(row["conflict"] for row in baseline.values())):
            raise ValueError("The independent R7 sample failed baseline checks.")
        result.update(ok=True, kind="native_t1_fixture", generatedManifest=after,
                      original=rel(source), originalManifest=expected, r7Before=values,
                      nativeDrc=rel(project.with_name("drc.json")), logicalNets=baseline,
                      snapshot=rel(project))
        write_json(registry, result)
    except Exception as error:
        result["error"] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        result["independentSourceUnchanged"] = manifest(source) == expected
        write_json(evidence / "fixture.json", result)
    print(f"Fixture: {rel(evidence / 'fixture.json')}")
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
