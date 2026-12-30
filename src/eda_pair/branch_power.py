"""Ideal total resistor power in mW, using exact upper bounds."""
from fractions import Fraction
from . import design_goal as goal
from .native import require


def budget(snapshot, refs, plan):
    mode = plan["mode"]
    require(mode in ("divider", "parallel"), "该模型未提供支路功耗计算。")
    _, vin, _, _, tolerance, swing = plan["values"]
    v = goal.number(vin if mode == "divider" else plan["initial"])
    if mode == "divider" and swing:
        v *= 1 + goal.number(swing)/100
    scale = 1 - goal.number(tolerance)/100 if tolerance else 1
    base = {k: Fraction(goal.passive.value(snapshot, k)) for k in refs if k.startswith("R")}
    limit = goal.number(plan["limit"])

    def measure(changes, *, exact=False):
        values = [changes.get(k, r)*scale for k, r in base.items()]
        conductance = 1/sum(values) if mode == "divider" else sum(1/r for r in values)
        power = 1000*v*v*conductance
        return dict(mW=goal.fmt(power), within=(power < limit if plan.get("strict") else power <= limit), **({'exact': power} if exact else {}))

    kind = "空载分压稳态" if mode == "divider" else "放电初始峰值"
    current = measure({})
    operator = "严格低于" if plan.get("strict") else "不超过"
    summary = (f"{kind} · 支路电阻总功耗{operator} {plan['limit']} mW · "
               f"按 {goal.fmt(v)} V 和电阻下偏 {tolerance or '0'}% 计算。"
               f"改后 {current['mW']} mW（{'未超限' if current['within'] else '超限'}）。"
               "未核器件额定功率或温升。")
    return measure, dict(summary=summary, **current)
