"""Window-local history of read-only decisions, never persisted or replayed as approvals."""
from copy import deepcopy

from .dialog import TOPICS, options, validate
from .native import require

LIMIT = 12
STATUS = {"not_verified": "未验证", "review": "需复核", "checked": "所选检查完成"}


class Timeline:
    def __init__(self, binding):
        self.binding = binding
        self.rounds = []
        self.total = 0

    def record(self, report):
        require(report["binding"] == self.binding and report["writeback"] is False
                and report["origin"] == "native_replay" and report["wholeBoard"] == "not_verified"
                and report["nativeRerun"] is False and report["status"] in STATUS, "复核记录不一致")
        validate(report["answers"])
        if self.rounds:
            require(report["decision"] == self.rounds[-1]["decision"], "原许可判定发生变化")
        self.rounds.append(deepcopy(report))
        self.total += 1
        self.rounds = self.rounds[-LIMIT:]

    def changes(self, index):
        current = self.rounds[index]
        if index == 0:
            return ["首次诊断" if self.total <= LIMIT else "当前保留的最早一轮"]
        previous = self.rounds[index-1]
        old, new = previous["answers"], current["answers"]
        lines = []
        for key in TOPICS:
            if old.get(key) != new.get(key):
                labels = options(key)
                before = labels[old[key]][0] if key in old else "未答"
                after = labels[new[key]][0] if key in new else "已清除"
                lines.append(f"{TOPICS[key][0]}  {before} → {after}")
        if not lines:
            lines.append("沿用上轮回答")
        if current["status"] == "not_verified":
            lines.append("本轮未验证，不能沿用上轮结果。")
        elif current["status"] != previous["status"]:
            lines.append(STATUS[previous["status"]] + " → " + STATUS[current["status"]])
        else:
            lines.append("诊断状态未变，原许可判定未变。")
        return lines
