"""Capture scoped, read-only PCB geometry alongside the normalized ECO snapshot."""
from eda_review.evidence import project_path, readlocal
from eda_snapshot.client import ReadError, sha256, write_json
from eda_snapshot.native_drc import execute, project_targets

from copper import copper_delta, section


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

def pour_definitions(raw, snapshot):
    """Observe editable pour boundaries only, independently of copper connectivity."""
    board, = snapshot["boards"]
    expected = {"projectUuid":snapshot["project"]["uuid"], "pcbUuid":board["pcb"]["uuid"]}
    if raw["before"] != expected or raw["after"] != expected or raw["units"] != "mil":
        raise ValueError("覆铜证据上下文不符")
    if [row["layerId"] for row in section(raw,"stackup")["layers"] if row["kind"] == "copper"] != [1,2]:
        raise ValueError("覆铜边界核查仅覆盖两铜层")
    rows = section(raw, "pours")
    observed = {}
    for row in rows:
        identity, polygon = row["id"], row["polygon"]
        if (not identity or identity in observed or row["layer"] not in (1,2)
                or not isinstance(polygon, list) or not polygon
                or any(not isinstance(contour, list) or not contour for contour in polygon)):
            raise ValueError("覆铜边界标识、图层或原生多边形不完整")
        observed[identity] = row
    census = section(raw,"census")
    if not {"1","2"} <= census.keys():
        raise ValueError("铜层清单不完整")
    listed = {(item["primitiveId"], item["layerId"]) for layer in ("1","2") for item in census[layer]
              if item["type"] == "Pour"}
    if listed != {(key, row["layer"]) for key, row in observed.items()}:
        raise ValueError("覆铜原生边界与铜层图元清单不一致")
    return observed


def compare_pours(left, right, old, new):
    try:
        before, after = pour_definitions(copper_at(left), old), pour_definitions(copper_at(right), new)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"status":"not_verified", "reason":str(error), "filledConnectivity":"not_verified"}
    changes = [{"id":key,"before":before.get(key),"after":after.get(key)}
               for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)]
    return {"status":"observed", "before":before, "after":after,
            "changes":changes, "filledConnectivity":"not_verified"}
