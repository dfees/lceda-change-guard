"""Bounded exhaustive search over preferred values. No CAD or write operations."""
from fractions import Fraction
from itertools import product
from .native import require
from decimal import Decimal
from . import design_goal as goal

E24 = (10,11,12,13,15,16,18,20,22,24,27,30,33,36,39,43,47,51,56,62,68,75,82,91)
E12 = E24[::2]


def catalog(ref, original):
    resistor = ref.startswith("R")
    for decade in range(-2, 7) if resistor else range(-13, -3):
        for mantissa in E24 if resistor else E12:
            value = Decimal(mantissa).scaleb(decade)
            exact = Fraction(value)
            if not original/10 <= exact <= original*10 or exact == original:
                continue
            units = ((6, "MΩ"), (3, "kΩ"), (0, "Ω")) if resistor else (
                (-3, "mF"), (-6, "uF"), (-9, "nF"), (-12, "pF"))
            exp, unit = next(((e, u) for e, u in units if value >= Decimal(1).scaleb(e)), units[-1])
            yield exact, format(value.scaleb(-exp).normalize(), "f") + unit


def trial(snapshot, changes):
    # Overlay hypothetical values on isolated dictionaries, never on evidence.
    copy = list(snapshot)
    for index, field in ((1, "value"), (2, "Value")):
        copy[index] = dict(snapshot[index])
        for ref, label in changes.items():
            copy[index][ref] = dict(snapshot[index][ref], **{field: label})
    return copy


def reuse_index(snapshot):
    """Only populated parts whose schematic and BOM agree, scoped to this board."""
    keys, sources = {}, {}
    for ref, part in sorted(snapshot[1].items()):
        fp = part.get("footprint")
        if not isinstance(fp, dict):
            continue
        name, uid = fp.get("name"), fp.get("uuid")
        if not all(isinstance(v, str) and v.strip() for v in (name, uid)):
            continue
        if snapshot[2].get(ref, {}).get("Footprint") != name:
            continue
        value = goal.passive.value(snapshot, ref)
        if value and value.is_finite():
            keys[ref] = (ref[0], uid, name)
            sources.setdefault((keys[ref], Fraction(value)), []).append(ref)
    return keys, sources


def matches(index, targets, choice):
    keys, sources = index
    result = {}
    for ref, (value, _) in zip(targets, choice):
        candidates = sources.get((keys.get(ref), value), ())
        witness = next((k for k in candidates if k not in targets), None)
        if witness:
            result[ref] = witness
    return result


def search(snapshot, ref, mode, partner, voltage, lower, upper, resistance, variation, joint=False, *, ranked=False, reuse=None, measure=None, consider=None, trace=None):
    lo, hi = goal.number(lower), goal.number(upper)
    volts = goal.number(voltage) if mode in ("divider", "feedback") else None
    r, other = (goal.number(x)/100 for x in (resistance, variation)) if resistance.strip() else (0, 0)
    partner = partner.strip().upper()
    targets = [ref]
    if joint:
        require(partner and partner != ref, "联合优化需要两个不同的位号。")
        links, _ = goal.passive.index(snapshot)
        goal.terminals(snapshot, links, partner)
        if mode == "parallel":
            require(set(links[ref].values()) == set(links[partner].values()),
                    "另一位号必须属于相同的并联支路。")
        targets.append(partner)
    originals = [Fraction(goal.passive.value(snapshot, k)) for k in targets]
    pools = [list(catalog(k, original)) for k, original in zip(targets, originals)]
    index = goal.passive.index(snapshot)
    ranking = []
    tested = over = 0
    for choice in product(*pools):
        changes = {k: item[1] for k, item in zip(targets, choice)}
        distance = sum(abs(item[0]/v - 1) for item, v in zip(choice, originals))
        tested += 1
        candidate = trial(snapshot, changes)
        nominal = goal.model(candidate, mode, ref, partner.strip().upper(), volts, index)[1]
        low, high = goal.bounds(mode, nominal, volts, r, other)
        margin = min(low-lo, hi-high)
        if margin < 0 and trace is not None:
            trace.observe(changes, low, high, margin, None)
        if margin >= 0:
            power = {}
            exact = None
            if measure:
                check = measure({k: item[0] for k, item in zip(targets, choice)}, exact=True)
                if not check["within"]:
                    if trace is not None:
                        trace.observe(changes, low, high, margin, check["exact"])
                    over += 1
                    continue
                power["mW"] = check["mW"]
                exact = check["exact"]
            witnesses = matches(reuse, targets, choice) if reuse is not None else {}
            score = (-len(witnesses), -margin, distance, choice)
            item = dict(**power, **({"reuse": witnesses} if reuse is not None else {}),
                changes=changes, nominal=goal.fmt(nominal), minimum=goal.fmt(low),
                maximum=goal.fmt(high), margin=goal.fmt(margin))
            if consider:
                consider(item, targets, choice, margin, distance, exact)
            ranking.append((score, item))
    ranking.sort(key=lambda row: row[0])
    result = dict(joint=joint, targets=targets, tested=tested, count=len(ranking), best=[row[1] for row in ranking[:5]])
    if ranked:
        result["over"] = over
        result["ranking"] = ranking[:5]
    return result


def lines(data):
    result = data["recommendations"]
    unit = data["unit"]
    scope = "容差全范围" if "worst" in data else "仅标称，未评估容差"
    kind = "双件联合" if result["joint"] else "单件"
    if "relief" in result:
        from .relief import lines as proposals
        yield from proposals(result["relief"], unit)
    if result.get("conflict"):
        from .conflict import lines as explain
        yield from explain(result["conflict"], unit)
    if result.get("review"):
        from .choice_review import review
        yield from review(data)
    if result.get("locked"):
        yield "禁止改动 · " + "、".join(result["locked"]) + "（保留改后值，仍参与计算）"
    yield f"{kind}改后替代方案 · {scope}　{result['count']} / {result['tested']} 组满足目标"
    if "turns" in result:
        yield f"已应用 {result['turns']} 轮追问 · 方案编号按性能、复用、低功耗固定排列"
        if result.get("answer"):
            yield result["answer"]
    if "steps" in result:
        yield result["source"] + "　·　" + " → ".join(result["steps"])
    if result.get("auto"):
        yield "比较范围 " + "、".join(result["targets"]) + "　·　每组只改列出的位号，其余保持改后值。"
        if result.get("power"):
            yield result["power"]["summary"]
        if data.get("worst", data)["matched"] and (not result.get("power") or result["power"]["within"]):
            yield "当前参数已满足本项目标，建议保留。以下仅供比较。"
    else:
        yield "试算对象 " + "、".join(result["targets"]) + "　·　所列位号均须改变，其他元件保持改后值。"
    if result.get("reuse"):
        yield "优先复用 BOM · 按有同板参考的件数、最小裕量降序，再按相对改变量升序。最多 5 组。"
        yield "仅核对同类、同值、同封装的在装参考件。未确认料号或可替换性，未授权替换。"
    else:
        yield "仅作参数试算，未授权替换。按最小裕量降序，最多显示 5 组。"
    if result.get("decisions"):
        from .decisions import describe
        yield from describe(result, unit)
    if not result["best"]:
        yield "本次搜索范围内无符合项。请核对目标、容差和支路假设。"
    for i, item in enumerate(result["best"], 1):
        choice = "，".join(k + " → " + v for k, v in item["changes"].items())
        yield (f"{i}. {choice}　标称 {item['nominal']} {unit}　裕量 {item['margin']} {unit}"
               + (f"\n    范围 {item['minimum']} 至 {item['maximum']} {unit}" if "worst" in data else ""))
        if "mW" in item:
            yield f"支路总功耗 {item['mW']} mW"
        if "reuse" in item:
            yield "BOM 参考 " + "，".join(k + " 对照 " + item["reuse"].get(k, "未找到同规格证据")
                                         for k in item["changes"])
    yield "仅查改后值的 0.1 至 10 倍，R 用 E24，C 用 E12。未查库存、封装、额定值或其他设计条件。"
    yield "以下为实际取证版本的核验结果，未应用建议。"
