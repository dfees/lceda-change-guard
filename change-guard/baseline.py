"""在固定的本地测试副本上生成改前快照及来源证明。"""
import argparse
from pathlib import Path
import sys
from uuid import uuid4

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eda_review.evidence import folder, project_path, readlocal, rel
from eda_snapshot.client import Cli, EXE, bridge_lock, copy_fixture, editor_session, manifest
from eda_snapshot.client import sha256, wait_for_tree, write_json
from eda_snapshot.reader import SnapshotReader, generate_snapshot


REGISTRY = {
    "resistor-eprj2": "fixture/desktop-review/independent-resistor.json",
    "official-eprj3": "evidence/stage6/format/format-4f793487/result.json",
    "t1-eprj3": "fixture/change-guard/t1-eprj3.json",
}


def source_fixture(sample):
    registered = readlocal(project_path(REGISTRY[sample]))
    if sample == "resistor-eprj2":
        original = registered["sources"]["baseline"]
        path = project_path(original["path"])
        return path, {path.name: original["sha256"]}
    if sample == "t1-eprj3":
        path = project_path(registered["generated"])
        if (registered.get("ok") is not True or registered.get("kind") != "native_t1_fixture"
                or not path.is_relative_to(ROOT / "fixture/.change-guard-t1") or path.suffix.lower() != ".eprj3"):
            raise ValueError("T1 试件缺少独立原生导入证明。")
        return path, registered["generatedManifest"]
    if registered.get("ok") is not True or registered["status"] != "read_verified":
        raise ValueError("官方本地生成样例缺少格式验收证明。")
    return project_path(registered["generated"]), registered["generatedManifest"]


def capture(run, sample):
    source, expected = source_fixture(sample)
    before = manifest(source)
    if before != expected:
        raise ValueError("测试源文件与历史哈希登记不符。")
    kind = source.suffix.lower().removeprefix(".")
    integrity = {"sample": sample, "origin": rel(source), "format": kind, "beforeSha256": before}
    api = run / "api"
    api.mkdir()
    with bridge_lock():
        working = copy_fixture(source, run.name, before, work_folder=".change-guard-work")
        try:
            cli = Cli()
            with editor_session(cli, working, run) as session:
                tree = wait_for_tree(cli, session)
                write_json(api / "tree.json", tree)
                snapshot = generate_snapshot(tree, SnapshotReader(cli, session, api, tree["uuid"]))
        finally:
            after = manifest(source)
            integrity.update(workCopy=rel(working), afterSha256=after, inputUnchanged=after == before)
            write_json(run / "input-integrity.json", integrity)
    if not integrity["inputUnchanged"]:
        raise ValueError("采集期间源输入发生变化。")
    session = readlocal(run / "session.json")
    version = session["started"]["bridgeVersion"]
    snapshot["source"] = {"kind": "eda_capture", "format": kind, "edaVersion": version}
    write_json(run / "snapshot.json", snapshot)
    artifacts = [run / name for name in ("snapshot.json", "session.json", "input-integrity.json")]
    artifacts += sorted(api.glob("*.json"))
    baseline = {"schemaVersion": 1, "kind": "offline_eda_baseline", "fixture": sample,
                "edaVersion": version, "format": kind, "projectUuid": snapshot["project"]["uuid"],
                "readIssues": snapshot["readIssues"],
                "sha256": {file.relative_to(run).as_posix(): sha256(file) for file in artifacts}}
    write_json(run / "baseline.json", baseline)
    return baseline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", choices=REGISTRY, required=True)
    args = parser.parse_args()
    run = folder("evidence", "change-guard", "weeks2-3", "baselines", create=True) / f"{args.fixture}-{uuid4().hex[:8]}"
    run.mkdir()
    print(f"Evidence: {rel(run)}", flush=True)
    try:
        baseline = capture(run, args.fixture)
        print(f"Baseline: {rel(run / 'baseline.json')}")
        return 2 if baseline["readIssues"] else 0
    except Exception as error:
        write_json(run / "capture-error.json", {"ok": False, "reason": str(error)})
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
