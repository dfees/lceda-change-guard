"""One bounded observation/action cycle; only status codes enter the second prompt."""
from . import choice_agent, spoken, auto_parts
from .native import Incomplete, require

ASK = ("帮我分析一下，给出建议", "帮我分析一下", "给出建议", "给我建议", "自主分析", "给出优化建议")
ACTIONS = {"达标": ("保留", ("生成评审报告",)),
           "有解": ("比较", ("生成评审报告",)),
           "无解": ("解围", ("如何解围", "生成评审报告"))}


def observe(data):
    result = data["recommendations"]
    if data.get("worst", data)["matched"] and (not result["power"] or result["power"]["within"]):
        return "达标"
    if result["count"] and result["best"]:
        return "有解"
    require(result["conflict"] and not result["count"], "试算证据不足，未作自主建议。")
    return "无解"


def decide(status):
    observation = {"达标":"原参数达标", "有解":"有替代方案可选", "无解":"约束冲突无解"}[status]
    prompt = ("<|im_start|>system\n按试算状态选择下一步，只输出工具名。<|im_end|>\n"
              "<|im_start|>user\n原参数达标 → 保留\n有替代方案可选 → 比较\n约束冲突无解 → 解围\n未知 → 澄清\n"
              + observation + " →")
    try:
        action = spoken.generate(prompt, 'root ::= "保留" | "比较" | "解围" | "澄清"', 10)
    except Exception as exc:
        raise Incomplete("本机模型决策失败，未应用计划。") from exc
    require(action == ACTIONS[status][0], "模型与试算状态不一致，已停止。")
    return action


def dispatch(request, args, report, text, result, choice, turns):
    line = request.strip().removesuffix("。")
    suffix = next((q for q in ASK if line == q or line.endswith(("，"+q, "；"+q, ","+q))), None)
    if not suffix:
        return choice_agent.plan(request, result["plan"], choice["refs"], turns)
    route = dict(model="", steps=())
    if line != suffix:
        prefix = line[:-len(suffix)-1]
        route = choice_agent.plan(prefix, result["plan"], choice["refs"], turns)
        require(not {"如何解围","生成评审报告"}.intersection(route["steps"]), "自主分析前仅接受限制和偏好。")
    data = auto_parts.run(args, report, text, result, choice, turns+route["steps"])
    status = observe(data)
    route["status"] = status
    action = decide(status)
    route["model"] = (route["model"]+" → " if route["model"] else "")+"重算"+status+" → "+action
    route["steps"] += ACTIONS[status][1]
    return route
