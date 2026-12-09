"""Verify local baseline provenance and report only what that baseline demonstrates."""
from hashlib import sha256
import json
import re

from dry_run import Incomplete, load, need, reject_nonfinite, rows, text, unique_keys, verified_items


def local_artifact(root, name):
    need(name in ("snapshot.json", "session.json", "input-integrity.json")
         or re.fullmatch(r"api/[a-z0-9-]+\.json", name), "基线清单含有未登记的证据位置")
    path = root / name
    need(path.resolve(strict=True) == path and path.is_file(), "基线证据路径不在采集目录")
    return path


def json_record(path):
    # Existing EDA session/API records do not carry the snapshot's schema version.
    data = path.read_bytes()
    obj = json.loads(data, object_pairs_hook=unique_keys, parse_constant=reject_nonfinite)
    need(type(obj) is dict, "基线证明不是 JSON 对象")
    return obj, sha256(data).hexdigest()


def identity(board):
    sch, pcb = board["schematic"], board["pcb"]
    return (board.get("name"), sch.get("uuid"), tuple(page.get("uuid") for page in sch.get("pages", [])),
            pcb.get("uuid"))


def verify_baseline(path, snapshot_path, snapshot, snapshot_digest):
    root = path.parent.resolve(strict=True)
    need(path.resolve(strict=True) == root / "baseline.json"
         and snapshot_path.resolve(strict=True) == root / "snapshot.json", "快照与基线证明必须来自同一采集目录")
    manifest, manifest_sha = load(path)
    need(manifest.get("kind") == "offline_eda_baseline", "没有离线 EDA 采集证明")
    sums = manifest.get("sha256")
    required = {"snapshot.json", "session.json", "input-integrity.json", "api/tree.json"}
    need(type(sums) is dict and required <= sums.keys(), "基线清单缺少关键来源文件")
    need(sums["snapshot.json"] == snapshot_digest, "快照 SHA-256 与采集清单不符")
    records = {}
    for name in sorted(sums.keys() - {"snapshot.json"}):
        record, digest = json_record(local_artifact(root, name))
        need(digest == sums[name], f"基线原始证据 SHA-256 不符 {name}")
        records[name] = record
    tree, session, integrity = (records[name] for name in ("api/tree.json", "session.json", "input-integrity.json"))
    version = manifest["edaVersion"]
    kind = manifest["format"]
    need(text(version) and kind in ("eprj2", "eprj3") and text(manifest["fixture"]),
         "基线采集版本或格式不可判定")
    need(session["mode"]["mode"] == "OFFLINE" and session["started"]["connected"] is True
         and session["started"]["versionMatch"] is True and session["started"]["bridgeVersion"] == version
         and session["closed"]["status"] == "closed" and session["after"]["connected"] is False,
         "离线会话版本或关闭状态不符")
    need(integrity["inputUnchanged"] is True and integrity["beforeSha256"]
         and integrity["beforeSha256"] == integrity["afterSha256"]
         and integrity["format"] == kind and integrity["sample"] == manifest["fixture"],
         "源工程 SHA-256 未核验")
    source = snapshot["source"]
    need(source == {"kind": "eda_capture", "format": kind, "edaVersion": version}
         and text(tree["uuid"]) and tree["uuid"] == manifest["projectUuid"] == snapshot["project"]["uuid"],
         "快照与原始工程标识或版本不一致")
    native = [(node["name"], node["schematic"]["uuid"],
               tuple(page["uuid"] for page in node["schematic"]["page"]), node["pcb"]["uuid"])
              for node in tree["tree"] if node.get("itemType") == "Board"]
    observed = [identity(board) for board in snapshot["boards"]]
    need(observed and observed == native, "快照与原始原理图页或 PCB 标识不一致")
    board_files = set()
    for index, (_, _, pages, _) in enumerate(native, 1):
        board_files.add(f"api/board-{index}-pcb.json")
        for page in range(1, len(pages) + 1):
            board_files.update((f"api/board-{index}-page-{page}.json", f"api/board-{index}-exports-{page}.json"))
    need(board_files <= records.keys(), "基线清单缺少图页、原理图导出或 PCB 读回证据")
    need(snapshot.get("readIssues") == manifest.get("readIssues"), "快照读取状态与采集清单不符")
    return {"status": "verified_local_capture", "manifestSha256": manifest_sha, "edaVersion": version,
            "format": kind, "fixture": manifest["fixture"], "projectUuid": tree["uuid"],
            "readIssues": manifest["readIssues"],
            "documents": [{"board": name, "schematicUuid": sch, "schematicPageUuids": pages, "pcbUuid": pcb}
                          for name, sch, pages, pcb in observed]}


def schematic_members(section, net):
    found = []
    for context in rows(section.get("exports"), "原理图网表导出"):
        members = set()
        for row in verified_items(context.get("netlist"), "原理图网表"):
            if row["name"] != net:
                continue
            for pin in rows(row["connections"], "原理图网表端点"):
                need(pin.get("canvasMatch") == "matched" and text(pin["designator"]) and text(pin["number"]),
                     "原理图网络含未匹配端点")
                members.add((pin["designator"], pin["number"]))
        found.append(members)
    need(found and found[0] and all(group == found[0] for group in found), "原理图网缺失或各页网表不一致")
    return found[0]


def pcb_members(section, net):
    members = set()
    for part in verified_items(section.get("components"), "PCB 器件"):
        for pad in verified_items(part.get("pads"), "PCB 器件焊盘"):
            if pad["net"] == net:
                need(text(part["designator"]) and text(pad["number"]), "PCB 网有无法定位的焊盘")
                members.add((part["designator"], pad["number"]))
    need(members, "PCB 焊盘网标缺失")
    return members


def bom_index(table):
    result = {}
    for row in verified_items(table, "BOM"):
        designators = rows(row.get("designators"), "BOM 位号")
        need(type(row.get("quantity")) is int and row["quantity"] == len(designators), "BOM 数量无法与位号核对")
        for designator in designators:
            need(text(designator) and designator not in result, "BOM 位号缺失或重复")
            result[designator] = row["fields"]
    need(result, "BOM 未提供可核对位号")
    return result


def two_boms(board):
    indexes = [bom_index(ctx.get("bom")) for ctx in rows(board["schematic"].get("exports"), "原理图 BOM 导出")]
    need(indexes and all(item == indexes[0] for item in indexes), "原理图多页 BOM 不一致")
    return {"schematic": indexes[0], "pcb": bom_index(board["pcb"].get("bom"))}


def observed_guard(guard, observation):
    try:
        detail = observation()
        return guard | {"status": "conflict" if detail.get("conflict") else "baseline_observed", "observed": detail}
    except (OSError, Incomplete, KeyError, TypeError, AttributeError) as error:
        return guard | {"status": "not_verified", "reason": str(error)}


def verify_network(board, net):
    sch = schematic_members(board["schematic"], net)
    pcb = pcb_members(board["pcb"], net)
    return {"schematicEndpoints": sorted(sch), "pcbAssignedPads": sorted(pcb),
            "conflict": sch != pcb, "pcbPhysicalConnectivity": "not_verified"}


def verify_catalog(board, lock):
    boms = two_boms(board)
    found = {}
    for side, index in boms.items():
        fields = index.get(lock["ref"], {})
        number = fields.get("Supplier Part")
        vendor = str(fields.get("Supplier") or "").strip().casefold()
        need(vendor in ("lcsc", "立创商城", "立创") and isinstance(number, str)
             and re.fullmatch(r"C[1-9][0-9]*", number), f"{side} 缺少可信的商城供应商与 C 号")
        found[side] = number
    return {"supplierParts": found, "conflict": any(value != lock["lcsc"] for value in found.values())}


def verify_bom(board, declarations):
    boms = two_boms(board)
    missing = {side: sorted(set(declarations["requiredRefs"]) - index.keys()) for side, index in boms.items()}
    return {"baselineDesignators": {side: sorted(index) for side, index in boms.items()},
            "baselinePositionCounts": {side: len(index) for side, index in boms.items()},
            "missingRequired": missing, "conflict": any(missing.values())}


def protections(snapshot, scope, trusted):
    current = [item for item in snapshot["boards"] if item.get("name") == scope["name"]]
    board = current[0] if trusted and not snapshot.get("readIssues") and len(current) == 1 else None
    deferred = {"status": "not_verified", "reason": "没有可信且唯一的目标板卡基线"}
    results = []
    for net in scope["frozenNets"]:
        guard = {"type": "frozen_net", "net": net}
        results.append(observed_guard(guard, lambda: verify_network(board, net)) if board else guard | deferred)
    for lock in scope["catalogLocks"]:
        guard = {"type": "catalog_lock", **lock}
        results.append(observed_guard(guard, lambda: verify_catalog(board, lock)) if board else guard | deferred)
    for region in scope["pcbKeepouts"]:
        results.append({"type": "pcb_keepout", **region, "status": "not_verified",
                        "reason": "采集未证明走线、过孔和铜皮在区域内的几何与实际连通"})
    bom = scope["bomInvariants"]
    if bom["requiredRefs"] or bom["preserveDesignatorSet"] or bom["preserveQuantities"]:
        guard = {"type": "bom_invariants", **bom}
        results.append(observed_guard(guard, lambda: verify_bom(board, bom)) if board else guard | deferred)
    for item in results:
        item["afterComparison"] = "not_run"
    return results
