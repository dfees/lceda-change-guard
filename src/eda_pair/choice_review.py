"""Local engineering review, derived only from the rechecked solution."""
from decimal import Decimal
from .decisions import rows


def review(data):
    result = data["recommendations"]
    unit = data["unit"]
    yield "设计评审报告 · " + data["board"] + " / " + data["title"]
    yield data["path"] + " · 目标 " + " 至 ".join(data["limits"]) + " " + unit
    yield "保持改后值的位号（本支路） · " + ("、".join(result["locked"]) or "未额外指定")
    yield " / ".join(result["steps"]) + " · " + ("优先复用" if result["reuse"] else "优先裕量")
    if result["power"]:
        yield result["power"]["summary"]
    if data.get("worst", data)["matched"] and (not result["power"] or result["power"]["within"]):
        yield "优先保留当前参数，已满足本次试算条件。"
    elif not result["count"]:
        yield "当前约束下未找到可行替代方案。未放宽限制。"
    else:
        changes = result["best"][0]["changes"]
        yield "当前偏好首选 · " + "，".join(k+" → "+v for k,v in changes.items())
    winners = result["decisions"]
    for i, (_, title, item, reason) in enumerate(rows(result), 1):
        header = f"{i}. {title} · "
        if not item:
            yield header + reason
            continue
        change = "，".join(k+" → "+v for k,v in item["changes"].items())
        margin = Decimal(item["margin"])
        loss = Decimal(winners["margin"]["margin"]) - margin
        trade = f"裕量 {margin} {unit}（比最大值少 {loss} {unit}）"
        if "mW" in item:
            delta = Decimal(item["mW"]) - Decimal(winners["power"]["mW"])
            trade += f" · 总功耗 {item['mW']} mW（比最低值多 {delta} mW）"
        yield header + change + " · " + reason + "\n" + trade
    yield "差额按显示值计算。仅为模型试算，复用不代表采购价格。未写入工程，未重新运行 DRC。"
