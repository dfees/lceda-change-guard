"""Capture scoped, read-only PCB geometry alongside the normalized ECO snapshot."""
from eda_review.evidence import project_path, readlocal
from eda_snapshot.client import ReadError, sha256, write_json
from eda_snapshot.native_drc import execute, project_targets

from copper import copper_delta


def capture_copper(cli, session, tree, out):
    targets, _ = project_targets(tree)
    pcbs = [target for target in targets if target["kind"] == "pcb"]
    if len(pcbs) != 1:
        write_json(out / "copper-evidence.json", {"status": "not_verified", "reason": "PCB 目标不唯一"})
        return
    target = {"projectUuid": tree["uuid"], "pcbUuid": pcbs[0]["uuid"]}
    raw = out / "copper.raw.json"
    js = project_path("change-guard/read_copper.js")
    try:
        execute(cli, session, js, target, raw)
    except ReadError as error:
        write_json(out / "copper-evidence.json", {"status": "not_verified", "reason": str(error)})
        return
    write_json(out / "copper-evidence.json", {"status": "captured", "target": target,
               "rawSha256": sha256(raw), "snapshotSha256": sha256(out / "project.json"),
               "apiScriptSha256": sha256(js)})


def copper_at(snapshot_path):
    directory = snapshot_path.parent
    raw = directory / "copper.raw.json"
    check = readlocal(directory / "copper-evidence.json")
    if check.get("status") != "captured":
        raise ValueError(check.get("reason", "没有真实铜几何采集"))
    if check["rawSha256"] != sha256(raw) or check["snapshotSha256"] != sha256(snapshot_path):
        raise ValueError("铜几何原生证据与当前快照哈希不符")
    result = readlocal(raw)
    if result.get("ok") is not True:
        raise ValueError("原生铜几何调用未完成")
    return result["value"]


def compare_copper(left, right, old, new):
    try:
        return copper_delta(copper_at(left), copper_at(right), old, new)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"status": "not_verified", "reason": str(error)}
