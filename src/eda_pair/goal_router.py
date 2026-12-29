"""Bounded tools only. The local model cannot supply operands or permissions."""
from . import goal_language, recommend
from .native import require

LABELS = {"parallel": "放电", "lowpass": "低通", "divider": "分压", "feedback": "反馈"}


def consult(text, ref):
    from .spoken import generate
    plan = goal_language.parse(text, ref)
    prompt = ("<|im_start|>system\n给电路目标分类。放电时间常数选放电，截止频率选低通，"
              "电阻分压选分压，反馈输出选反馈。只输出类别。<|im_end|>\n"
              "<|im_start|>user\n" + text + "<|im_end|>\n<|im_start|>assistant\n")
    answer = generate(prompt, 'root ::= "放电" | "低通" | "分压" | "反馈"', 8)
    require(answer == LABELS[plan["mode"]], "模型与可核对的目标不一致，请检查句子或改用规则解析。")
    return dict(plan, model=answer)


def optimize(snapshot, inputs, plan):
    ref, mode, *values = inputs
    require(plan["mode"] == mode and tuple(values) == plan["values"]
            and plan["strategy"] in goal_language.STRATEGY, "计划和计算参数不一致。")
    strategy = plan["strategy"]
    steps = []
    def search(joint):
        result = recommend.search(snapshot, *inputs, joint=joint)
        steps.append(("双件" if joint else "单件") + f" {result['count']}/{result['tested']}")
        return result
    result = search(strategy == "joint")
    if strategy == "prefer" and not result["count"]:
        if values[0]:
            result = search(True)
        else:
            steps.append("未指定第二位号，未扩大搜索")
    result["steps"] = steps
    result["source"] = "本机 Qwen 分类 + 规则核对" if plan.get("model") else "本机规则解析"
    return result
