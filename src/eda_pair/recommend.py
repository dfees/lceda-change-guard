"""Bounded exhaustive search over preferred values. No CAD or write operations."""
from fractions import Fraction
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


def search(snapshot, ref, mode, partner, voltage, lower, upper, resistance, variation):
    lo, hi = goal.number(lower), goal.number(upper)
    volts = goal.number(voltage) if mode in ("divider", "feedback") else None
    r, other = (goal.number(x)/100 for x in (resistance, variation)) if resistance.strip() else (0, 0)
    current = Fraction(goal.passive.value(snapshot, ref))
    ranking = []
    tested = 0
    for value, label in catalog(ref, current):
        changes = {ref: label}
        distance = abs(value/current - 1)
        tested += 1
        candidate = trial(snapshot, changes)
        nominal = goal.model(candidate, mode, ref, partner.strip().upper(), volts)[1]
        low, high = goal.bounds(mode, nominal, volts, r, other)
        margin = min(low-lo, hi-high)
        if margin >= 0:
            ranking.append(((-margin, distance, label), dict(
                changes=changes, nominal=goal.fmt(nominal), minimum=goal.fmt(low),
                maximum=goal.fmt(high), margin=goal.fmt(margin))))
    ranking.sort(key=lambda row: row[0])
    return dict(tested=tested, count=len(ranking), best=[row[1] for row in ranking[:5]])


def lines(data):
    result = data["recommendations"]
    unit = data["unit"]
    scope = "容差全范围" if "worst" in data else "仅标称，未评估容差"
    yield f"改后替代方案 · {scope}　{result['count']} / {result['tested']} 组满足目标"
    yield "仅作参数试算，未授权替换。按最小裕量降序，最多显示 5 组。"
    if not result["best"]:
        yield "本次搜索范围内无符合项。请核对目标、容差和支路假设。"
    for i, item in enumerate(result["best"], 1):
        choice = "，".join(k + " → " + v for k, v in item["changes"].items())
        yield (f"{i}. {choice}　标称 {item['nominal']} {unit}　裕量 {item['margin']} {unit}"
               + (f"\n    范围 {item['minimum']} 至 {item['maximum']} {unit}" if "worst" in data else ""))
    yield "仅查改后值的 0.1 至 10 倍，R 用 E24，C 用 E12。未查库存、封装、额定值或其他设计条件。"
    yield "以下为实际取证版本的核验结果，未应用建议。"
