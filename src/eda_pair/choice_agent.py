"""Source-bound, local tool plans for a previously selected passive branch."""
import re
from . import follow, spoken
from .native import Incomplete, require

TOOLS = ("锁定", "功耗", "复用", "性能", "解围", "评审", "澄清")


def bind(part):
    match = re.fullmatch(r"(?:不要动|别动|不能改动?|不能修改|锁定|保持)([RC][0-9]+[A-Z]*)(?:不变)?", part)
    if match:
        return "锁定", "锁定"+match[1]
    match = re.fullmatch(r"(?:让|把|保持)?(?:支路)?功耗(?:控制在)?(低于|小于|不超过)([0-9]+(?:\.[0-9]+)?)mW", part)
    if match:
        return "功耗", "功耗"+match[1]+match[2]+"mW"
    if re.fullmatch(r"(?:尽量|优先)(?:复用(?:已有|现有)?(?:BOM|物料)|不增加新物料)", part):
        return "复用", "优先复用BOM"
    if re.fullmatch(r"(?:性能优先|优先裕量|(?:找|选择|选出)裕量最大的方案)", part):
        return "性能", "性能优先"
    if part in ("如何解围", "诊断冲突", "帮我找出无解的原因", "试算解围方案"):
        return "解围", "如何解围"
    if re.fullmatch(r"(?:生成|整理|给我)(?:一份)?(?:设计)?评审报告", part):
        return "评审", "生成评审报告"
    raise Incomplete("有未支持的要求。请逐项写明位号、功耗条件或评审任务，不要填写执行命令。")


def plan(text, base, refs, turns):
    require(0 < len(text.strip()) <= 200 and not re.search(r"\d[ \t]+\d", text), "请核对文字及数字。")
    parts = re.split("[，,；;。]", text.strip().removesuffix("。"))
    require(1 <= len(parts) <= 6, "一次最多六项。")
    parts = [re.sub("[ \t]+", "", p.strip()) for p in parts]
    bound = [bind(part) for part in parts]
    names = [name for name, _ in bound]
    unique = [n for n in names if n != "锁定"]
    require(len(set(unique)) == len(unique) and not {"复用","性能"} <= set(names),
            "请去掉重复目标，复用与性能只能指定一个优先项。")
    grammar = 'root ::= ' + " | ".join('"'+n+'"' for n in TOOLS)
    system = ("<|im_start|>system\n按示例给输入分类，仅输出类别。<|im_end|>\n"
              "<|im_start|>user\n禁止修改C5 → 锁定\n别动R1 → 锁定\n功耗低于5mW → 功耗\n"
              "优先复用BOM → 复用\n优先裕量 → 性能\n诊断冲突 → 解围\n生成设计评审报告 → 评审\n"
              "其他 → 澄清\n")
    state = base
    for turn in turns:
        state, _ = follow.refine(state, refs, turn)
    ordered = sorted(bound, key=lambda row: {"解围":1, "评审":2}.get(row[0],0))
    for _, turn in ordered:
        state, _ = follow.refine(state, refs, turn)
    try:
        outputs = [spoken.generate(system+part+" →",
                                   grammar, 10) for part in parts]
    except Exception as exc:
        raise Incomplete("本机模型不可用或超时，计划未执行。请检查离线依赖。") from exc
    require(outputs == names, "模型计划与原句不一致，已停止。请拆分请求或用规则追问。")
    return dict(model=",".join(outputs), steps=tuple(turn for _,turn in ordered))
