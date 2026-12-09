"""Import the authored two-page four-device fixture via a vendor exchange package."""
from base64 import b64encode
from collections import Counter
import json
from pathlib import Path
import sys
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from baseline import source_fixture
from eda_review.evidence import folder, project_path, rel
from eda_snapshot.client import Cli, bridge_lock, copy_fixture, editor_session, fixture_files
from eda_snapshot.client import manifest, sha256, wait_for_tree, write_json
from eda_snapshot.native_drc import execute


NAME = "change-guard-cross-page"
SOURCE = "fixture/.change-guard-round4/round4-authored/generated"


def line(kind, value, key=None):
    outer = {"type": kind, "ticket": 1}
    if key is not None:
        outer["id"] = key
    return json.dumps(outer, ensure_ascii=False) + "||" + json.dumps(value, ensure_ascii=False) + "|"


def package(generated, out):
    """The same V3 exchange and legacy schematic coordinate convention verified in the first fixture."""
    index = json.loads((generated / f"{NAME}.eprj3").read_text(encoding="utf-8"))
    board, = index["profile"]["boards"].values()
    docs = {}
    priorities = {".esch2": 0, ".ecfg": 1, ".epcb2": 2}
    files = sorted((p for p in fixture_files(generated) if p.suffix in priorities),
                   key=lambda p: (priorities[p.suffix], p.as_posix()))
    for path in files:
        entries = None
        for record in path.read_text(encoding="utf-8").splitlines():
            if not record:
                continue
            outer, payload = record.split("||", 1)
            meta = json.loads(outer)
            if meta["type"] == "DOCHEAD":
                head = json.loads(payload.removesuffix("|"))
                key = head["docType"], head["uuid"]
                entries = []
                docs.setdefault(key, entries)
            if entries is None:
                raise ValueError(f"No document header in {path.name}")
            if key[0] == "SCH_PAGE" and payload.removesuffix("|"):
                data = json.loads(payload.removesuffix("|"))
                if isinstance(data, dict):
                    for axis in ("y", "startY", "endY"):
                        if type(data.get(axis)) in (int, float):
                            data[axis] = -data[axis]
                    data.pop("yAxisDirection", None)
                record = outer + "||" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "|"
            entries.append(record)
            if key[0] == "SCH_PAGE" and meta["type"] == "DOCHEAD":
                entries.append(line("CANVAS", {"originX": 0, "originY": 0}, "CANVAS"))
    board_head = {"docType":"BOARD", "uuid":board["uuid"], "client":index["owner_uuid"],
                  "updateTime":0, "version":"0", "editVersion":"4.1.126", "user":{}}
    docs["BOARD", board["uuid"]] = [line("DOCHEAD", board_head),
        line("META", {"title":board["title"], "zIndex":board["zIndex"]}, "META")]
    docs["CONFIG", "CONFIG"] = [line("DOCHEAD", {**board_head, "docType":"CONFIG", "uuid":"CONFIG"}),
                                line("META", {"defaultSheet": ""}, "META")]
    order = {kind: i for i, kind in enumerate(("FOOTPRINT","SYMBOL","DEVICE","BOARD","SCH","SCH_PAGE","PCB","CONFIG"))}
    serialized = "\n".join(record for (kind, _), entries in sorted(docs.items(), key=lambda row: order[row[0][0]])
                           for record in entries)
    archive_path = out / f"{NAME}.epro2"
    with ZipFile(archive_path, "x", ZIP_DEFLATED) as archive:
        archive.writestr("project2.json", json.dumps({"title":NAME,"cbb_project":0,"editorVersion":"4.1.126",
                         "introduction":"","description":"","custom_tags":""}))
        archive.writestr(f"{NAME}.epru", serialized)
        archive.writestr("IMAGE/", "")
    with ZipFile(archive_path) as archive:
        if archive.testzip() is not None:
            raise ValueError("Exchange package damaged.")
    return archive_path, dict(Counter(kind for kind, _ in docs))


def main():
    name = f"import-{uuid4().hex[:8]}"
    evidence = folder("evidence", "change-guard", "round4", name, create=True)
    target = folder("fixture", ".change-guard-round4", name, create=True)
    print(f"Evidence: {rel(evidence)}", flush=True)
    result = {"ok":False}
    source, expected = source_fixture("t1-eprj3")
    try:
        if manifest(source) != expected:
            raise ValueError("Bootstrap fixture no longer matches the previous acceptance.")
        generated = project_path(SOURCE)
        archive, counts = package(generated, evidence)
        if counts.get("SCH_PAGE") != 2 or counts.get("PCB") != 1:
            raise ValueError(f"Unexpected document scopes {counts}")
        encoded = b64encode(archive.read_bytes()).decode("ascii")
        if len(encoded) > 28000:
            raise ValueError("Package exceeds the bounded Windows CLI transport.")
        working = copy_fixture(source, name + "-bootstrap", expected, work_folder=".change-guard-round4")
        cli = Cli()
        with bridge_lock(), editor_session(cli, working, evidence) as session:
            tree = wait_for_tree(cli, session)
            imported = execute(cli, session, project_path("change-guard/tests/import_round4.js"),
                               {"projectUuid":tree["uuid"], "encoded":encoded, "destination":target.as_posix()},
                               evidence / "import.raw.json")
            if not (imported.get("imported") or {}).get("uuid"):
                raise ValueError("Native importer did not identify a project.")
        project, = [file for file in fixture_files(target) if file.suffix == ".eprj3"]
        checksum = manifest(project)
        if sum(path.endswith(".esch2") for path in checksum) != 2 or not any(path.endswith(".epcb2") for path in checksum):
            raise ValueError("Native import did not produce both sheets and PCB.")
        result.update(ok=True, project=rel(project), sourceManifest=checksum, documents=counts,
                      archive={"path":rel(archive),"sha256":sha256(archive)})
    except Exception as error:
        result["error"] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        result["bootstrapUnchanged"] = manifest(source) == expected
        result["ok"] = result["ok"] and result["bootstrapUnchanged"]
        write_json(evidence / "result.json", result)
    print(f"Registration: {rel(evidence / 'result.json')}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
