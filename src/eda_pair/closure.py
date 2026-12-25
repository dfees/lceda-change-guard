"""Run one new schematic comparison against the original baseline and permission."""
from .brief import DRC, drc_state
from .native import fingerprint, local_project, require
from .recheck import restore
from .repair import compare


def independent(paths):
    for i, path in enumerate(paths):
        for other in paths[:i]:
            require(not path.samefile(other) and not path.parent.is_relative_to(other.parent)
                    and not other.parent.is_relative_to(path.parent), "三版工程必须使用独立目录。")


def identity(report):
    return fingerprint({k: v for k, v in report.items() if not k.startswith("_") and k != "origin"})


def examine(args, selected, capture=None):
    before, problem, revision, old_tag, tag = args
    paths = [local_project(p) for p in (before, problem, revision)]
    independent(paths)
    rule = selected["permission"]

    def original():
        report, _ = restore(old_tag, before, problem, rule)
        require(report["decision"] == "blocked" and identity(report) == identity(selected),
                "问题版证据已变化，请重新核对。")
        return report

    first = original()
    if capture is not None:
        values = (before, revision, rule["ref"], rule["before"], rule["after"], rule.get("board", ""))
        fresh = capture(values)
        require(fresh.get("origin") == "native_current" and fresh.get("decision") in ("allowed", "blocked")
                and fresh.get("permission") == rule and fresh.get("writeback") is False,
                "新采集未验证，不能沿用旧记录。")
        tag = fresh["run"]
        first = original()
    second, _ = restore(tag, before, revision, rule)
    if capture is not None:
        require(identity(second) == identity(fresh), "新采集结果与复核不一致。")
    result = compare(first, second)
    result["records"] = [identity(first), identity(second)]
    result["targetReached"] = second.get("scopedTargetMatched") is True
    return result


def conclusion(result):
    states = [drc_state(group) for group in result["drc"]]
    if result["status"] != "allowed" or not result["targetReached"]:
        return "尚未闭环 · 先核查修订版的许可目标与越界项"
    if len(states) != 3 or "unknown" in states:
        return "许可通过 · DRC 证据不足，闭环未验证"
    if states[-1] != "pass":
        return "许可通过 · 修订版 DRC 仍需处理"
    return "原理图范围已闭环 · 修订版许可及原生 DRC 均通过"


def overview(result, fresh):
    yield conclusion(result)
    yield ("问题版沿用历史记录，基线与修订版已重新采集。" if fresh else "两份历史记录复核，未重跑 DRC。")
    yield "原理图 DRC　" + "　→　".join(
        name + " " + DRC[drc_state(group)] for name, group in
        zip(("原版", "问题版", "修订版"), result["drc"]))
    yield "按板卡、位号、引脚及字段追踪。整板、PCB 与实物导通未验证。"
