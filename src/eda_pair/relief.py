"""What-if branches are isolated, never promoted to active recommendations."""
from .native import require


def alternatives(plan, facts):
    if facts.get("threshold"):
        limit = facts["threshold"]
        rule = "严格低于" if plan.get("strict") else "不超过"
        yield "power", "仅将功耗条件改为"+rule+" "+limit+" mW", dict(plan, limit=limit)
    locked = plan.get("locked", ())
    for ref in locked:
        yield "unlock", "仅解锁 "+ref, dict(plan, locked=tuple(k for k in locked if k != ref))
    if plan["strategy"] == "single":
        yield "joint", "仅改为双件联合", dict(plan, strategy="joint")
    elif plan["strategy"] == "joint":
        yield "single", "仅改为单件", dict(plan, strategy="single")


def explore(snapshot, refs, plan, result):
    from .auto_parts import select
    require(result["conflict"] and not result["count"], "当前无需解围，请先检查目标与现有方案。")
    options = []
    for kind, label, trial in alternatives(plan, result["conflict"]):
        check = select(snapshot, refs, trial)
        witness = check["best"][0] if check["count"] else None
        if witness:
            require(not set(witness["changes"]).intersection(check["locked"]), "锁定校验失败。")
        if kind == "power":
            require(witness, "功耗门槛未能复现，停止解围。")
        options.append(dict(kind=kind, label=label, locked=check["locked"], steps=check["steps"],
                            count=check["count"], example=witness))
    return options


def lines(options, unit):
    yield "解围试算 · 原条件仍无解。以下每次只改变一个条件，互不叠加，均未应用。"
    for row in options:
        item = row["example"]
        status = "可恢复" if item else "仍无解"
        yield row["label"] + " · " + status + " · " + " → ".join(row["steps"])
        if item:
            change = "，".join(k+" → "+v for k,v in item["changes"].items())
            power = f" · {item['mW']} mW" if "mW" in item else ""
            yield (f"假设示例 {change} · 范围 {item['minimum']} 至 {item['maximum']} {unit}"
                   f" · 裕量 {item['margin']} {unit}{power}")
    if not any(row["example"] for row in options):
        yield "所列单项调整均未恢复可行解。未尝试放宽目标、容差或同时变更多项。"
    yield "若要采用，请在新一轮识别中明确输入新条件并重新指定需保留的锁定。未写入工程。"
