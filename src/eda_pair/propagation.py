"""Board-local impact questions over two validated schematic snapshots."""
from . import effects, fault_review, module_risk, net_trace


def parallel(graph, ref, snapshot):
    """Fully exported, fitted two-terminal R/C parts sharing both nets."""
    def pair(key):
        part = graph.parts[key]
        pins = part["pins"]["items"]
        if len(pins) != 2 or any(p.get("noConnect") is not False for p in pins):
            return None
        if not effects.numeric(key, graph.parts, snapshot[2]):
            return None
        nets = {graph.nodes[p]["net"] for p in graph.refs[key]}
        return nets if len(nets) == 2 and not any(graph.boundary(n) for n in nets) else None

    nets = pair(ref)
    if not nets:
        return None
    parts = sorted({p[0] for n in nets for p in graph.groups[n] if pair(p[0]) == nets})
    if {r[0] for r in parts} != {"R", "C"}:
        return None
    return " / ".join(sorted(nets)) + "    " + "、".join(parts)


def routes(trace):
    """Prioritize removed and new peers, retain the net on each side of a resistor."""
    paths, points, limits = [], [], set()
    for pin in trace["pins"]:
        changed = pin["delta"] != "stable"
        for role, side in (("after", "改后"), ("before", "改前")):
            item = pin[role]
            for stop in item["stops"]:
                limits.add(stop["net"] + " · " + stop["reason"])
            if item["status"] != "observed":
                continue
            start = item["seed"]
            if role == "after":
                points.append((0 if changed else 2, net_trace.label(start), start["net"], start["page"]))
            for path in item["paths"]:
                end = path["nodes"][-1]
                name = net_trace.label(end)
                delta = not path["depth"] and name in pin["gained" if role == "after" else "lost"]
                if role == "before" and not delta:
                    continue
                reason = ("新增同网" if role == "after" else "移出同网") if delta else net_trace.route_kind(path)
                order = 0 if delta else 1 + path["depth"]
                paths.append((order, side + " · " + reason + "   " + net_trace.connection_text(path["nodes"])))
                if role == "after":
                    points.append((1 if delta else 3 + path["depth"], name, end["net"], end["page"]))
    ordered = list(dict.fromkeys(x[1:] for x in sorted(points)))
    nodes = [f"{i}. {name}  ·  {net}（{page}）" for i, (name, net, page) in enumerate(ordered[:6], 1)]
    edges = list(dict.fromkeys(line for _, line in sorted(paths)))
    if len(edges) > 8:
        edges = edges[:8] + [f"另有 {len(edges)-8} 条未展示"]
    return nodes, edges, sorted(limits)


def answer(report, models, item, mode):
    name = item["board"]
    if item["kind"] == "connection" and mode != "module":
        pins = sorted({r["ref"]+"."+str(r["pin"]) for r in item["rows"]
                       if r["area"] == "netlist" and r.get("pin")})
        return [("优先核查变更端点 · " + name, "、".join(pins[:6]) or "端点记录不足"),
                ("连接变化 · 方向未验证", "\n".join(item["facts"])),
                ("条件影响 · 未实测", item["impact"]), ("复核建议", item["verify"])]
    candidates = {r["ref"] for r in item["rows"] if r["area"] in ("component", "netlist")}
    if item["kind"] != "field" or len(candidates) != 1:
        return [("请指定位号", "请在许可外器件排查项中选择一个器件，再查询模块及关联节点。")]
    ref = candidates.pop()
    rows = [r for r in report["changes"] if r["board"] == name and r["ref"] == ref]
    try:
        snapshots = [effects.side(m, effects.boards(m)[name]) for m in models]
        graphs = [net_trace.Graph(s) for s in snapshots]
        trace = net_trace.trace_group(*graphs, ref, rows)
        notes = [n for n in effects.analyze(report, models) if n["board"] == name and ref in n["refs"]]
        risk = module_risk.assess(dict(board=name, ref=ref, outside=True), trace, rows, notes, [{}, {}])
        if risk["level"] == "NA" or any(p["delta"] in ("added", "removed") for p in trace["pins"]):
            return [("未验证", "两版器件或引脚无法完整对应，请核对图页身份和网络导出。")]
        fault = fault_review.infer(risk, trace, notes)
        nodes, edges, limits = routes(trace)
        pairs = [parallel(g, ref, s) for g, s in zip(graphs, snapshots)]
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError, AttributeError):
        return [("未验证", "证据无法完整对应，停止推演。")]
    module = risk["module"]
    basis = risk["basis"] or ["缺少能唯一支持模块用途的成组信号或支路证据。"]
    if len(risk["candidates"]) > 1:
        basis = ["多个候选：" + "、".join(risk["candidates"])]
    targets = list(dict.fromkeys(r["target"] + " · " + r["relation"] for r in fault["routes"]))
    lines = [
        ("功能模块候选 · " + name + " / " + ref, module + "\n" + "\n".join(basis + risk["facts"][:4])),
        ("可能关联的端点 · 方向未验证", "\n".join(targets[:6]) or "未定位可确认的芯片、连接器或晶体管端点，不推定下游功能。"),
        ("传播候选路径 · 原理图", "\n".join(edges) or "缺少可展开的路径。"),
        ("优先核查节点 · 改后", "\n".join(nodes) or "缺少可核对节点。"),
        ("条件影响 · 未实测", fault["symptom"] or item["impact"]),
        ("核对建议", "\n".join(fault["checks"])),
        ("停止条件与边界", "\n".join(limits + [net_trace.LIMITS, "节点按变化和路径长度排列，未确认实际测点或电气方向。"])),
    ]
    if any(pairs):
        lines.insert(1, ("并联 RC 支路 · 仅确认拓扑", "\n".join(
            role + "    " + (value or "未确认") for role, value in zip(("改前", "改后"), pairs))))
    first = {"module": 0, "flow": 2, "probe": 3}[mode]
    lines.insert(0, lines.pop(first + int(bool(first) and any(pairs))))
    return lines
