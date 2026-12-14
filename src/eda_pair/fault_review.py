"""Board-local hypotheses from bounded schematic paths. Never a permission input."""
import re
from .net_trace import label, name_text, route_kind

LIMIT = 12
KINDS = {"U": "芯片", "IC": "芯片", "J": "连接器", "H": "连接器",
         "CN": "连接器", "Q": "晶体管"}


def endpoints(trace):
    """Keep provenance back to TraceView entries. Do not infer flow from path order."""
    routes, limits = [], set()
    if trace["status"] != "scoped" or not trace["pins"]:
        return [], ["缺少可核对的变更起点。"], 0
    if trace["omitted"]:
        limits.add("部分起点超过追踪上限。")
    for role in ("after", "before"):
        index = 0
        for pin in trace["pins"]:
            item = pin[role]
            start = index
            index += len(item["paths"])
            if pin["delta"] in ("unverified", "identity_changed", "rebound") or pin["rebound"]:
                limits.add("部分引脚身份或网表记录不一致，已跳过。")
                continue
            if item["status"] != "observed":
                continue
            for stop in item["stops"]:
                limits.add(stop["reason"] + "，停止展开。")
            for pos, path in enumerate(item["paths"], start):
                end = path["nodes"][-1]
                target = label(end)
                link = "同网关联" if not path["depth"] else "经电阻候选"
                if role == "before":
                    if path["depth"] or pin["delta"] != "removed" and target not in pin["lost"]:
                        continue
                    link = "原连接移除"
                elif not path["depth"] and (pin["delta"] == "added" or target in pin["gained"]):
                    link = "新增同网"
                m = re.fullmatch(r"(IC|CN|U|J|H|Q)\d+[A-Z]*", end["ref"])
                if not m:
                    continue
                routes.append(dict(role=role, index=pos, relation=link, target=target,
                                   category=KINDS[m[1]] + "候选", page=end["page"],
                                   path=path, description=route_kind(path)))
    routes.sort(key=lambda t: (t["relation"] not in ("原连接移除", "新增同网"),
                               t["path"]["depth"], t["target"], t["index"]))
    if not routes:
        limits.add("未定位到支持的关联器件，不能据此排除影响。")
    if len(routes) > LIMIT:
        limits.add(f"仅列前 {LIMIT} 条，其余请查网络追踪。")
    return routes[:LIMIT], sorted(limits), len(routes)


def caption(route):
    role = "改前" if route["role"] == "before" else "改后"
    return " · ".join([role, route["relation"], route["category"], route["description"], route["page"]])


def diagram(route):
    """Undirected representation. Dotted edges are components, solid edges are nets."""
    pieces = []
    for i, node in enumerate(route["path"]["nodes"]):
        if i:
            pieces.append(" ─ " + node["net"] + " ─ " if i % 2 else " ┄ ")
        pieces.append(name_text(node))
    return "".join(pieces)


def path_html(route):
    from html import escape
    parts = ["<p><small>", escape(caption(route)), "</small><br>"]
    for i, node in enumerate(route["path"]["nodes"]):
        if i:
            parts.append(" ─ " + escape(node["net"]) + " ─ " if i % 2 else " ┄ ")
        parts.append('<span style="display:inline-block;background:#e8f0fe;color:#173b77;'
                     'padding:3px 7px;border-radius:4px;max-width:100%;overflow-wrap:anywhere">'
                     + escape(name_text(node)) + "</span>")
    return "".join(parts) + "</p>"


def select_route(view, route):
    """Open the exact recorded revision, never an approximate text match."""
    role = route["role"]
    view.role.set(role)
    view.refresh()
    index = route["index"]
    if not 0 <= index < len(view.entries) or view.entries[index] != route["path"]:
        return False
    row = view.table.get_children()[index]
    view.table.selection_set(row)
    view.table.focus(row)
    view.table.see(row)
    view.detail()
    view.jump()
    return True


BOUNDARY = "路径表示原理图关联，不表示信号方向、实际导通或已发生故障。"


def infer(risk, trace, notes):
    board, ref = risk["board"], risk["ref"]
    routes, limits, count = endpoints(trace)
    related = [n for n in notes if n["board"] == board and ref in n["refs"]]
    facts, checks = [], []
    symptom = ""
    if risk["level"] != "NA" and trace["status"] == "scoped":
        kind = risk["kind"]
        swap = "pin_conflict" in risk["codes"] or "swap" in risk["codes"]
        if routes and swap and kind in ("swd", "uart", "i2c", "spi"):
            facts.extend(risk["reasons"][:1])
            symptom = {
                "swd": "若调试器仍沿用旧线序，可能无法识别目标或建立调试连接。",
                "uart": "若两端没有配套调整，可能收不到串口数据。",
                "i2c": "若时钟与数据接反，可能无法寻址或收到应答。",
                "spi": "若控制器与外设线序不匹配，可能读回错误数据。"
            }[kind]
            checks = ["逐脚对照改前、改后的直接端点与接口定义。", risk["action"],
                      "核对实际接线与引脚复用设置，再确认接口能否建立通信。"]
        elif routes and kind == "sampling" and any(n["code"] == "rc_product" for n in related):
            facts = [n["fact"] for n in related if n["code"] == "rc_product"]
            symptom = "若采样窗口小于实际建立时间，可能出现读数偏差或跟随变慢。"
            checks = ["沿路径核对采样节点及相邻阻容位置。", risk["action"],
                      "对照实际采样窗口和波形，不能直接把标称 RC 当作响应时间。"]
        elif kind == "power":
            for n in related:
                d = n.get("estimate", {})
                if n["code"] != "parallel_caps" or d.get("status") != "comparable":
                    continue
                from decimal import Decimal
                old, new = Decimal(d["before"]), Decimal(d["after"])
                if old == new:
                    continue
                facts = [f'{d["rail"]} / {d["ground"]} 标称总量 {old.normalize():f} → {new.normalize():f} µF']
                symptom = ("若供电限流且有效容量也增大，上电爬升可能变慢。" if new > old else
                           "若有效容量也降低，负载突变时电源跌落可能增大。")
                checks = ["核对同板电源网及地网的并联清单。", n["check"],
                          "对照实际供电波形与复位条件，不据电源网名指定受影响芯片。"]
                break
        if not symptom and routes:
            for n in related:
                if n["code"] not in ("divider", "pull_up", "pull_down"):
                    continue
                facts = [n["fact"], n["interpretation"]]
                symptom = ("若分压点用于检测且越过输入阈值，可能出现误触发。" if n["code"] == "divider"
                           else "若支路用于偏置且电平裕量不足，输入状态可能不稳定。")
                checks = [n["check"], "对照实际输入电压及器件手册阈值。"]
                break
    if not symptom:
        checks = ["先核实板卡、装配、端点和实际用途，再判断功能影响。"]
    return dict(board=board, ref=ref, module=risk["module"], routes=routes, count=count,
                facts=facts, limits=limits, checks=checks, symptom=symptom,
                status="conditional" if symptom else "insufficient", actualFailure="not_verified")


def section(item):
    from html import escape
    out = ["<aside><b>故障影响推演 · 实际故障未验证</b><p>", BOUNDARY, "</p>"]
    out.extend("<div>依据　" + escape(f) + "</div>" for f in item["facts"])
    out.append("<p>条件推断　" + escape(item["symptom"] or "证据不足，不推断具体故障。") + "</p>")
    out.append("<ol>" + "".join("<li>"+escape(c)+"</li>" for c in item["checks"]) + "</ol>")
    out.extend(path_html(r) for r in item["routes"])
    out.extend("<p>" + escape(s) + "</p>" for s in item["limits"])
    return "".join(out) + "</aside>"
