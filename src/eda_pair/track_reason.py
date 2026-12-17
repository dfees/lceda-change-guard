"""Bounded in-memory tests on already verified copper. No EDA mutation."""
from itertools import combinations
from .copper_guard import geo, VERIFIED
from .native import require

MAX_SHAPES = 180
MAX_TRIALS = 6


def groups(shapes, pads):
    """Return canonical sets of pad endpoints using the audited contact predicate."""
    links = {k: [] for k in shapes}
    for a, b in combinations(shapes.values(), 2):
        hit = geo.contact(a, b)
        require(hit is not None, "接触处于容差边界")
        if hit:
            links[a.id].append(b.id)
            links[b.id].append(a.id)
    seen, result = set(), []
    for pin in pads:
        if pin in seen:
            continue
        pending, group = [pin], []
        while pending:
            key = pending.pop()
            if key in seen:
                continue
            seen.add(key)
            pending.extend(links[key])
            if key in pads:
                group.append(pads[key]["pin"])
        result.append(tuple(sorted(group)))
    return sorted(result)


def test_tracks(left, right):
    a, pads = left
    b, others = right
    require(0 < max(len(a), len(b)) <= MAX_SHAPES, "图元数量超过单段推演范围")
    require(pads and {k:v["pin"] for k,v in pads.items()} ==
            {k:v["pin"] for k,v in others.items()}, "两版焊盘身份无法对应")
    changed = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
    require(0 < len(changed) <= MAX_TRIALS, "走线变化数量超出单段推演范围")
    require(all(obj.kind == "track" for k in changed for obj in (a.get(k), b.get(k)) if obj),
            "同时存在焊盘或过孔几何变化")
    baseline = groups(a, pads)
    require(baseline != groups(b, others), "焊盘连通分区未变")
    matches = []
    for key in changed:
        trial = b.copy()
        if key in a:
            trial[key] = a[key]
        else:
            del trial[key]
        if groups(trial, others) == baseline:
            matches.append(key)
    if len(matches) != 1:
        return dict(status="ambiguous" if matches else "insufficient", trials=len(changed),
                    matches=len(matches))
    key = matches[0]
    return dict(status="single", trials=len(changed), matches=1,
                before=a[key].facts() if key in a else None,
                after=b[key].facts() if key in b else None)


def trial(board, sides, delta):
    if not board["copper"] or delta.get("status") != VERIFIED:
        return dict(status="not_verified")
    if not any(r["copper"] in ("split", "merge") for r in board["rows"]):
        return dict(status="not_needed")
    try:
        require(not delta["padsAdded"] and not delta["padsRemoved"], "焊盘集合变化")
        inputs = []
        for role in ("before", "after"):
            data = sides[role]["boards"][board["board"]]
            inputs.append(geo.normalized(data["geometry"], data["snapshot"]))
        return test_tracks(*inputs)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, ArithmeticError):
        return dict(status="not_verified")
