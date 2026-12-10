"""Compare the approved change against the normalized, actually captured design."""
from collections import Counter
import json
import re

from eda_review.evidence import verify_native
from eda_review.inventory import component_rows, data_items, read_bom


def compact(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def ordered(items):
    return sorted(items, key=compact)


def facts(snapshot):
    """Project/document IDs that vary with the workspace are not physical design data."""
    result = {}
    if snapshot.get("readIssues") or len(snapshot["boards"]) != 1:
        raise ValueError("工程证据缺失或板卡范围发生变化。")

    def add(board, side, area, identity, fields):
        for name, value in fields.items():
            key = board, side, area, identity, name
            if key in result:
                raise ValueError(f"对象定位重复 {key}")
            result[key] = value

    for board in snapshot["boards"]:
        name = board["name"]
        component_pads = {}
        for side in ("schematic", "pcb"):
            section = board[side]
            if section.get("status") != "ok":
                raise ValueError(f"{side} 文档未读回")
            add(name, side, "document", section["uuid"], {"name": section["name"]})
            for part in component_rows(section, side):
                if not part["id"]:
                    raise ValueError("器件缺少原生标识")
                fields = {key: part.get(key) for key in
                          ("designator", "uniqueId", "name", "subPart", "includeInBom", "includeInPcb", "dnp", "footprint", "value")}
                connector = "pins" if side == "schematic" else "pads"
                terminals = data_items(part.get(connector), f"{side} {connector}")
                if side == "schematic":
                    fields[connector] = ordered(terminals)
                else:
                    for pad in terminals:
                        identity = pad["id"]
                        if not identity or identity in component_pads:
                            raise ValueError("PCB 焊盘标识缺失或重复")
                        component_pads[identity] = {key: pad[key] for key in ("number", "net")}
                        add(name, side, "pad", identity, {**component_pads[identity], "ref": part.get("designator"),
                                                        "parentId": pad.get("parentId")})
                add(name, side, "component", part["id"], fields)
            for row in read_bom(section, side):
                refs = row["designators"]
                if not refs or type(row["quantity"]) is not int or row["quantity"] != len(refs):
                    raise ValueError(f"{side} BOM 位号或数量无效")
                fields = {key: value for key, value in row["fields"].items()
                          if key not in {"No.", "Quantity", "Designator"}}
                fields["occurrences"] = 1  # Preserve quantity by reference when one row is regrouped.
                for ref in refs:
                    add(name, side, "bom", ref, fields)
        for context in board["schematic"]["exports"]:
            networks = data_items(context.get("netlist"), "schematic netlist")
            members = [{"net": net["name"], "endpoints": ordered(
                [[pin.get("designator"), pin["number"], pin.get("canvasMatch")] for pin in net["connections"]])}
                for net in networks]
            add(name, "schematic", "netlist", context["activePageUuid"], {"networks": ordered(members)})
        pcb = board["pcb"]
        global_pads = {}
        for pad in data_items(pcb.get("pads"), "PCB pad inventory"):
            identity = pad["id"]
            if not identity or identity in global_pads:
                raise ValueError("PCB 全局焊盘清单有空或重复标识")
            global_pads[identity] = {key: pad[key] for key in ("number", "net")}
        for identity, pair in component_pads.items():
            if global_pads.get(identity) != pair:
                raise ValueError("PCB 器件焊盘与全局焊盘证据不一致")
        for identity in global_pads.keys() - component_pads.keys():
            add(name, "pcb", "pad", identity, global_pads[identity])
        add(name, "pcb", "inventory", pcb["uuid"], {"netNames": ordered(data_items(pcb.get("netNames"), "PCB net names")),
                                                   "outline": pcb.get("outline")})
    return result


def target_keys(snapshot, change):
    board, = [item for item in snapshot["boards"] if item["name"] == change["board"]]
    result = []
    for side in ("schematic", "pcb"):
        component, = [item for item in component_rows(board[side], side)
                      if item.get("designator") == change["ref"]]
        result.extend(((change["board"], side, "component", component["id"], "value"),
                       (change["board"], side, "bom", change["ref"], "Value")))
    return result


def delta(left, right):
    entries = {}
    for key in sorted(left.keys() | right.keys()):
        if key in left and key in right and left[key] == right[key]:
            continue
        board, side, area, locator, field = key
        entries[key] = {"board": board, "side": side, "area": area, "locator": locator, "field": field,
                        "before": left.get(key), "after": right.get(key),
                        "beforeExists": key in left, "afterExists": key in right}
        if area == "component":
            designator_key = (*key[:-1], "designator")
            entries[key]["ref"] = right.get(designator_key, left.get(designator_key))
        if area == "pad":
            position_key = (*key[:-1], "number")
            ref_key = (*key[:-1], "ref")
            entries[key].update(padNumber=right.get(position_key, left.get(position_key)),
                                ref=right.get(ref_key, left.get(ref_key)))
    return entries


def compare(before, after, change):
    old, new = facts(before), facts(after)
    expected = [{"board": key[0], "side": key[1], "area": key[2], "locator": key[3], "field": key[4],
                 "ref": change["ref"], "before": change["before"], "after": change["after"]}
                for key in target_keys(before, change)]
    actual = delta(old, new)
    approved = {tuple(item[key] for key in ("board", "side", "area", "locator", "field")): item for item in expected}
    missing = [item for key, item in approved.items() if key not in actual]
    outside = [item for key, item in actual.items() if key not in approved or
               not item["beforeExists"] or not item["afterExists"] or
               (item["before"], item["after"]) != (change["before"], change["after"])]
    return {"schemaVersion": 1, "change": change, "expected": expected, "actual": list(actual.values()),
            "outsideScope": outside, "missingExpected": missing,
            "footprintAndCatalogChanges": footprint_catalog_changes(old, new, outside),
            "unverified": ["PCB 走线、过孔和铜皮构成的物理连通", "PCB 铜皮与禁改区坐标的几何交叉"]}


def footprint_catalog_changes(old, new, changes):
    """Attach located native footprint and two-BOM supplier semantics to generic ECO findings."""
    result = []
    for row in changes:
        area, field = row["area"], row["field"]
        if (area, field) == ("component", "footprint"):
            verified = all(isinstance(row[k], dict) and row[k].get("uuid") for k in ("before", "after"))
            result.append({**row, "ruleId":"FOOTPRINT_CHANGED", "evidenceStatus":"observed" if verified else "not_verified"})
        if area == "bom" and field in ("Supplier Part", "Supplier"):
            supplier_key = (row["board"], row["side"], "bom", row["locator"], "Supplier")
            part_key = (*supplier_key[:-1], "Supplier Part")
            suppliers = [snapshot.get(supplier_key) for snapshot in (old, new)]
            parts = [snapshot.get(part_key) for snapshot in (old, new)]
            verified = all(str(v or "").strip().casefold() in {"lcsc", "立创商城", "立创"} for v in suppliers) and all(
                isinstance(code, str) and re.fullmatch(r"C[1-9][0-9]*", code) for code in parts)
            result.append({**row, "ref":row["locator"], "ruleId":"LCSC_PART_CHANGED",
                           "supplierBeforeAfter":suppliers, "catalogNumberBeforeAfter":parts,
                           "evidenceStatus":"observed" if verified else "not_verified"})
    return result


def add_copper(eco, copper):
    eco["pcbPhysicalCopper"] = copper
    if copper["status"] != "verified_two_layer_geometry":
        eco["unverified"].append("PCB 实际铜连通：" + copper["reason"])
        return eco
    eco["unverified"].remove("PCB 走线、过孔和铜皮构成的物理连通")
    for kind in ("mergedPairs", "splitPairs", "padsAdded", "padsRemoved", "geometryChanges"):
        for finding in copper[kind]:
            eco["outsideScope"].append({"side": "pcb", "area": "physical_copper", "field": kind, "detail": finding})
    return eco


def add_pour_definitions(eco, result):
    eco["pcbPourDefinitions"] = result
    for change in result.get("changes", []):
        eco["outsideScope"].append({"side":"pcb", "area":"pour_definition",
                                    "field":"nativeDefinition", "locator":change["id"], "detail":change})
    if result["status"] != "observed":
        eco["unverified"].append("PCB 覆铜边界：" + result["reason"])
    return eco


def findings(rows):
    results = Counter()
    unresolved = []
    for row in rows:
        target = row["target"]
        scope = {"doc": target["uuid"], "kind": target["kind"], "board": target["boardName"]}
        if row["status"] not in ("pass", "violation") or row["detailsStatus"] != "provided":
            raise ValueError(f"原生结果未完成或不可比较 {scope}")
        for rule in row["rules"]:
            if target["kind"] == "schematic" and rule.get("locations"):
                for location in rule["locations"]:
                    results[compact(scope | {"rule": rule["rule"], "severity": rule["severity"],
                                              "net": rule["net"], "location": location})] += 1
                if rule["reportedPrimitiveCount"] != len(rule["locations"]):
                    unresolved.append(scope | {"rule": rule["rule"], "reason": "原生位置列表不完整"})
            else:
                detail = scope | {key: value for key, value in rule.items() if key not in ("nativeIndex",)}
                results[compact(detail)] += 1
                if rule.get("locationStatus") != "provided":
                    unresolved.append(scope | {"rule": rule.get("ruleName", rule.get("rule")),
                                               "reason": "原生检查没有提供对象位置"})
    return results, unresolved


def native_delta(before, after, before_path, after_path):
    a = verify_native(before_path, before, before_path.with_name("drc.json"))
    b = verify_native(after_path, after, after_path.with_name("drc.json"))
    old, old_unknown = findings(a)
    new, new_unknown = findings(b)

    def shown(counter):
        return [json.loads(key) | {"count": counter[key]} for key in sorted(counter)]

    return {"before": [{"scope": row["target"], "status": row["status"]} for row in a],
            "after": [{"scope": row["target"], "status": row["status"]} for row in b],
            "added": shown(new - old), "removed": shown(old - new), "retained": shown(new & old),
            "unlocatedBefore": old_unknown, "unlocatedAfter": new_unknown}
