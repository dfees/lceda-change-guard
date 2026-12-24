"""Finite diagnostic answers. A statement of intent never changes permission."""
from .native import require

SUBJECT = {"version": "版本", "fields": "许可外字段", "pcb": "PCB", "links": "端点", "drc": "DRC"}

# prompt, priority tool, choice -> (button label, observation to verify)
TOPICS = {
    "version": ("选中的是正确的修订版吗？", "DRC", {
        "correct": ("版本正确", "目标值仍未达到，请在修订副本核对目标与 BOM。"),
        "replace": ("要换版本", "请返回主界面更换文件并重新采集，本次记录不能代表新版本。")}),
    "fields": ("许可外字段变化符合设计意图吗？", "影响", {
        "keep": ("应保持原值", "与许可外字段记录冲突，请逐项核对下列器件。"),
        "planned": ("有意修改", "原许可未覆盖这些字段，请单独评审。")}),
    "pcb": ("PCB 变化在预期内吗？", "PCB", {
        "keep": ("PCB 应不变", "与版图记录冲突，请按 PCB 对照逐项复查。"),
        "planned": ("预期内", "设计意图已记录，原理图许可不覆盖 PCB。")}),
    "links": ("原端点连接需要保持吗？", "连通", {
        "keep": ("端点必须保持", "与连接变化冲突，请核对网络端口及走线。"),
        "planned": ("有意改变", "连接变化仍须独立复核，请核实受影响端点。")}),
    "drc": ("原理图违规在改版前已存在吗？", "DRC", {
        "old": ("之前已有", "请对照两版逐条诊断，不能仅凭状态认定同一违规。"),
        "new": ("疑似新增", "请比对两版原生诊断位置及规则，核对新增项。")}),
}
UNSURE = ("暂不确定", "仍需核实，请补充设计依据后再判断。")


def offered(data, steps):
    items = data["items"]
    kinds = {x["kind"] for x in items}
    states = {x["tool"]: x["state"] for x in steps}
    return [key for key, active in (
        ("links", states.get("连通") == "changed"),
        ("fields", "field" in kinds),
        ("version", "target" in kinds),
        ("pcb", states.get("PCB") == "changed"),
        ("drc", states.get("DRC") == "alert"),
    ) if active]


def options(topic):
    return dict(TOPICS[topic][2], unsure=UNSURE)


def validate(answers):
    require(type(answers) is dict and all(type(k) is str and k in TOPICS and
            type(v) is str and v in options(k) for k, v in answers.items()), "回答无效")


def describe(topic, code):
    name, note = options(topic)[code]
    return name + " · " + note
