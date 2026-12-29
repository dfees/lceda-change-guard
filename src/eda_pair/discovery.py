"""Identify comparable passive networks without selecting a component first."""
from . import design_goal as goal, goal_language
from .native import Incomplete, require


def groups(index, mode):
    links, nodes = index
    if mode == "parallel":
        pairs = {tuple(sorted(pins.values())) for ref, pins in links.items()
                 if goal.passive.RES.fullmatch(ref) and len(pins) == 2 and len(set(pins.values())) == 2}
        for a, b in sorted(pairs):
            if nodes[a] == nodes[b] and len(nodes[a]) <= 64:
                yield tuple(sorted(nodes[a]))
    else:
        for net in sorted(nodes):
            members = nodes[net]
            if len(members) != (3 if mode == "feedback" else 2):
                continue
            refs = sorted(k for k in members if goal.passive.RES.fullmatch(k) or goal.passive.CAP.fullmatch(k))
            if len(refs) == 2:
                yield tuple(refs)


def discover(pair, board, plan):
    require(pair[0][0] == pair[1][0], "板卡或图页身份不一致。")
    mode = plan["mode"]
    _, voltage, lo, hi, r, other = plan["values"]
    result = []
    indexes = [goal.passive.index(s) for s in pair]
    for refs in sorted(set(groups(indexes[1], mode))):
        if len(refs) < 2:
            continue
        try:
            data = goal.evaluate(pair, board, refs[0], mode, refs[1], voltage, lo, hi, r, other,
                                 indexes=indexes)
        except Incomplete:
            continue
        if "limit" in plan:
            from .branch_power import budget
            data["power"] = budget(pair[1], refs, plan)[1]
        result.append(dict(board=board, refs=refs, data=data))
    return result


def scan(args, selected, text):
    plan = goal_language.parse(text, None)
    report, models = goal.restore(*args)
    require(goal.identity(report) == goal.identity(selected) and not report["reviewGaps"]
            and not report["ambiguousTarget"], "历史记录变化或有缺口，请重新比较。")
    old, new = map(goal.boards, models)
    require(old.keys() == new.keys(), "两版板卡不一致。")
    found, pairs = [], {}
    for board in sorted(old):
        pair = [goal.side(m, b[board]) for m, b in zip(models, (old, new))]
        pairs[board] = pair
        found.extend(discover(pair, board, plan))
    for item in found:
        item["data"].update(run=report["run"], decision=report["decision"])
    return dict(plan=plan, found=found), pairs
