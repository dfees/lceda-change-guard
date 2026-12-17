"""Join verified changes in netlist and two-layer copper partitions, per board."""
from collections import defaultdict
from itertools import combinations, product

from . import recheck
from .board_view import locate_boards
from .copper_guard import audit, VERIFIED
from .locator import net_map
from .native import fingerprint, require
from .pcb_review import compare
from .review import boards

LIMIT = 20000
BAD = (KeyError, ValueError, TypeError, IndexError, AttributeError)


def changed_pairs(old, new):
    """Enumerate only pairs crossing a partition boundary, not a whole power net."""
    require(old and old.keys() == new.keys(), "端点集合不同")
    result = {}
    for kind, a, b in (("split", old, new), ("merge", new, old)):
        buckets = defaultdict(lambda: defaultdict(list))
        for pin in a:
            require(all(isinstance(x, str) and x.strip() for x in (a[pin], b[pin])), "网名缺失")
            buckets[a[pin]][b[pin]].append(pin)
        for group in buckets.values():
            for left, right in combinations(group.values(), 2):
                require(len(result) + len(left)*len(right) <= LIMIT, "变化端点对过多")
                for pair in product(left, right):
                    result[tuple(sorted(pair))] = kind
    return result


def pins(sch):
    require(sch["status"] == "ok" and sch["uuid"], "缺原理图")
    require(sch["exports"] and all(item["netlist"]["status"] == "ok" for item in sch["exports"]),
            "网表未就绪")
    nets = net_map(sch)
    endpoints, identities, refs, uids = {}, {}, set(), set()
    for page in sch["pages"]:
        require(page["components"]["status"] == "ok", "器件清单不全")
        for part in page["components"]["items"]:
            if part["type"] != "part":
                continue
            ref, uid = part["designator"], part["uniqueId"]
            require(ref and uid and ref.upper() not in refs and uid not in uids, "器件身份歧义")
            refs.add(ref.upper())
            uids.add(uid)
            require(part["pins"]["status"] == "ok" and part["pins"]["items"], "引脚不全")
            for pin in part["pins"]["items"]:
                require(type(pin["noConnect"]) is bool and type(part["includeInPcb"]) is bool,
                        "未核实布板状态")
                number = str(pin["number"])
                key = ref, number
                if part["includeInPcb"] is False or pin.get("noConnect") is True:
                    require(key not in nets, "非布板引脚进入网表")
                    continue
                label = ref + "." + number
                require(part["includeInPcb"] is True and pin["number"] and label not in identities
                        and key in nets, "端点无法唯一绑定")
                endpoints[label] = nets[key]
                identities[label] = (uid, ref, number)
    require(len(endpoints) == len(nets) and endpoints, "网表覆盖不全")
    return endpoints, identities


def copper_changes(delta, inventories, identities, doc):
    require(delta["status"] == VERIFIED and not delta["padsAdded"] and not delta["padsRemoved"],
            "未取得可比较的双层证据")
    require(len(inventories) == 2, "两版证据不全")
    for inventory in inventories:
        require(inventory["identity"][0] == doc, "板卡归属不一致")
        bound = set()
        for uid, item in inventory["items"].items():
            for number, _ in item["pads"].values():
                endpoint = item["ref"] + "." + number
                require(endpoint not in bound and identities[endpoint] == (uid, item["ref"], number),
                        "焊盘与引脚不唯一")
                bound.add(endpoint)
        require(bound == set(identities), "引脚与焊盘覆盖不一致")
    result = {}
    for kind, key in (("split", "splitPairs"), ("merge", "mergedPairs")):
        for a, b in delta[key]:
            pair = tuple(sorted((a, b)))
            require(a != b and a in identities and b in identities and pair not in result
                    and len(result) < LIMIT, "铜端点歧义")
            result[pair] = kind
    return result


def correlate(name, schematics, sides, copper):
    """An unavailable copper comparison must not turn into zero copper changes."""
    out = dict(board=name, status="not_verified", rows=[], logical=False, copper=False)
    try:
        left, right = schematics
        a, ids = pins(left)
        b, other = pins(right)
        require(left["uuid"] == right["uuid"] and ids == other, "引脚身份变化")
        logical = changed_pairs(a, b)
    except BAD:
        out["gap"] = "网表、引脚或两版身份无法完整对应，或差异超限"
        return out
    out["logical"] = True
    try:
        inventories = [sides[k]["boards"][name]["inventory"] for k in ("before", "after")]
        physical = copper_changes(copper[name], inventories, ids, left["uuid"])
        out.update(status="compared", copper=True)
    except BAD:
        physical = {}
        out["gap"] = "缺少可比的双层几何或唯一焊盘映射，请检查 PCB 采集与支持范围"
    for pair in sorted(logical.keys() | physical.keys()):
        l = logical.get(pair, "stable")
        p = physical.get(pair, "stable") if out["copper"] else "unknown"
        out["rows"].append(dict(pair=pair, schematic=l, copper=p,
                                relation="unknown" if p == "unknown" else "matched" if l == p else "different"))
    return out


def check(tag, before, after, requested=None, *, explain=False):
    report, models = recheck.restore(tag, before, after, requested)
    sides = locate_boards(report, models, recheck.EVIDENCE)
    old, new = map(boards, models)
    names = sorted(old.keys() | new.keys())
    pcb = audit(compare(sides, names), sides)
    cross = []
    for name in names:
        pair = [source.get(name, {}).get("schematic") for source in (old, new)]
        cross.append(correlate(name, pair, sides, pcb["copper"]))
    state = "compared" if cross and all(x["copper"] for x in cross) else "not_verified"
    result = dict(boards=cross, status=state, origin="native_replay", wholeBoard="not_verified",
                  writeback=False, report=report, binding=fingerprint([report, cross]))
    if explain:
        from .diagnosis import diagnose
        result["diagnosis"] = diagnose(report, models, cross, sides, pcb["copper"])
    return result
