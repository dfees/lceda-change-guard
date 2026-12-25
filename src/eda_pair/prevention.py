"""Derive optional next-round checks from an exact, locally verified series."""
from . import requirements as req, review_history as history
from .brief import drc_state
from .multi_closure import baseline
from .native import Incomplete, fingerprint, require
from .recheck import restore


def candidates(left, fields):
    """Only propose clauses whose objects exist in the verified original."""
    for board, side in left.items():
        for area, ref, name in side[3]:
            if area not in ("bom", "component") or ref not in side[2]:
                continue
            token = fingerprint([board, ref, "", area, name])
            if token in fields:
                kind = "BOM" if area == "bom" else "器件"
                yield (board, kind, ref), token, f"{kind} {ref} / {name}"
        for (ref, pin), net in side[4].items():
            for name in ("网络", "引脚属性"):
                token = fingerprint([board, ref, str(pin), "netlist", name])
                if token in fields:
                    endpoint = ref + "." + str(pin)
                    note = f"{endpoint} / {name}"
                    yield (board, "引脚", endpoint), token, note
                    if net:
                        yield (board, "网络", net), token, note


def recommend(plan, left, rows):
    known = {(p["board"], p["kind"], p["key"]) for p in plan}
    known.update((p["board"], "网络", n) for p in plan for n in p.get("nets", []))
    edits = {(p["board"], p["key"]) for p in plan if p["kind"] == "改值"}
    hits = {}
    for i, row in enumerate(rows, 1):
        for token in row["fields"]:
            hits.setdefault(token, set()).add(i)
    found, mapped = {}, set()
    for target, token, note in candidates(left, hits):
        board, kind, key = target
        mapped.add(token)
        if target in known or (kind in ("BOM", "器件") and (board, key) in edits):
            continue
        entry = found.setdefault(target, dict(versions=set(), reasons=set()))
        entry["versions"].update(hits[token])
        entry["reasons"].add(note)
    offers = []
    for target, evidence in found.items():
        board, kind, key = target
        clause = (board + "::" if len(left) > 1 else "") + f"保护{kind} {key}"
        try:
            parsed = req.compile_plan(clause, left)
        except (Incomplete, ValueError):
            continue
        if len(parsed) != 1 or (parsed[0]["board"], parsed[0]["kind"], parsed[0]["key"]) != target:
            continue
        versions = sorted(evidence["versions"])
        offers.append(dict(board=board, clause=clause, versions=versions,
                           reasons=sorted(evidence["reasons"])))
    offers.sort(key=lambda o: (-len(o["versions"]), -o["versions"][-1], o["clause"]))
    alerts = []
    for i, rule in enumerate(plan):
        states = [r["states"][i] for r in rows]
        count = states.count("violated")
        unknown = states.count("not_verified")
        if count or unknown:
            alerts.append(f"{rule['board']} / {rule['source']}　不符 {count} 版，缺证 {unknown} 版"
                          f"　·　{history.trend(states)}")
    return dict(offers=offers, alerts=alerts, total=len(rows), unmapped=len(hits.keys() - mapped))


def inspect(args, accepted):
    tag, before, after, text, token, rule = args
    report, models = restore(tag, before, after, rule)
    left = {k: req.side(models[0], board) for k, board in req.boards(models[0]).items()}
    plan = req.compile_plan(text, left)
    require(accepted["token"] == token == fingerprint([tag, text, plan, report["binding"]]),
            "原清单已变化")
    initial = history.snapshot(accepted, report["binding"][1]["manifestSha256"],
                               drc_state(report["drc"][1]))
    series = fingerprint([baseline(report, models[0]), rule, plan])
    group = fingerprint(["review-v1", series, initial])
    rows, chain = history.read(group, initial, history.folder_for(group, False))
    return dict(recommend(plan, left, rows), chain=chain, token=token), left, plan


def evaluate(args):
    result = req.run(*args)
    if not result.get("items"):
        return result, None
    try:
        return result, inspect(args, result)[0]
    except Exception:
        return result, None


def extend(text, left, plan, options, chosen):
    require(chosen and len(set(chosen)) == len(chosen) and
            all(type(i) is int and 0 <= i < len(options) for i in chosen), "请选择有效建议")
    clauses = [options[i]["clause"] for i in chosen]
    updated = text.rstrip() + "\n" + "\n".join(clauses)
    expected = plan + [req.compile_plan(clause, left)[0] for clause in clauses]
    require(req.compile_plan(updated, left) == expected and len(expected) == len(plan) + len(chosen),
            "新增条目无法唯一解析")
    return updated


def revalidate(args, accepted, shown, chosen):
    require(req.run(*args) == accepted, "取证已变化")
    current, left, plan = inspect(args, accepted)
    require(current == shown, "履历已变化")
    return extend(args[3], left, plan, current["offers"], chosen)
