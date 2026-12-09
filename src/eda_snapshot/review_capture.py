"""Capture existing normalized project inventory and authenticated native DRC."""
from .client import sha256, write_json
from .drc_result import summarize
from .native_drc import check, project_targets
from .reader import SnapshotReader, generate_snapshot


def capture(cli, session, tree, folder, kind):
    folder.mkdir()
    api = folder / "api"
    api.mkdir()
    write_json(api / "tree.json", tree)
    model = generate_snapshot(tree, SnapshotReader(cli, session, api, tree["uuid"]))
    model["source"] = {"kind": "eda_capture", "format": kind}
    write_json(folder / "project.json", model)
    targets, skipped = project_targets(tree)
    checks = [check(cli, session, item, folder / f"target-{index}.raw.json")
              for index, item in enumerate(targets, 1)] + skipped
    drc = {"schemaVersion": 1, "step": 6, "project": model["project"], "checks": checks,
           "summary": summarize(checks)}
    write_json(folder / "drc.json", drc)


def attest(run, folders):
    for folder in folders:
        output = folder / "capture.json"
        files = ["project.json", "drc.json", "../session.json", "../input-integrity.json"]
        files.extend(path.name for path in sorted(folder.glob("target-*.raw.json")))
        write_json(output, {"schemaVersion": 1, "kind": "local_native_capture",
                            "files": {name: sha256(folder / name) for name in files}})


