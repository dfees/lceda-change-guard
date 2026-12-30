"""Streaming failure evidence across all actually searched tiers."""
from .design_goal import fmt


def threshold(power, strict):
    # Smallest representable input in mW, without rounding through a float.
    ticks, remainder = divmod(power.numerator * 10**9, power.denominator)
    ticks += int(strict or bool(remainder))
    if ticks >= 10**19:
        return None
    return f"{ticks//10**9}.{ticks%10**9:09d}".rstrip("0").rstrip(".")


class Trace:
    def __init__(self):
        self.tested = self.blocked = 0
        self.nearest = self.lowest = None

    def observe(self, changes, low, high, margin, power):
        self.tested += 1
        if margin < 0:
            if self.nearest is None or margin > self.nearest[0]:
                self.nearest = margin, low, high, changes
        elif power is not None:
            self.blocked += 1
            if self.lowest is None or power < self.lowest[0]:
                self.lowest = power, low, high, changes

    def explain(self, plan, eligible):
        facts = dict(total=self.tested, blocked=self.blocked)
        if self.lowest:
            power, low, high, changes = self.lowest
            strict = plan.get("strict", False)
            return dict(facts, cause="power", exact=str(power), strict=strict,
                        threshold=threshold(power, strict), changes=changes,
                        minimum=fmt(low), maximum=fmt(high), mW=fmt(power))
        if self.nearest:
            margin, low, high, changes = self.nearest
            return dict(facts, cause="target", gap=fmt(-margin), minimum=fmt(low),
                        maximum=fmt(high), changes=changes)
        needed = 2 if plan["strategy"] == "joint" else 1
        return dict(facts, cause="locked" if eligible < needed else "catalog",
                    eligible=eligible, needed=needed)


def lines(facts, unit):
    yield f"约束诊断 · 已搜索 {facts['total']} 组替代值，仅限本次目录和修改策略。"
    cause = facts["cause"]
    if cause == "locked":
        yield f"当前可修改 {facts['eligible']} 件，策略至少需要 {facts['needed']} 件。"
    elif cause == "catalog":
        yield "标准值目录中没有可试的替代组合。"
    else:
        change = "，".join(k+" → "+v for k,v in facts["changes"].items())
        span = f"{facts['minimum']} 至 {facts['maximum']} {unit}"
        if cause == "power":
            yield (f"满足目标范围的 {facts['blocked']} 组均被功耗条件排除。"
                   f"最低功耗约 {facts['mW']} mW · {change} · 范围 {span}。")
            if facts["threshold"]:
                rule = "严格低于" if facts["strict"] else "不超过"
                yield f"仅调整上限时，按最多九位小数可输入的最小条件为功耗{rule} {facts['threshold']} mW。"
            else:
                yield "所需上限超出可输入范围。"
        else:
            yield (f"未计功耗就已全部超出目标。最接近的是 {change}，范围 {span}，"
                   f"最大越界量 {facts['gap']} {unit}。仅调整功耗无效。")
    yield "以上为失败分析，未更改约束，未授权替换。"
