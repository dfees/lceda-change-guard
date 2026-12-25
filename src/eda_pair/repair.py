"""Read-only follow-up on two independently verified baseline comparisons."""
from .native import require, fingerprint
from .recheck import restore


def key(row):
    return (row["board"], row["ref"], str(row.get("pin") or ""), row["area"], row["field"])


def advice(row, rule):
    field = row["field"]
    target = row["ref"] == rule["ref"] and rule.get("board", row["board"]) == row["board"]
    old = row["before"]
    if target and (field.startswith("目标未达") or field in ("value", "Value")):
        return "核对基线旧值与授权板卡，仅在两者一致时落实许可值 " + rule["after"] + "。"
    if field == "网络":
        if old is None:
            return "核查新增连接和所属器件，按基线逐脚核对，勿只改网名。"
        return f"对照基线恢复至 {old}，复核同网端点和跨页标签。"
    if field == "designator":
        return "核实新增或移除的器件及全部所属连接，按基线人工处理。"
    if field == "value" and old is not None:
        return f"核对器件身份后恢复原值 {old}，同步核对 BOM。"
    if row["area"] == "bom":
        return "核对源器件和独立属性，重新导出 BOM 核验，不直接改表。"
    return "对照原图与器件身份复核此字段，不自动覆盖。"


def issues(report):
    result = {}
    for i, row in enumerate(report["changes"]):
        if row["classification"] != "outside":
            continue
        token = key(row)
        require(token not in result, "同一字段出现多条证据，无法唯一复验。")
        result[token] = dict(row=row, index=i, advice=advice(row, report["permission"]))
    return result


def compare(first, second):
    require(first["decision"] == "blocked" and second["decision"] in ("allowed", "blocked"),
            "需使用被拦截的问题版及证据完整的修订版。")
    require(first["run"] != second["run"] and first["permission"] == second["permission"],
            "请使用不同记录和完全相同的许可。")
    for item in (first, second):
        require(not item["reviewGaps"] and not item["ambiguousTarget"] and item["writeback"] is False
                and item["scope"] == "schematic_only", "证据不完整或授权对象不明确。")
    for k in ("manifestSha256", "selectedPathSha256"):
        require(first["binding"][0][k] and first["binding"][0][k] == second["binding"][0][k],
                "改前基线不是同一路径或内容已变。")
    require(first["binding"][1]["selectedPathSha256"] != second["binding"][1]["selectedPathSha256"],
            "问题版和修订版必须是独立文件。")
    a, b = issues(first), issues(second)
    rows = []
    for token in sorted(a.keys() | b.keys()):
        previous, current = a.get(token), b.get(token)
        if previous and current:
            require(fingerprint(previous["row"]["before"]) == fingerprint(current["row"]["before"]),
                    "改前字段不一致。")
            state = "remaining"
        else:
            state = "cleared" if previous else "new"
        rows.append(dict(key=list(token), state=state, previous=previous, current=current))
    passed = second["decision"] == "allowed" and second["scopedTargetMatched"] is True and not b
    require(passed or second["decision"] == "blocked", "许可结果与字段证据冲突。")
    return dict(status="allowed" if passed else "blocked", permission=first["permission"],
                runs=[first["run"], second["run"]], rows=rows, reason=second["reason"],
                counts={s: sum(x["state"] == s for x in rows) for s in ("cleared","remaining","new")},
                drc=[first["drc"][0],first["drc"][1],second["drc"][1]],
                baselineSha256=first["binding"][0]["manifestSha256"],
                scope="schematic_only", wholeBoard="not_verified", writeback=False)


def verify(before, problem, revision, original_run, revised_run):
    first, _ = restore(original_run, before, problem)
    second, _ = restore(revised_run, before, revision, first["permission"])
    return compare(first, second)


STATES = {"cleared":"不再越界", "remaining":"仍越界", "new":"新增越界"}
AREAS = {"component":"器件", "netlist":"网络", "bom":"原理图 BOM"}


def summary(data):
    counts = data["counts"]
    verdict = "原理图许可通过" if data["status"] == "allowed" else "仍拦截"
    return verdict + "　·　" + "　".join(f"{name} {counts[k]}" for k,name in STATES.items()) + "（字段）"


def detail(item):
    board, ref, pin, area, field = item["key"]
    obj = item["current"] or item["previous"]
    row = obj["row"]
    loc = f"{board} / {ref}" + ("." + pin if pin else "")
    def value(v):
        if isinstance(v, (list, dict)):
            return "结构摘要 " + fingerprint(v)[:12]
        return "—" if v is None else str(v)
    def side(x):
        return value(x["row"]["after"]) if x else "未列越界"
    return (f"{STATES[item['state']]}　{loc} · {AREAS[area]} / {field}\n"
            f"基线 {value(row['before'])}　问题版 {side(item['previous'])}　修订版 {side(item['current'])}")


def lines(data, intro=()):
    yield from intro
    rule = data["permission"]
    yield summary(data)
    yield data["reason"]
    yield f"许可　{rule.get('board') or '唯一目标板'} / {rule['ref']}　{rule['before']} → {rule['after']}"
    yield "记录　" + " / ".join(data["runs"])
    yield "基线 SHA-256　" + data["baselineSha256"]
    if not intro:
        from .brief import DRC, drc_state
        yield "原理图 DRC（取证记录）　" + "　".join(
            name + " " + DRC[drc_state(group)] for name, group in zip(("基线","问题版","修订版"),data["drc"]))
    yield "只读。未列越界不证明逐字恢复，也不代表整板通过。PCB、实物、修复过程与版本血缘未验证。"
    for item in data["rows"]:
        yield detail(item)
        if item["current"]:
            yield "建议　" + item["current"]["advice"]


def export(data, intro=()):
    return export_lines(lines(data, intro))


def export_lines(content, *, goal=False):
    from html import escape
    from uuid import uuid4
    from .environment import ROOT
    from .native import c
    folder = ROOT / "reports"
    folder.mkdir(exist_ok=True)
    c.refuse_link(folder)
    require(folder.resolve()==folder, "报告路径异常。")
    path = folder / (("goal-" if goal else "repair-") + uuid4().hex[:12] + ".html")
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>修复复验</title><style>body{margin:4vw auto;max-width:950px;padding:1em;background:#f3f6fa;color:#192f4c;
font:16px/1.6 sans-serif}p{white-space:pre-wrap;overflow-wrap:anywhere;background:white;padding:12px}
h1,p:first-of-type{color:#174c95;font-weight:bold}</style><h1>原理图 · 修复复验</h1>"""
    if goal:
        html = html.replace("修复复验", "设计目标核验")
    with path.open("x", encoding="utf-8") as f:
        f.write(html + "".join("<p>"+escape(s)+"</p>" for s in content)+"</html>")
    return path.name
