"""Resolve a reference only within a single active diagnosis."""
import re
from . import intent
from .native import require


def prior(rounds):
    if len(rounds) < 2:
        return None
    previous, current = rounds[-2:]
    if (current["binding"] != previous["binding"] or
            any(x["status"] != "review" for x in (previous, current))):
        return None
    a, b = previous["answers"], current["answers"]
    changed = [k for k in a.keys() | b.keys() if a.get(k) != b.get(k)]
    if len(changed) == 1 and changed[0] in b and changed[0] in intent.MASK:
        return changed[0]
    return None


def resolve(text, rounds):
    require(rounds and rounds[-1]["status"] == "review", "请先完成诊断。")
    require(isinstance(text, str) and len(text) <= 160 and text.isprintable(), "请用一行简短回答。")
    clean = re.sub(r"^(?:刚才说错了|我说错了|更正一下|更正)[，,：:]?", "", text.strip(), count=1)
    parts = intent.clauses(clean)
    topics = rounds[-1]["topics"]
    for i, part in enumerate(parts):
        match = re.fullmatch(r"(上一项|刚才那项|上一条|它|这个)?(?:改为|改成)?(.+)", part)
        pronoun, body = match.groups()
        if intent.SUBJECT.match(part):
            continue
        if not any(re.fullmatch(pattern, body) for pattern in intent.PATTERNS.values()):
            continue
        key = prior(rounds) if pronoun in ("上一项", "上一条", "刚才那项") else None
        if key and key in topics:
            parts[i] = intent.MASK[key] + body
        else:
            choices = {k: "，".join(parts[:i] + [v + body] + parts[i+1:])
                       for k, v in intent.MASK.items() if k in topics}
            require(choices, "没有可对应的对象，请使用当前问题的按钮。")
            return None, choices, i+1
    return "，".join(parts), {}, None


def changes(draft, report, data):
    from . import dialog
    rows = []
    for key, new in draft.items():
        label = dialog.SUBJECT[key]
        if key == "fields":
            item, = [x for x in data["items"] if x["kind"] == "field"]
            label = item["board"] + " / " + item["rows"][0]["ref"]
        old = report["answers"].get(key)
        options = dialog.options(key)
        before = options[old][0] if old else "未答"
        rows.append(f"{label}  {before} → {options[new][0]}")
    return "    ·    ".join(rows)
