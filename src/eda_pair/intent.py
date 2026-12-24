"""Ground local intent suggestions in the current read-only diagnosis."""
import re

from . import dialog, spoken
from .native import require, Incomplete

SUBJECT = re.compile(r"(这根线|这条线|网络连接|连接|网络|端点|PCB|版图|电容|电阻|器件|[RC][0-9]+[A-Z]*)")
PATTERNS = {
    "keep": r"(?:(?:不应当?|不应该|不许|不能|不该|不要|别|不允许|禁止)(?:有)?(?:修改|改动|改|动|变动|改变|变化|动过|碰)|(?:需要|必须|应该|应|要)?(?:保持(?:原样|原值|不变|原状|原连接)?|不变))",
    "planned": r"(?:是?在?预期内|符合预期|(?:是)?(?:我)?(?:故意|有意)(?:修改|合并|接通|断开|改动|改变|改|动)(?:了|的)?)",
    "unsure": r"(?:暂时?|还)?(?:不确定|不清楚|不知道)",
}
LABEL = {"keep": "不改", "planned": "改动", "unsure": "未知"}
MASK = {"fields": "器件", "links": "连接", "pcb": "PCB"}


def predict(phrases):
    samples = ("按句意分类。保持原状输出不改，故意修改输出改动，不确定输出未知。\n"
               "端点需要保持不变：不改\n布线是我故意断开的：改动\n电阻不该动：不改\n"
               "器件在预期内：改动\n端点暂不确定：未知\nPCB不要动：不改\n连接是有意修改的：改动\n")
    return ",".join(spoken.generate(samples + p + "：", 'root ::= "不改" | "改动" | "未知"', 8) for p in phrases)


def clauses(text):
    require(type(text) is str and 0 < len(text.strip()) <= 160 and text.isprintable(),
            "请输入 1 至 160 个字符的单行回答。")
    clean = text.replace(" ", "").removesuffix("。")
    parts = re.split(r"(?:[,，;；。](?:但是|但|而且|并且|不过)?|但是|但|而且|并且|不过)", clean)
    require(1 <= len(parts) <= 3 and all(parts), "请分成一至三项，每项写清对象和意图。")
    return parts


def bind(noun, body, data, boards):
    if noun in ("PCB", "版图"):
        topic = "pcb"
    elif noun in ("这根线", "这条线", "网络连接", "连接", "网络", "端点"):
        topic = "links"
        groups = [g for g in boards if g["rows"]]
        require(len(groups) == 1, "连接变化无法唯一对应，请先核对板卡。")
        if noun in ("这根线", "这条线"):
            trial = data["trials"].get(groups[0]["board"], {})
            require(trial.get("status") == "single" and trial.get("matches") == 1,
                    "无法辨认这根线，请核对端点，或明确是否指全部连接。")
        kinds = {r[k] for r in groups[0]["rows"] for k in ("schematic", "copper")}
        for word, kind in (("断开", "split"), ("合并", "merge"), ("接通", "merge")):
            if word in body:
                require(kinds == {kind}, "描述的连接方向与两侧记录不符，请核对分裂或合并。")
    else:
        topic = "fields"
        findings = [x for x in data["items"] if x["kind"] == "field"]
        require(len(findings) == 1, "没有唯一的许可外器件，请按排查项逐个核实。")
        rows = findings[0]["rows"]
        refs = {r["ref"] for r in rows}
        require(len(refs) == 1 and any(r["field"] == "value" for r in rows),
                "缺少可唯一对应的器件值变化。")
        ref = next(iter(refs))
        require(noun == ref or noun == "器件" or
                (noun in ("电容", "电阻") and re.fullmatch({"电容":"C", "电阻":"R"}[noun] + r"\d+[A-Z]*", ref)),
                "所述器件与当前许可外改值不符，请核对位号。")
    if topic != "links":
        require(not any(w in body for w in ("断开", "合并", "接通")), "请明确连接对象。")
    return topic


def parse(text, report, data, boards):
    require(report and report["status"] == "review", "请先完成自主诊断，核对是否有待回答问题。")
    update, phrases = {}, []
    for i, raw in enumerate(clauses(text), 1):
        match = SUBJECT.match(raw)
        require(match, f"第 {i} 项缺少明确对象，请写连接、PCB 或许可外器件位号。")
        noun, body = match[0], raw[match.end():]
        topic = bind(noun, body, data, boards)
        require(topic in report["topics"], f"第 {i} 项不在当前追问范围内，请核对异常。")
        require(topic not in update, f"第 {i} 项重复或冲突，请每个对象只保留一个意图。")
        code = next((key for key, pattern in PATTERNS.items() if re.fullmatch(pattern, body)), None)
        require(code, f"第 {i} 项含义不明确。请说明应保持、有意修改或暂不确定。")
        phrases.append(MASK[topic] + body)
        update[topic] = code
    try:
        reply = predict(phrases)
    except Exception:
        raise Incomplete("离线模型不可用，请检查环境或改用下方选项。") from None
    require(reply == ",".join(LABEL[v] for v in update.values()),
            "模型理解与逐项核对不一致，整句未采用。请换种说法或选择按钮。")
    return update


def preview(update):
    return "  ·  ".join(dialog.SUBJECT[k] + " → " + dialog.options(k)[v][0] for k, v in update.items())
