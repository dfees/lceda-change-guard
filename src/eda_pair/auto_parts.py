"""Compare replacement scopes within one revalidated passive branch."""
from itertools import combinations
from . import discovery, recommend
from .native import require
from .decisions import Decisions
from .conflict import Trace

LABEL = {"single": "仅单件", "prefer": "先单件，无解再试双件", "joint": "仅双件"}


def select(snapshot, refs, plan):
    mode, strategy = plan["mode"], plan["strategy"]
    require(2 <= len(refs) <= 6, "自动择件仅支持 2 至 6 个元件，请到设计目标指定试算对象。")
    decisions = Decisions(snapshot)
    reuse = decisions.index if plan.get("reuse") else None
    measure = power = None
    if "limit" in plan:
        from .branch_power import budget
        measure, power = budget(snapshot, refs, plan)
    locked = plan.get("locked", ())
    require(set(locked) <= set(refs), "存在支路外的锁定位号。")
    eligible = [k for k in refs if k not in locked]
    trace = Trace()
    steps = []
    for joint in ([False, True] if strategy == "prefer" else [strategy == "joint"]):
        tested = count = over = 0
        top = []
        for targets in combinations(eligible, 2 if joint else 1):
            ref = targets[0]
            partner = targets[1] if joint else "" if mode == "parallel" else next(k for k in refs if k != ref)
            row = recommend.search(snapshot, ref, mode, partner, *plan["values"][1:], joint=joint, ranked=True,
                                   reuse=reuse, measure=measure, consider=decisions.consider, trace=trace)
            over += row["over"]
            count += row["count"]
            tested += row["tested"]
            # The global first five must be in the first five of their respective groups.
            top.extend(((score[:-1], targets, score[-1]), item) for score, item in row["ranking"])
        top.sort(key=lambda row: row[0])
        steps.append(("双件" if joint else "单件") + f"命中 {count}/{tested}"
                     + (f"（目标范围内另有 {over} 组超功耗）" if power else ""))
        if count:
            break
    return dict(auto=True, conflict=None if count else trace.explain(plan, len(eligible)), locked=locked, decisions=decisions.result(), power=power, reuse=reuse is not None, source="本机规则 · " + LABEL[strategy], steps=steps,
                targets=refs, joint=joint, count=count, tested=tested, best=[item for _, item in top[:5]])


def run(args, report, text, previous, choice, turns=()):
    current, pairs = discovery.scan(args, report, text)
    require(previous == current and choice in current["found"], "取证或支路变化，请重新识别。")
    data = choice["data"]
    from . import follow
    plan, title = current["plan"], ""
    explore = False
    for turn in turns:
        plan, title = follow.refine(plan, choice["refs"], turn)
        if title != "review":
            explore = title == "relief"
    result = select(pairs[choice["board"]][1], choice["refs"], plan)
    if data.get("worst", data)["matched"] and (not result["power"] or result["power"]["within"]):
        result["conflict"] = None
    output = dict(data, recommendations=result)
    if turns:
        result["turns"] = len(turns)
        if explore and result["conflict"]:
            from .relief import explore as simulate
            result["relief"] = simulate(pairs[choice["board"]][1], choice["refs"], plan, result)
        if title == "review":
            result["review"] = True
        elif title == "relief":
            if not result["conflict"]:
                result["answer"] = "当前参数达标或已有可行替代方案，未放宽任何条件。"
        elif title:
            result["answer"] = follow.answer(output, title)
        if result["power"]:
            output["power"] = result["power"]
    return output
