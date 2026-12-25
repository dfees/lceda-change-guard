"""Bound read-only review. Only aggregate facts reach the handoff page."""
from html import escape
from uuid import uuid4

from . import brief, crosscheck, dialog, dossier, local_report
from .environment import ROOT
from .module_risk import LEVELS
from .native import c, require


def risk_line(risks):
    require(risks and all(r["level"] in LEVELS for r in risks), "风险等级缺失")
    return "    ".join(f"{key} {title} {sum(r['level'] == key for r in risks)}"
                       for key, title in LEVELS.items())


def outline(cross, risks):
    s = brief.summary(cross)
    return [
        brief.VERDICT[s["decision"]] + "    /    原理图",
        brief.advice(s),
        f"原生 DRC    {brief.DRC[s['before']]} → {brief.DRC[s['after']]}    ·    越界 {s['outside']} / {s['fields']} 条",
        "排查优先级    /    按板卡与位号计数",
        risk_line(risks),
        brief.finding(s),
        "历史取证复核，未重跑 DRC，未写入工程。整板与实际导通未验证。",
    ]


def actions(diagnosis, answers):
    dialog.validate(answers)
    lines = ["许可目标    " + diagnosis["target"]]
    for key, value in answers.items():
        lines.append(dialog.SUBJECT[key] + "    " + dialog.describe(key, value))
    if not answers:
        lines.append("尚无补充意图。")
    lines.append("补充意图不改变许可。以下建议须由工程师复核。")
    for i, item in enumerate(diagnosis["items"], 1):
        lines.extend([f"{i:02}    {item['board']}    /    {item['title']}", *item["facts"],
                      "影响    " + item["impact"], "建议    " + item["action"],
                      "复验    " + item["verify"]])
    return lines


def section(lines):
    return '<section><h2>设计意图与排查顺序</h2>' + "".join(
        "<p>" + escape(line) + "</p>" for line in lines) + "</section>"


def prepare(args, binding, answers, stamp):
    cross = crosscheck.check(*args, explain=True)
    require(binding and cross["binding"] == binding, "取证已变化")
    detail = dossier.build(*args)
    report = cross["report"]
    require(detail["report"] == report and brief.summary(cross)["decision"] == report["decision"],
            "报告结论不一致")
    risks = detail["risks"]
    require({(r["board"], r["ref"]) for r in risks} ==
            {(r["board"], r["ref"]) for r in report["changes"]}, "风险范围不完整")
    lines = outline(cross, risks)
    extra = actions(cross["diagnosis"], answers)
    safe = brief.render(cross).replace("<footer>", "<h2>03　排查优先级 · 按板卡与位号计数</h2><p>"
                                      + escape(risk_line(risks)) + "</p><footer>", 1)
    local = local_report.render(detail, stamp)
    require("</header>" in local and "<footer>" in safe, "报告模板异常")
    local = local.replace("</header>", "</header>" + section([*lines[3:6], *extra]), 1)
    return {"brief": ("\n\n".join(lines), safe),
            "local": ("\n\n".join(lines + extra), local)}


def save(mode, preview, refreshed):
    require(mode in ("brief", "local") and preview == refreshed, "预览已失效")
    text = refreshed[mode][1]
    if mode == "brief":
        return brief.save(text)
    folder = ROOT
    c.refuse_link(folder)
    for part in ("reports", "private"):
        folder = folder / part
        folder.mkdir(exist_ok=True)
        c.refuse_link(folder)
        require(folder.resolve(strict=True) == folder, "目录异常")
    path = folder / ("private-" + uuid4().hex[:12] + ".html")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
    return path
