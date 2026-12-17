"""Read-only, evidence-bound triage. No result here grants permission."""
from collections import defaultdict

from . import effects, repair
from .review import boards
from .track_reason import trial

DIRECTION = {"merge": "合并", "split": "分裂", "unknown": "未验证", "stable": "未变"}
BAD = (KeyError, TypeError, ValueError, IndexError, AttributeError, ArithmeticError)


def finding(board, kind, title, facts, impact, action, verify, rows=()):
    return dict(board=board, kind=kind, title=title, facts=facts,
                impact=impact, action=action, verify=verify, rows=list(rows))


def target_status(report):
    rule = report["permission"]
    info = [x for x in report.get("boardEvidence", []) if x.get("inScope")]
    if len(info) != 1 or report.get("ambiguousTarget") or report.get("reviewGaps"):
        return "许可目标未验证，请核对板名、基线和取证范围。"
    target = info[0]["target"]
    a, b = target["evidence"]
    status = "值已达到" if target["matches"] else "值未达到"
    return (f"{info[0]['board']}  /  {rule['ref']}    要求 {rule['before']} → {rule['after']}"
            f"    实际 {a['value']} → {b['value']}    {status}")


def ports(sch):
    rows = {}
    for page in sch["pages"]:
        for p in page["components"]["items"]:
            if p.get("type") == "netport":
                key = (page["uuid"], p["id"])
                if not all(key) or key in rows:
                    return {}
                rows[key] = (page["name"], p["name"])
    return rows


def port_candidates(before, after, changes, pins):
    """Match a unique port rename to changed endpoints on that same page."""
    if before["uuid"] != after["uuid"]:
        return []
    a, b = ports(before), ports(after)
    names = [page["name"] for page in after["pages"]]
    previous = [page["name"] for page in before["pages"]]
    result = []
    for key in sorted(a.keys() & b.keys()):
        page, old = a[key]
        new_page, new = b[key]
        if (page != new_page or previous.count(page) != 1 or names.count(page) != 1 or not old or not new or old == new
                or list(a.values()).count((page, old)) != 1 or list(b.values()).count((page, new)) != 1):
            continue
        rows = [r for r in changes if (r.get("page"), r["before"], r["after"]) == (page, old, new)]
        label = [r for r in rows if r["area"] == "component" and r["ref"] == key[1] and r["field"] == "name"]
        related = [r for r in rows if r["area"] == "netlist" and r["field"] == "网络"
                   and r["ref"] + "." + str(r.get("pin")) in pins]
        if len(label) == 1 and related:
            result.append((label[0], related))
    return result


def segment_text(shape):
    a, b = shape["points"]
    return (f"层 {shape['layers'][0]}  ({a[0]:g}, {a[1]:g}) → ({b[0]:g}, {b[1]:g}) mil"
            f"  线宽 {2*shape['radius']:g} mil")


def copper_note(result):
    if result["status"] == "single":
        a, b = result["before"], result["after"]
        lines = []
        if a:
            lines.append(("改前" if b else "移除") + "  " + segment_text(a))
        if b:
            lines.append(("改后" if a else "新增") + "  " + segment_text(b))
        lines.append(f"试算 {result['trials']} 个单段方案。仅还原该段即可让所查焊盘分组与基线相同。")
        return lines
    return [{"insufficient": "逐段试算均不能恢复全部分组，请核对多处走线的共同影响。",
             "ambiguous": "多个单段方案可恢复分组，无法唯一归因。",
             "not_needed": "所查铜层未发现连接分组变化。",
             "not_verified": "单段推演未验证，请核对双层几何、图元类型、数量及接触边界。"}[result["status"]]]


def connection(group, changes, before, after, test):
    """One board summary counts pair changes without calling them separate faults."""
    pairs = group["rows"]
    pins = sorted({pin for row in pairs for pin in row["pair"]})
    facts = []
    for side, title in (("schematic", "网表"), ("copper", "双层铜")):
        if side == "copper" and not group["copper"]:
            facts.append("双层铜未验证。")
        else:
            split, merge = (sum(r[side] == k for r in pairs) for k in ("split", "merge"))
            facts.append(f"{title}  分裂 {split} 对，合并 {merge} 对")
    facts.append("涉及 " + "、".join(pins[:14]) + (" 等" if len(pins) > 14 else ""))
    related = [r for r in changes if r["area"] == "netlist" and r["field"] == "网络"
               and r["ref"]+"."+str(r.get("pin")) in pins]
    try:
        labels = port_candidates(before, after, changes, set(pins))
    except BAD:
        labels = []
    covered = list(related)
    for label, rows in labels:
        covered.append(label)
        facts.append(f"{label['page']} 页网络端口 {label['before']} → {label['after']}，"
                     f"同页 {len(rows)} 个引脚有相同网名变化。")
    experiment = copper_note(test)
    if test["status"] == "single":
        facts.extend(experiment[:-1])
    if any(row["relation"] == "different" for row in pairs):
        title = "优先查网表与铜层不同步"
        action = "核对同一引脚对的网表、PCB 焊盘网名与实际铜线，查找漏连、误接或未同步的版本。"
    elif not group["copper"]:
        title = "网表变化，铜层待核"
        action = "补采 PCB 并核对焊盘归属，在铜层证据完整前保留未验证。"
    else:
        title = "两侧同步变化"
        action = "逐脚与基线对照，先确认原理图连接意图，再核查 PCB 走线与过孔。"
    if labels:
        title += " · 核对端口改名"
        action = "先对照上述端口与其他图页同名网络，排查误改名或撞名。" + action
    if test["status"] == "single":
        action += "优先复查列出的走线，勿凭试算直接布线。"
    directions = {r[k] for r in pairs for k in ("schematic", "copper")}
    impacts = []
    if "merge" in directions:
        impacts.append("原先分开的支路可能互相影响，若两端均为驱动端，需要排查输出冲突。")
    if "split" in directions:
        impacts.append("原有路径可能中断，依赖该连接的输入可能失去信号或偏置。")
    item = finding(group["board"], "connection", title, facts, "".join(impacts), action,
                   "重新取证，确认未授权的引脚对变化消失，网表与铜层分别复核，并重跑原生检查。", covered)
    item["experiment"] = experiment[-1]
    return item


def capacitor_hint(ref, snapshots):
    if not ref.startswith("C") or not snapshots:
        return None
    a, b = snapshots
    first, last = a[1].get(ref), b[1].get(ref)
    if not first or not last or any(not first.get(k) or first[k] != last.get(k) for k in ("id", "uniqueId")):
        return None
    old, new = (effects.numeric(ref, parts, bom) for _, parts, bom, *_ in snapshots)
    if old and new and old != new:
        return (f"标称容值为原来的 {float(new/old):.5g} 倍。若两端电压变化量相同，理想充放电量按此比例变化。"
                "不能据此推断实际延时或启动故障。")
    return None


def field_findings(name, changes, rule, notes, snapshots):
    grouped = defaultdict(list)
    for row in changes:
        grouped[row["ref"]].append(row)
    for ref, rows in grouped.items():
        areas = {"component": "器件", "netlist": "网表", "bom": "原理图 BOM"}
        facts = [f"{r.get('page') or '—'}  ·  {areas.get(r['area'], '字段')}  ·  {r['field']}  "
                 f"{r['before']} → {r['after']}" for r in rows[:8]]
        if len(rows) > 8:
            facts.append(f"共 {len(rows)} 项，完整记录见差异表。")
        hints = [x for x in notes if x["board"] == name and ref in x["refs"]]
        impact = "请先确认器件用途和装配状态，现有证据不足以判断功能后果。"
        if not hints and any(row["field"] == "value" for row in rows):
            impact = capacitor_hint(ref, snapshots) or impact
        if hints:
            impact = "  ".join(n["interpretation"] for n in hints[:2])
        rows.sort(key=lambda r: r["area"] == "bom")
        advice = list(dict.fromkeys(repair.advice(r, rule) for r in rows))
        yield finding(name, "field", ref + " · 许可外字段", facts, impact,
                      "".join(advice[:3]), "在独立修订版核对同一位号的源属性、引脚与原理图 BOM。", rows)


def diagnose(report, models, groups, sides, copper):
    queue, tests = [], {}
    old, new = map(boards, models)
    try:
        notes = effects.analyze(report, models)
    except BAD:
        notes = []
    gaps = bool(report.get("reviewGaps") or report.get("ambiguousTarget"))
    for group in groups:
        name = group["board"]
        changes = [r for r in report.get("changes", []) if r["board"] == name
                   and r["classification"] == "outside"]
        if not group["copper"]:
            queue.append(finding(name, "gap", "联查证据不足", [group["gap"]],
                                 "未知，不能排除额外连接变化。", "核查两版板名和器件身份，补采 PCB 证据。",
                                 "重新打开联查摘要，确认该板不再缺证。"))
        if group["rows"]:
            test = tests[name] = trial(group, sides, copper.get(name, {}))
            case = connection(group, changes, old[name]["schematic"], new[name]["schematic"], test)
            queue.append(case)
            covered = {id(r) for r in case["rows"]}
            changes = [r for r in changes if id(r) not in covered]
        if not gaps and changes:
            try:
                snapshots = (effects.side(models[0], old[name]), effects.side(models[1], new[name]))
            except BAD:
                snapshots = None
            queue.extend(field_findings(name, changes, report["permission"], notes, snapshots))
    if gaps or report["decision"] == "not_verified":
        queue.insert(0, finding("全局", "gap", "许可证据不足", ["存在采集缺口或许可对象不明确。"],
                                "无法给出完整归因。", "先核对板名、位号与原件，补齐证据。",
                                "重新采集后检查许可是否可判定。"))
    elif report.get("scopedTargetMatched") is False:
        queue.append(finding("许可", "target", "目标改值未达成", [target_status(report)],
                             "授权变更尚未按要求落实。", "先核实指定板和原值，再在修订副本落实许可值。",
                             "同一许可复验，逐项检查目标值与 BOM。"))
    if not queue:
        queue.append(finding("全局", "review", "复核现有结论", [report["reason"]],
                             "当前规则未提取出可单独归因的异常。", "检查原生 DRC，并按实际用途复核变更。",
                             "最终以原许可复验和板级检查为准。"))
    priority = {"gap":0, "connection":1, "field":2, "target":3, "review":4}
    queue.sort(key=lambda item: (priority[item["kind"]], item["board"], item["title"]))
    return dict(items=queue, target=target_status(report), trials=tests, writeback=False)
