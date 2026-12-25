"""Bounded route lanes, with explicit snapshot and pin identity."""
from . import brief, crosscheck, dossier, net_trace
from .locator import lookup
from .native import require


def lanes(trace, role):
    require(role in ("before", "after"), "版本无效")
    routes, limits = [], set()
    if trace["status"] != "scoped" or trace["omitted"]:
        return [], ["起点缺失或超限，未验证"]
    for pin in trace["pins"]:
        if pin["delta"] not in ("members", "rename", "stable") or pin["rebound"]:
            return [], ["端点身份变化，未验证"]
        side = pin[role]
        if side["status"] != "observed":
            return [], ["端点证据不足，未验证"]
        for stop in side["stops"]:
            limits.add(stop["net"] + " · " + stop["reason"])
        for path in side["paths"]:
            end = net_trace.label(path["nodes"][-1])
            delta = not path["depth"] and end in pin["gained" if role == "after" else "lost"]
            tag = ("新增同网" if role == "after" else "移出同网") if delta else (
                "电阻候选" if path["depth"] else "直接同网")
            routes.append(dict(path, tag=tag, changed=bool(delta)))
    routes.sort(key=lambda r: (not r["changed"], r["depth"], net_trace.label(r["nodes"][0]),
                               net_trace.label(r["nodes"][-1])))
    if len(routes) > 48:
        limits.add(f"仅显示前 48 条，共 {len(routes)} 条")
    return routes[:48], sorted(limits)


def rows(board, route, role):
    return [dict(board=board, ref=n["ref"], pin=n["pin"], page=n["page"], field="网络",
                 before=n["net"] if role == "before" else None,
                 after=n["net"] if role == "after" else None,
                 traceRole=role, classification="observed") for n in route["nodes"]]


def can_open(sheets, row):
    return bool(sheets and row["traceRole"] in sheets and lookup(sheets, row, row["traceRole"]))


def load(args, binding, index):
    current = crosscheck.check(*args, explain=True)
    require(current["binding"] == binding, "取证已变化")
    if brief.summary(current)["decision"] == "not_verified":
        return None
    item = current["diagnosis"]["items"][index]
    objects = sorted({(item["board"], r["ref"]) for r in item["rows"]
                      if r["area"] == "netlist" or (item["kind"] == "field" and r["area"] == "component")})
    if not objects:
        return None
    data = dossier.build(*args)
    require(data["report"]["binding"] == current["report"]["binding"], "版本变化")
    return [(key, data["traces"][key]) for key in objects], data["sheets"]
