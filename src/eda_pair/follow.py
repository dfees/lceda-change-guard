"""Strict local follow-ups bound to one verified branch; no executable input."""
import re
from . import decisions
from .design_goal import number
from .native import require


def refine(base, refs, text):
    require(0 < len(text.strip()) <= 120, "请输入一条简短追问。")
    line = re.sub(r"[ \t]+", "", text.strip().rstrip("。？?"))
    require(not re.search(r"\d[ \t]+\d", text), "数字中间请勿留空。")
    plan = dict(base)
    if line in ("生成评审报告", "生成设计评审报告", "把这三个方案的优缺点整理成设计评审报告"):
        return plan, "review"
    if line in ("如何解围", "诊断冲突", "试算解围方案", "如何恢复可行解", "哪个锁定可以解除"):
        return plan, "relief"
    lock = re.fullmatch(r"(?:不能改|不能修改|禁止修改|保持|锁定)([RC][0-9]+[A-Z]*)(?:不变)?(?:[，,]重新(?:帮我)?优化)?", line)
    if lock:
        require(lock[1] in refs, "位号不在当前支路，请核对板卡和位号。")
        locked = set(plan.get("locked", ()))
        require(lock[1] not in locked, "该位号已锁定。")
        locked.add(lock[1])
        plan["locked"] = tuple(sorted(locked))
        return plan, ""
    ask = re.fullmatch(r"(?:为什么不?推荐|解释|为什么选)(第[一二三123]个?|性能优先|复用优先|低功耗优先)(?:方案)?", line)
    if ask:
        name = ask[1]
        if name.startswith("第"):
            index = "一二三123".index(name[1]) % 3
            name = tuple(decisions.TITLES.values())[index]
        return plan, name
    power = re.fullmatch(r"(?:保持|将|把)?(?:支路)?功耗(低于|小于|不超过|上限|上限改为)([0-9]+(?:\.[0-9]+)?)mW"
                         r"(?:[，,](?:再寻找裕量最大的方案|性能优先|优先裕量))?", line)
    if power:
        require(plan["mode"] == "divider" or "initial" in plan, "请先在放电目标中写明初始电压和功耗上限，或选择分压。")
        value = number(power[2])
        strict = power[1] in ("低于", "小于")
        previous = number(plan["limit"]) if "limit" in plan else None
        require(value > 0 and (previous is None or value < previous or
                (value == previous and (strict or not plan.get("strict")))),
                "追问只能收紧功耗条件。放宽时请重新识别。")
        plan.update(limit=power[2], strict=strict)
        if "，" in line or "," in line:
            plan["reuse"] = False
    elif line in ("性能优先", "优先裕量", "优先复用BOM", "复用优先"):
        plan["reuse"] = "复用" in line
    else:
        require(False, "未识别整句。可问「为什么推荐第二个方案」或「功耗低于3.4mW，性能优先」。")
    return plan, ""


def answer(data, title):
    result = data["recommendations"]
    _, _, item, reason = next(row for row in decisions.rows(result) if row[1] == title)
    if not item:
        return title + " · " + reason
    change = "，".join(k+" → "+v for k,v in item["changes"].items())
    unit = data["unit"]
    facts = [title+" · "+change, reason, f"裕量 {item['margin']} {unit}"]
    if "mW" in item:
        facts.append(f"功耗 {item['mW']} mW")
    for key, field, suffix in (("margin","margin",unit), ("power","mW","mW")):
        best = result["decisions"].get(key)
        if best and best["changes"] != item["changes"]:
            facts.append(f"{decisions.TITLES[key]}方案的对照值 {best[field]} {suffix}")
    return " · ".join(facts)
