"""Generate, initialize and register the owned native single-page demo fixture."""
from pathlib import Path
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

from copper_capture import capture_copper, copper_at
from copper import partitions
from create_round5_fixture import create
from dry_run import before_values
from eda_review.evidence import folder, project_path, readlocal, rel, verify_native
from eda_snapshot.client import Cli, bridge_lock, copy_fixture, editor_session, manifest, sha256, wait_for_tree, write_json
from eda_snapshot.native_drc import execute, project_targets
from eda_snapshot.review_capture import attest, capture
from guard_evidence import verify_network


def documents(tree):
    targets, skipped = project_targets(tree)
    if skipped or sorted((item["kind"], item["name"], item["boardName"]) for item in targets) != [
        ("pcb", "PCB1", "Board1"), ("schematic", "P1", "Board1")
    ]:
        raise ValueError("Unexpected owned demo document scope")
    pcb, sch = sorted(targets, key=lambda item: item["kind"])
    return {"projectUuid": tree["uuid"], "page": sch["uuid"], "schematicUuid": sch["schematicUuid"], "pcb": pcb["uuid"]}


def main():
    registry = folder("fixture", "change-guard", create=True) / "t1-eprj3.json"
    if registry.exists() or registry.is_symlink():
        raise ValueError("Keep the registered demo fixture and reuse its baseline entry point")
    style = project_path("change-guard/examples/round8-design.json")
    run = folder("evidence", "change-guard", "round8", create=True) / f"fixture-{uuid4().hex[:8]}"
    run.mkdir()
    print(f"Fixture evidence: {rel(run)}", flush=True)
    evidence = {"ok": False, "design": rel(style), "designSha256": sha256(style)}
    try:
        seed_path = create(design=readlocal(style))
        seed = readlocal(seed_path)
        source = project_path(seed["project"])
        expected = seed["sourceManifest"]
        evidence["seed"] = rel(seed_path)
        target = copy_fixture(source, run.name, expected, work_folder=".change-guard-t1")
        verified = run / "verified"
        initialize = run / "initialize"
        for path in (initialize, verified):
            path.mkdir()
        cli = Cli()
        with bridge_lock():
            with editor_session(cli, target, initialize) as session:
                tree = wait_for_tree(cli, session)
                result = execute(cli, session, project_path("change-guard/tests/prepare_round8_fixture.js"),
                                 documents(tree), initialize / "initialize.raw.json")
                if result.get("applied") is not True:
                    raise ValueError("Native fixture setup did not persist")
            registered = manifest(target)
            disposable = copy_fixture(target, run.name + "-verify", registered, work_folder=".change-guard-work")
            with editor_session(cli, disposable, verified) as session:
                tree = wait_for_tree(cli, session)
                documents(tree)
                capture(cli, session, tree, verified / "capture", "eprj3")
                capture_copper(cli, session, tree, verified / "capture")
        after = manifest(target)
        unchanged = registered == after and manifest(source) == expected
        write_json(verified / "input-integrity.json", {"source": rel(target), "beforeSha256": registered,
                                                       "afterSha256": after, "inputUnchanged": unchanged})
        out = verified / "capture"
        attest(verified, [out])
        project = out / "project.json"
        snapshot = readlocal(project)
        checks = verify_native(project, snapshot, out / "drc.json")
        values = {ref: before_values(snapshot, "Board1", ref) for ref in ("R7", "R2")}
        nets = {net: verify_network(snapshot["boards"][0], net) for net in ("LINK", "RETURN")}
        geometry = partitions(copper_at(project), snapshot)
        if (not unchanged or snapshot["readIssues"] or any(row["status"] != "pass" for row in checks)
                or set(values["R7"].values()) != {"10k"} or set(values["R2"].values()) != {"22k"}
                or any(row["conflict"] for row in nets.values())):
            raise ValueError("Owned round-8 project did not meet the native baseline")
        evidence.update(ok=True, kind="native_t1_fixture", generated=rel(target), generatedManifest=after,
                        values=values, logicalNets=nets, nativeDrc=rel(out / "drc.json"), readback=rel(project),
                        padGroups=geometry["padGroups"], sourceUnchanged=unchanged)
        write_json(registry, evidence)
    except Exception as error:
        evidence["error"] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        write_json(run / "result.json", evidence)
    print(f"Fixture: {rel(run / 'result.json')}", flush=True)
    return 0 if evidence["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
