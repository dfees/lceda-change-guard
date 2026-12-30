"""Streaming optima over all feasible choices in the permitted search tier."""
from . import recommend

TITLES = {"margin": "性能优先", "reuse": "复用优先", "power": "低功耗优先"}


class Decisions:
    def __init__(self, snapshot):
        self.index = recommend.reuse_index(snapshot)
        self.winners = {}

    def consider(self, item, targets, choice, margin, distance, milliwatts):
        refs = recommend.matches(self.index, targets, choice)
        tie = (distance, tuple(targets), choice)
        scores = {"margin": (-margin, tie)}
        if refs:
            scores["reuse"] = (-len(refs), -margin, tie)
        if milliwatts is not None:
            scores["power"] = (milliwatts, -margin, tie)
        for key, score in scores.items():
            if key not in self.winners or score < self.winners[key][0]:
                self.winners[key] = (score, dict(item, reuse=refs))

    def result(self):
        return {key: pair[1] for key, pair in self.winners.items()}


def rows(result):
    seen = {}
    for key, title in TITLES.items():
        item = result["decisions"].get(key)
        if not item:
            reason = "无可行替代方案" if not result["count"] else (
                "未找到同板同值同封装参考" if key == "reuse" else "未启用功耗约束，未比较")
        else:
            identity = tuple(sorted(item["changes"].items()))
            reason = {"margin": "距目标边界的最小裕量最大",
                      "reuse": "同板参考最多 · " + "、".join(k+" 参考 "+v for k,v in item["reuse"].items()),
                      "power": "支路总功耗最低"}[key]
            if identity in seen:
                reason += " · 与" + seen[identity] + "相同"
            seen.setdefault(identity, title)
        yield key, title, item, reason


def describe(result, unit):
    yield f"多方案对比 · 同一修改数量下的全部 {result['count']} 组可行方案，复用不代表采购价格。"
    for _, title, item, reason in rows(result):
        if not item:
            yield title + " · " + reason
            continue
        change = "，".join(k + " → " + v for k,v in item["changes"].items())
        power = f" · {item['mW']} mW" if "mW" in item else ""
        yield (f"{title} · {change} · 标称 {item['nominal']} {unit} · 裕量 {item['margin']} {unit}"
               f"{power} · {reason}")
    yield "以下为原排序前五组。"
