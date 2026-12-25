"""Read-only questions over revalidated local evidence. No free-form tool calls."""
import re

from . import brief, crosscheck, effects, recheck
from .native import require

SUBJECT = r"(?:这[个颗条根]?)?(?:电容|电阻|连接|网络|走线|端点)|[RC]\d+[A-Z]*"
QUESTIONS = {
    "module": r"(?:属于|是)(?:什么|哪个)(?:功能)?模块|模块识别",
    "flow": r"(?:故障)?(?:会)?影响哪些(?:下游)?(?:器件|模块)|传播路径|故障如何传播",
    "probe": r"(?:应该)?(?:优先|先)(?:测量|测|检查)(?:哪些节点|哪里)|测点建议",
    "why": r"(?:为什么|为何)(?:被)?(?:拦截|不能改|不允许修改|不通过|被拒绝)|(?:原理图)?DRC(?:都)?通过了?为什么还(?:会)?拦截",
    "risk": r"(?:如果)?(?:保留(?:这项修改|这个改动|变化)?)?(?:可能)?(?:会)?有(?:什么|哪些)(?:风险|影响|后果)|风险是什么|会怎么样",
    "pins": r"(?:接到|接了|连到|连了)(?:哪些|什么)网(?:络)?|引脚有什么变化",
    "next": r"(?:应该)?(?:怎么|如何)(?:复核|检查|修复|验证)",
}


def parse(text):
    if not isinstance(text, str) or not text.isprintable() or len(text) > 90:
        return None
    text = re.sub(r"\s+", "", text.strip()).rstrip("？?")
    for key, pattern in QUESTIONS.items():
        match = re.fullmatch(rf"(?P<obj>{SUBJECT})?(?:{pattern})", text, re.I)
        if match:
            return key, (match["obj"] or "").upper()
        if key == "why":
            match = re.fullmatch(rf"(?:为什么|为何)({SUBJECT})(?:不能改|被拦截|不允许修改)", text, re.I)
            if match:
                return key, match[1].upper()
    return None


def refs(item):
    return {row["ref"] for row in item["rows"] if row.get("ref")}


def select(items, subject, default):
    if not subject:
        return default if default is not None and 0 <= default < len(items) else None
    if subject.endswith(("网络", "连接", "端点", "走线")):
        matches = [i for i, x in enumerate(items) if x["kind"] == "connection"]
    else:
        pattern = (r"C\d+[A-Z]*" if subject.endswith("电容") else
                   r"R\d+[A-Z]*" if subject.endswith("电阻") else re.escape(subject))
        matches = [i for i, x in enumerate(items) if x["kind"] == "field"
                   and any(re.fullmatch(pattern, r) for r in refs(x))]
    return matches[0] if len(matches) == 1 else None


def pins(models, name, ref):
    snapshots = [effects.side(m, effects.boards(m)[name]) for m in models]
    values = [s[1][ref] for s in snapshots]
    if not all(values[0].get(k) and values[0][k] == values[1].get(k) for k in ("uniqueId", "id")):
        return []
    maps = [effects.endpoint_map(s[4]) for s in snapshots]
    a, b = [x[0].get(ref, {}) for x in maps]
    if not a or a.keys() != b.keys() or any(len(x["pins"]["items"]) != len(a) for x in values):
        return []
    identities = [{str(p["number"]): p.get("id") for p in x["pins"]["items"]} for x in values]
    if identities[0] != identities[1] or identities[0].keys() != a.keys() or not all(identities[0].values()):
        return []
    lines = []
    for pin in sorted(a):
        peers = [set(members[nets[ref][pin]]) - {f"{ref}.{pin}"} for nets, members in maps]
        line = f"{pin} 脚   {a[pin]} → {b[pin]}"
        for title, diff in (("新增同网端点", peers[1]-peers[0]), ("移出同网端点", peers[0]-peers[1])):
            if diff:
                line += f"    {title} {len(diff)} 个  " + "、".join(sorted(diff)[:5])
                if len(diff) > 5:
                    line += " 等"
        lines.append(line)
    return lines


def explain(bundle, query, default, models):
    data = bundle["diagnosis"]
    s = brief.summary(bundle)
    key, subject = query
    if s["decision"] == "not_verified" or any(x["kind"] == "gap" for x in data["items"]):
        return None, [("未验证", "请补齐原理图、PCB 和许可对象证据后重新采集。")]
    general = key == "why" and not subject
    idx = select(data["items"], subject, default)
    if not general and idx is None:
        return None, [("请明确对象", "未找到唯一对应的排查项。请选择左侧条目，再问“有什么影响”或“怎么复核”。")]
    lines = [("原理图" + brief.VERDICT[s["decision"]], data["target"])]
    if general:
        lines.append(("判定依据", bundle["report"]["reason"]))
        lines.append(("原理图 DRC", f"改前{brief.DRC[s['before']]}，改后{brief.DRC[s['after']]}。"
                      "规则检查与改版许可分别判断，DRC 通过不能证明没有额外改动。"))
        for item in data["items"][:6]:
            lines.append((item["board"] + " · " + item["title"], "  ".join(item["facts"][:2])))
        return None, lines
    item = data["items"][idx]
    if key in ("module", "flow", "probe"):
        from .propagation import answer
        return idx, answer(bundle["report"], models, item, key) + lines

    lines.append((item["board"] + " · " + item["title"], "\n".join(item["facts"])))
    if item["kind"] == "field":
        lines.append(("许可范围", "该字段变化超出了本次许可。若确有设计需要，请另行评审。"))
        try:
            ref, = refs(item)
            evidence = pins(models, item["board"], ref)
        except (KeyError, ValueError, TypeError, IndexError, AttributeError):
            evidence = []
        lines.append(("原理图引脚 · 改前 → 改后", "\n".join(evidence) or "引脚对应未验证，不能判断同网端点变化。"))
    if key == "pins" and item["kind"] not in ("connection", "field"):
        lines.append(("引脚未验证", "请指定存在许可外变化的器件或连接。"))
    if key == "next":
        lines.append(("建议先查", item["action"]))
    lines.append(("保留改动的可能影响 · 非实测", item["impact"]))
    lines.append(("复核方法", item["verify"]))
    priority = {"risk": "保留改动", "why": "许可范围", "pins": "原理图引脚", "next": "建议先查"}
    lines.sort(key=lambda row: not row[0].startswith(priority[key]))
    return idx, lines


def ask(args, binding, query, default):
    bundle = crosscheck.check(*args, explain=True)
    require(bundle["binding"] == binding, "证据已变化")
    report, models = recheck.restore(*args)
    require(report["binding"] == bundle["report"]["binding"], "取证身份变化")
    return explain(bundle, query, default, models)
