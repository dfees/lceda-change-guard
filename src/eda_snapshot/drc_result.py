"""Translate observed LCEDA 4.1.126 native DRC results without inferring missing details."""
from collections import Counter


def problem(result, status, reason):
    return {**result, "status": status, "reason": reason}


def consistent_context(raw, target):
    if (raw.get("documentReady") is not True or raw.get("contextVerified") is not True
            or raw.get("stopped") or raw.get("requested") != target):
        return False
    schematic = target["kind"] == "schematic"
    for phase in ("before", "after"):
        context = raw.get(phase, {})
        if context.get("projectUuid") != target["projectUuid"] or context.get("documentUuid") != target["uuid"]:
            return False
        key = "parentSchematicUuid" if schematic else "parentBoardName"
        if context.get(key) != target["schematicUuid" if schematic else "boardName"]:
            return False
    if schematic:
        synchronization = raw.get("synchronization", {})
        return synchronization.get("ok") is True and synchronization.get("value", {}).get("ok") is True
    return True


def value_of(call, kind):
    if call.get("ok") is True and type(call.get("value")) is kind:
        return call["value"]
    return None


def schematic_details(raw, result):
    gate = result["nativeGate"]
    verbose_call = raw.get("verbose", {})
    entries = value_of(verbose_call, list)
    if entries is None:
        if gate is False:
            return {**result, "status": "violation", "detailsStatus": "unavailable",
                    "reason": "The strict gate failed; the native details were unavailable"}
        return problem(result, "unsupported" if verbose_call.get("unsupported") else "error",
                       "The strict gate was not corroborated by a native detail array")
    required = ("rule", "type", "primitives")
    if any(not isinstance(entry, dict) or not all(key in entry for key in required)
           or not isinstance(entry["rule"], str) or not isinstance(entry["type"], str)
           or not isinstance(entry["primitives"], list) for entry in entries):
        return problem(result, "unsupported", "Unrecognized schematic detail response layout")

    rules = []
    for entry in entries:
        primitives = [{key: item[key] for key in ("primitiveId", "sheet", "name") if item.get(key)}
                      for item in entry["primitives"] if isinstance(item, dict)]
        locations = [item for item in primitives if item.get("primitiveId") or item.get("sheet")]
        rules.append({
            "rule": entry["rule"], "severity": entry["type"], "net": entry.get("net"),
            "locations": locations or None,
            "locationStatus": "provided" if locations else "unavailable",
            "reportedPrimitiveCount": len(entry["primitives"]),
        })
    result = {
        **result, "detailsStatus": "provided" if gate or rules else "unavailable",
        "rules": rules, "ruleGroupCount": len(rules),
        "reportedPrimitiveReferences": sum(rule["reportedPrimitiveCount"] for rule in rules),
    }
    if gate and rules:
        return problem(result, "error", "The strict gate passed but the detail array contained violations")
    return {**result, "status": "pass" if gate else "violation"}


def pcb_rule(item):
    objects = [{"id": item[f"obj{index}"], "type": item.get(f"obj{index}Type")}
               for index in (1, 2) if item.get(f"obj{index}")]
    position = item.get("position")
    has_position = isinstance(position, dict) and all(type(position.get(axis)) in {int, float}
                                                      for axis in ("x", "y"))
    # Netlist-level rows can report an empty object and a placeholder coordinate origin.
    has_location = bool(objects) or (
        has_position and item["errorType"] != "Netlist Error"
    )
    return {
        "ruleName": item["ruleName"], "errorType": item["errorType"],
        "explanation": item.get("explanation"), "nativeIndex": item.get("globalIndex"),
        "locationStatus": "provided" if has_location else "unavailable",
        "location": {
            "objects": objects, "layerIds": item.get("layerIds"),
            "position": {**position, "unit": "mil"} if has_position else None,
        } if has_location else None,
    }


def pcb_details(raw, result):
    gate = result["nativeGate"]
    detailed = raw.get("detailed", {})
    native = value_of(detailed, dict)
    if native is None and detailed.get("unsupported"):
        native = value_of(raw.get("afterCheck", {}), dict)
    if native is None:
        if detailed.get("unsupported"):
            if gate is False:
                return {**result, "status": "violation", "detailsStatus": "unavailable",
                        "reason": "The strict gate failed; structured PCB details are unavailable"}
            return problem(result, "unsupported", "No supported structured PCB DRC response")
        return problem(result, "error", detailed.get("message", "The PCB DRC did not complete"))
    state, count, failures = (native.get(key) for key in ("state", "totalCount", "failedItems"))
    result = {**result, "nativeState": state, "failedRuleChecks": failures}
    if state not in {"passed", "failed"} or type(failures) is not int or failures != 0:
        return problem(result, "error", "PCB DRC is unready or the rule result is incomplete")
    entries = native.get("violations")
    if (type(count) is not int or not isinstance(entries, list) or len(entries) != count
            or any(not isinstance(item, dict) or not isinstance(item.get("ruleName"), str)
                   or not isinstance(item.get("errorType"), str) for item in entries)):
        return problem(result, "error", "PCB DRC violation count or item shape does not match the detail response")
    if (state == "passed") != (count == 0) or gate != (count == 0):
        return problem(result, "error", "PCB gate, completed state and violation count disagree")
    verbose = value_of(raw.get("verbose", {}), list)
    if gate and verbose != []:
        return problem(result, "error", "A PCB pass requires an empty verified native verbose response")

    rules = [pcb_rule(item) for item in entries]
    groups = native.get("groups")
    netlist = None
    if isinstance(groups, list):
        netlist = next((group.get("count") for group in groups if isinstance(group, dict)
                        and group.get("name") == "Netlist Error"), None)
    if type(netlist) is not int:
        positive = sum(rule["errorType"] == "Netlist Error" for rule in rules)
        netlist = positive if positive else None
    return {
        **result, "status": "pass" if gate else "violation", "detailsStatus": "provided",
        "violationCount": count, "rules": rules,
        "errorTypes": dict(Counter(rule["errorType"] for rule in rules)),
        "netlistCheck": {
            "status": ("violation" if netlist else "pass") if netlist is not None else "unsupported",
            "nativeGroup": "Netlist Error" if netlist is not None else None,
            "count": netlist,
            "perObjectDifferences": "unavailable" if netlist else None,
        },
    }


def normalize(target, raw, evidence_file):
    result = {
        "target": target, "rawEvidence": evidence_file, "nativeGate": None,
        "detailsStatus": "unavailable", "rules": None,
    }
    if raw.get("stopped") == "unsupported":
        return problem(result, "unsupported", "This client has no native check method")
    if not consistent_context(raw, target):
        return problem(result, "error", raw.get("executionError", "The active document was not verified and ready"))
    gate_call = raw.get("gate", {})
    gate = value_of(gate_call, bool)
    if gate is None:
        return problem(result, "unsupported" if gate_call.get("unsupported") else "error",
                       gate_call.get("message", "A native boolean gate result was absent"))
    result["nativeGate"] = gate
    if target["kind"] == "schematic":
        return schematic_details(raw, result)
    return pcb_details(raw, result)


def summarize(rows):
    counts = dict.fromkeys(("pass", "violation", "error", "unsupported"), 0)
    counts.update(Counter(row["status"] for row in rows))
    return counts


def expected_hit(before, after, edit, kind):
    """Match a new locator returned by the native checker to the edited fixture object."""
    if not edit.get("applied") or edit.get("save") is not True or after["status"] != "violation":
        return {"matched": False, "reason": "The saved edit or subsequent DRC violation was not confirmed"}
    if before["status"] not in {"pass", "violation"} or before.get("rules") is None:
        return {"matched": False, "reason": "No valid before-state list for comparison"}
    if kind == "schematic":
        object_id = edit["before"]["targetId"]
        rule = "ATTRMATCHCODE"

        def matches(row):
            return row.get("rule") == rule and any(
                location.get("primitiveId") == object_id for location in row.get("locations") or []
            )
    else:
        object_id = edit["before"]["padId"]
        rule = "safeClearance"

        def matches(row):
            return row.get("ruleName") == rule and row.get("errorType") == "Safe Spacing" and any(
                item["id"] == object_id for item in (row.get("location") or {}).get("objects", [])
            )
    first = [row for row in before.get("rules") or [] if matches(row)]
    second = [row for row in after.get("rules") or [] if matches(row)]
    return {"matched": not first and bool(second), "expectedRule": rule, "objectId": object_id,
            "beforeMatches": len(first), "afterMatches": len(second), "hits": second}
