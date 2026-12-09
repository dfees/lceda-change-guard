"""仅从三份 JSON 读取输入，输出一条改值提案的预检结论。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


class Incomplete(ValueError):
    """The inputs cannot prove the before-state."""


class Blocked(ValueError):
    """The proposed action falls outside the supported or allowed scope."""


def need(condition, message, error=Incomplete):
    if not condition:
        raise error(message)


def object_fields(row, keys, label):
    need(type(row) is dict and row.keys() == set(keys.split()), f"{label} 字段不符合 v1 约定")
    return row


def rows(value, label):
    need(type(value) is list, f"{label} 必须是列表")
    return value


def text(value):
    return type(value) is str and bool(value.strip()) and value == value.strip()


def distinct_text(values, label):
    entries = rows(values, label)
    need(all(map(text, entries)) and len(set(entries)) == len(entries), f"{label} 存在空值或重复值")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "JSON 含重复字段")
        result[key] = value
    return result


def reject_nonfinite(value):
    raise Incomplete(f"JSON 含非有限数字 {value}")


def load(path):
    data = path.read_bytes()
    obj = json.loads(data, object_pairs_hook=unique_keys, parse_constant=reject_nonfinite)
    need(type(obj) is dict and type(obj.get("schemaVersion")) is int and obj["schemaVersion"] == 1,
         "输入必须是 schemaVersion 为 1 的 JSON 对象")
    return obj, sha256(data).hexdigest()


def value_change(row, label):
    keys = "board ref field before after"
    need(type(row) is dict and row.keys() == set(keys.split()), f"{label} 只支持明确的一条器件改值字段", Blocked)
    need(all(map(text, row.values())), f"{label} 有空值或非文本字段")
    need(row["field"] == "Value", f"{label} 只支持 Value", Blocked)
    need(row["before"] != row["after"], f"{label} 旧值和新值相同", Blocked)
    return row


def constraint_board(contract):
    board = object_fields(contract["board"], "name frozenNets catalogLocks pcbKeepouts bomInvariants", "板卡约束")
    need(text(board["name"]), "板卡名称缺失")
    distinct_text(board["frozenNets"], "冻结网络")
    refs = []
    for lock in rows(board["catalogLocks"], "商城器件锁定"):
        object_fields(lock, "ref lcsc", "商城器件锁定")
        need(text(lock["ref"]) and text(lock["lcsc"]) and re.fullmatch(r"C[1-9][0-9]*", lock["lcsc"]),
             "锁定位号或商城 C 号格式无效")
        refs.append(lock["ref"])
    distinct_text(refs, "商城锁定位号")

    regions = []
    for region in rows(board["pcbKeepouts"], "PCB 禁改区域"):
        object_fields(region, "id layer unit rect", "PCB 禁改区域")
        box = rows(region["rect"], "PCB 矩形坐标")
        need(text(region["id"]) and text(region["layer"]) and region["unit"] == "mm"
             and len(box) == 4 and all(type(n) in (int, float) and abs(n) <= 100000 for n in box)
             and box[0] < box[2] and box[1] < box[3], "PCB 禁改区域须使用有效的毫米矩形")
        regions.append(region["id"])
    distinct_text(regions, "PCB 禁改区域 ID")

    bom = object_fields(board["bomInvariants"], "requiredRefs preserveDesignatorSet preserveQuantities", "BOM 不变量")
    distinct_text(bom["requiredRefs"], "BOM 必需位号")
    need(type(bom["preserveDesignatorSet"]) is bool and type(bom["preserveQuantities"]) is bool,
         "BOM 不变量须使用布尔值")
    return board


def verified_items(node, label):
    need(type(node) is dict and node.get("status") == "ok", f"{label} 未成功采集")
    return rows(node.get("items"), label)


def matching_value(items, ref, role, *, is_bom=False):
    if is_bom:
        matched = [item for item in items if ref in rows(item.get("designators"), role + " BOM 位号")]
        need(matched, f"{role} BOM 找不到位号 {ref}")
        values = [item.get("fields", {}).get("Value") for item in matched]
        need(len(matched) == 1 and matched[0]["designators"].count(ref) == 1
             and type(matched[0].get("quantity")) is int
             and matched[0]["quantity"] == len(matched[0]["designators"]), f"{role} BOM 的 {ref} 重复或数量无法核对")
    else:
        values = [item.get("value") for item in items if item.get("designator") == ref]
    need(values, f"{role} 找不到位号 {ref}")
    need(len(values) == 1, f"{role} 的位号 {ref} 有多个匹配")
    need(text(values[0]), f"{role} 的 {ref} 当前值不可读")
    return values[0]


def before_values(snapshot, board, ref):
    found = [item for item in rows(snapshot.get("boards"), "快照板卡") if item.get("name") == board]
    need(len(found) == 1, "快照中的目标板卡缺失或同名")
    sch, pcb = found[0].get("schematic"), found[0].get("pcb")
    need(all(type(doc) is dict and doc.get("status") == "ok" for doc in (sch, pcb)),
         "原理图或 PCB 文档未成功采集")
    pages = rows(sch.get("pages"), "原理图页")
    contexts = rows(sch.get("exports"), "原理图导出")
    need(pages and contexts, "原理图页或 BOM 导出为空")
    parts = [part for page in pages for part in verified_items(page.get("components"), "页内器件")
             if part.get("type") == "part"]
    bom_values = [matching_value(verified_items(context.get("bom"), "原理图 BOM"), ref,
                                 "原理图", is_bom=True) for context in contexts]
    need(all(value == bom_values[0] for value in bom_values), "原理图 BOM 导出之间改前值不一致")
    return {
        "schematic": matching_value(parts, ref, "原理图"),
        "pcb": matching_value(verified_items(pcb.get("components"), "PCB 器件"), ref, "PCB"),
        "schematicBom": bom_values[0],
        "pcbBom": matching_value(verified_items(pcb.get("bom"), "PCB BOM"), ref, "PCB", is_bom=True),
    }


def check(args, result):
    snapshot, snapshot_digest = load(args.snapshot)
    contract, constraints_digest = load(args.constraints)
    plan, plan_digest = load(args.plan)
    return check_loaded((snapshot, snapshot_digest), (contract, constraints_digest), (plan, plan_digest), result)


def check_loaded(snapshot_input, contract_input, plan_input, result):
    snapshot, snapshot_digest = snapshot_input
    contract, constraints_digest = contract_input
    plan, plan_digest = plan_input
    result["sha256"] = {"snapshot": snapshot_digest, "constraints": constraints_digest, "plan": plan_digest}
    source = snapshot.get("source")
    reported = source.get("kind") if type(source) is dict else None
    result["declaredSnapshotSource"] = reported if reported in ("synthetic", "eda_capture") else "unspecified"
    object_fields(contract, "schemaVersion board allowedValueChanges", "约束文件")
    keys = "schemaVersion baselineSha256 changes"
    if "constraintsSha256" in plan:
        keys += " constraintsSha256"
        need(plan["constraintsSha256"] == constraints_digest, "约束文件 SHA-256 与计划不符")
    object_fields(plan, keys, "计划")
    need(plan["baselineSha256"] == snapshot_digest, "改前快照 SHA-256 与计划不符")
    board = constraint_board(contract)
    changes = rows(plan["changes"], "计划动作")
    need(len(changes) == 1, "只允许预检一个器件的改值动作", Blocked)
    change = value_change(changes[0], "计划动作")
    allowed = [value_change(item, "允许动作") for item in rows(contract["allowedValueChanges"], "允许动作")]
    need(all(item["board"] == board["name"] for item in allowed), "约束中的动作与板卡不符")
    need(change in allowed, "改值对象或前后值超出约束允许范围", Blocked)
    result["proposedChange"] = change
    result["observedBefore"] = before_values(snapshot, change["board"], change["ref"])
    need(all(value == change["before"] for value in result["observedBefore"].values()),
         "计划旧值与原理图、PCB 或 BOM 的改前值不符", Blocked)
    result["verification"]["allowedValueAndBaseline"] = "pass"
    result["status"] = "eligible"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot", "constraints", "plan"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    result = {"schemaVersion": 1, "status": "incomplete", "mode": "read_only_preflight",
              "editorStarted": False, "drcRun": False, "approvalGranted": False,
              "verification": {"allowedValueAndBaseline": "not_completed",
                               "frozenNets": "not_evaluated", "catalogLocks": "not_evaluated",
                               "pcbKeepouts": "not_evaluated", "bomInvariants": "not_evaluated"}}
    try:
        check(parser.parse_args(), result)
    except Blocked as error:
        result.update(status="blocked", reason=str(error))
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        result["reason"] = str(error)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return {"eligible": 0, "blocked": 1, "incomplete": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
