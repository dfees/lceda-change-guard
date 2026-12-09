"""Probe the licensed, registered three-resistor project on an isolated copy."""
from pathlib import Path
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from baseline import source_fixture
from eda_review.evidence import folder, project_path, rel
from eda_snapshot.client import Cli, bridge_lock, copy_fixture, editor_session, manifest, wait_for_tree, write_json
from eda_snapshot.native_drc import execute, project_targets


def main():
    source, expected = source_fixture("t1-eprj3")
    assert manifest(source) == expected
    run = folder("evidence", "change-guard", "round4", f"copper-probe-{uuid4().hex[:8]}", create=True)
    print(f"Evidence: {rel(run)}", flush=True)
    copy = copy_fixture(source, run.name, expected, work_folder=".change-guard-round4")
    cli = Cli()
    try:
        with bridge_lock(), editor_session(cli, copy, run) as session:
            tree = wait_for_tree(cli, session)
            targets, _ = project_targets(tree)
            pcb, = [row for row in targets if row["kind"] == "pcb"]
            value = execute(cli, session, project_path("change-guard/read_copper.js"),
                            {"projectUuid": tree["uuid"], "pcbUuid": pcb["uuid"]}, run / "copper.raw.json")
            for key, row in value.items():
                if isinstance(row, dict) and "status" in row:
                    print(key, row["status"], str(row.get("value", row.get("reason")))[:750])
    finally:
        actual = manifest(source)
        write_json(run / "input-integrity.json", {"beforeSha256": expected, "afterSha256": actual,
                                                  "inputUnchanged": actual == expected})
        assert actual == expected


if __name__ == "__main__":
    main()
