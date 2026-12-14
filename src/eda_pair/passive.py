"""Conditional estimates for simple, evidence-matched passive networks."""
from collections import defaultdict
from decimal import Decimal
import re

from .effects import GROUND, RAIL, numeric

SUPPLY = re.compile(r"(?:\+?[1-9]\d*(?:\.\d+)?V\d*|V(?:CC|DD|BAT|BUS|IN)(?:_?[1-9]\d*V\d*)?)", re.I)
RES = re.compile(r"R\d+[A-Z]*")
CAP = re.compile(r"C\d+[A-Z]*")


def index(snapshot):
    links, nodes = defaultdict(dict), defaultdict(set)
    for (ref, pin), net in snapshot[4].items():
        links[ref][pin] = net
        nodes[net].add(ref)
    return links, nodes


def pair(snapshot, links, ref):
    """Match both actual terminals, including primitive, sheet and pin identity."""
    part = snapshot[1].get(ref, {})
    pins = part.get("pins", {}).get("items", [])
    if len(pins) != 2 or len(set(links.get(ref, {}).values())) != 2:
        return None
    terminals = {}
    for pin in pins:
        key = str(pin.get("number") or "")
        net = links[ref].get(key)
        member = snapshot[5].get(net, {}).get(ref + "." + key)
        if not net or not member or len(member) != 4 or not all(member):
            return None
        if member[:3] != (part.get("uniqueId"), part.get("id"), pin.get("id")):
            return None
        terminals[key] = (net, member)
    return terminals if len(terminals) == 2 else None


def value(snapshot, ref):
    if snapshot[1].get(ref, {}).get("includeInBom") is True:
        return numeric(ref, snapshot[1], snapshot[2])
    return None


def note(board, code, refs, fact, text, action, **data):
    return dict(board=board, code=code, refs=refs, pin=None, fact=fact,
                interpretation=text, check=action, estimate=data)


def other(links, ref, node):
    return next(net for net in links[ref].values() if net != node)


def resistance(board, before, after, changed, left, right):
    old_links, old_nodes = left
    links, nodes = right
    signals = {net for ref in changed if RES.fullmatch(ref)
               for net in links.get(ref, {}).values()
               if not GROUND.fullmatch(net) and not RAIL.fullmatch(net) and not SUPPLY.fullmatch(net)}
    for node in sorted(signals):
        if before[5].get(node) != after[5].get(node) or old_nodes.get(node) != nodes[node]:
            continue
        refs = sorted(k for k in nodes[node] if RES.fullmatch(k))
        if not changed.intersection(refs) or len(refs) > 2:
            continue
        if any(not pair(before, old_links, k) or
               pair(before, old_links, k) != pair(after, links, k) for k in refs):
            continue
        values = {k: (value(before, k), value(after, k)) for k in refs}
        if not all(all(v) for v in values.values()) or all(a == b for a, b in values.values()):
            continue
        ends = {k: other(links, k, node) for k in refs}
        up = [k for k in refs if SUPPLY.fullmatch(ends[k])]
        down = [k for k in refs if GROUND.fullmatch(ends[k])]
        if len(up) == len(down) == 1:
            high, low = up[0], down[0]
            fractions = [b / (a + b) for a, b in zip(values[high], values[low])]
            fact = f"{ends[high]} — {high} — {node} — {low} — {ends[low]}"
            text = "按电源与地网名推断分压候选。忽略其他负载时，分压比 " + " → ".join(
                f"{v:.4%}" for v in fractions) + "。"
            yield note(board, "divider", [high, low], fact, text,
                       "核对实际供电、负载和输入范围。分压比不代表实测电压。",
                       node=node, before=str(fractions[0]), after=str(fractions[1]), unit="fraction")
        elif len(refs) == 1 and len(up) + len(down) == 1:
            ref = refs[0]
            peers = nodes[node] - {ref}
            # Require a logic device or connector, never a floating stub or passive-only node.
            if not any(re.fullmatch(r"(?:U|IC|J|H)\d+[A-Z]*", p) and
                       all(not s[1].get(p, {}).get("dnp") for s in (before, after)) for p in peers):
                continue
            a, b = values[ref]
            direction = "上拉" if up else "下拉"
            fact = f"{node} — {ref} — {ends[ref]}，{before[1][ref]['value']} → {after[1][ref]['value']}"
            text = f"疑似{direction}支路。两端压差不变时，理想支路电流为原来的 {float(a / b):.6g} 倍。"
            yield note(board, "pull_up" if up else "pull_down", refs, fact, text,
                       "核对引脚模式、漏电流、输入阈值及外接负载。不能据此确定默认电平。",
                       node=node, currentRatio=str(a / b), unit="ratio")


def banks(snapshot, links):
    """Group directly parallel two-terminal capacitor candidates by exact rail pair."""
    result = defaultdict(dict)
    for ref, pins in links.items():
        if not CAP.fullmatch(ref):
            continue
        positive = {net for net in pins.values() if SUPPLY.fullmatch(net)}
        ground = {net for net in pins.values() if GROUND.fullmatch(net)}
        for rail in positive:
            for ret in ground:
                result[rail, ret][ref] = pair(snapshot, links, ref)
    return result


def capacitance(board, before, after, changed, left, right):
    if not any(CAP.fullmatch(k) for k in changed):
        return
    old, new = banks(before, left[0]), banks(after, right[0])
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key, {}), new.get(key, {})
        touched = sorted(changed.intersection(a.keys() | b.keys()))
        if not touched:
            continue
        rail, ret = key
        fact = f"{rail} / {ret} · 直接并联电容候选 {len(a)} → {len(b)} 只"
        action = "核对装配、直流偏压降容、耐压和上电浪涌。不能据此判定去耦效果。"
        data = dict(rail=rail, ground=ret, beforeCount=len(a), afterCount=len(b), unit="uF")
        eligible = a == b and all(a.values())
        totals = []
        missing = set()
        if eligible:
            for snapshot in (before, after):
                values = {k: value(snapshot, k) for k in sorted(a)}
                missing.update(k for k, v in values.items() if not v)
                if not missing:
                    totals.append(sum(values.values()) * Decimal(1000000))
        if len(totals) == 2:
            x, y = totals
            data.update(status="comparable", before=str(x), after=str(y), ratio=str(y / x))
            data["members"] = [dict(ref=k, before=before[1][k]["value"], after=after[1][k]["value"]) for k in sorted(a)]
            fact += "。成员 " + "、".join(sorted(a)[:24]) + (" 等" if len(a) > 24 else "")
            text = (f"候选组标称总容值 {float(x):.7g} µF → {float(y):.7g} µF，"
                    f"改后为原来的 {float(y / x):.6g} 倍。仅统计两网间直接相连的已识别电容。")
        else:
            data.update(status="not_comparable", unresolved=sorted(missing))
            reason = ("装配或数值待核 " + "、".join(sorted(missing)[:6]) if missing
                      else "并联成员、引脚或器件身份不一致")
            text = reason + "。不计算总容值和倍数。"
        yield note(board, "parallel_caps", touched, fact, text, action, **data)


def passive_notes(board, before, after, changed):
    if not changed:
        return
    left, right = index(before), index(after)
    yield from resistance(board, before, after, changed, left, right)
    yield from capacitance(board, before, after, changed, left, right)
