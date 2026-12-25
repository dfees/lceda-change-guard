"""Compare two verified runs against one immutable, reviewed requirements list."""
from . import requirements as req
from .brief import DRC, drc_state
from .closure import identity, independent
from .native import fingerprint, local_project, require
from .recheck import restore
from .repair import key

STATES = {"resolved": "已解决", "remaining": "仍不符", "new": "新增不符",
          "stable": "持续符合", "unknown": "未验证", "confirmed": "本次确认符合"}


def transition(a, b):
    if b == "not_verified":
        return "unknown"
    if a == "not_verified":
        return "confirmed" if b == "matched" else "unknown"
    if b == "matched":
        return "resolved" if a == "violated" else "stable"
    return "new" if a == "matched" else "remaining"


def compare(first, second, plan):
    for result in (first, second):
        require(result.get("items") and len(result["items"]) == len(plan) and
                result["scope"] == "schematic_exported_fields" and result["writeback"] is False
                and result["wholeBoard"] == "not_verified", "缺少多项证据")
        for item, rule in zip(result["items"], plan):
            require(all(item[k] == v for k, v in rule.items()) and
                    item["status"] in ("matched", "violated", "not_verified"), "清单内容不一致")
    states = [transition(a["status"], b["status"]) for a, b in zip(first["items"], second["items"])]
    def outside(result):
        rows = {key(r): r for r in result["outside"]}
        require(len(rows) == len(result["outside"]), "清单外字段不唯一")
        return rows
    a, b = outside(first), outside(second)
    for k in a.keys() & b.keys():
        require(fingerprint(a[k]["before"]) == fingerprint(b[k]["before"]), "字段基线不一致")
    changes = [(k, "remaining" if k in a and k in b else "new" if k in b else "resolved")
               for k in sorted(a.keys() | b.keys())]
    checks = [first["drc"][0], first["drc"][1], second["drc"][1]]
    drc = [drc_state(group) for group in checks]
    complete = (second["status"] == "matched" and not b and second["primary"] == "allowed"
                and all(r["status"] == "matched" for r in second["items"])
                and drc[-1] == "pass" and "unknown" not in drc and drc_state(second["drc"][0]) != "unknown")
    return dict(first=first, second=second, states=states, changes=changes, drc=drc,
                complete=complete, runs=[first["run"], second["run"]])


def baseline(report, model):
    # Each isolated open has its own project UUID, checked inside restore.
    binding = report["binding"][0]
    identities = {k: req.side(model, v)[0] for k, v in req.boards(model).items()}
    require(identities and binding["manifestSha256"] and binding["selectedPathSha256"], "缺少原版身份")
    return fingerprint([binding["manifestSha256"], binding["selectedPathSha256"], identities])


def follow(args, selected, capture, text, accepted):
    before, problem, revision, old_tag, tag = args
    independent([local_project(p) for p in (before, problem, revision)])
    rule = selected["permission"]
    def original():
        report, models = restore(old_tag, before, problem, rule)
        require(identity(report) == identity(selected), "问题版记录已变")
        return baseline(report, models[0])
    initial = original()
    previous = req.run(old_tag, before, problem, text, accepted["token"], rule)
    require(previous == accepted and previous.get("items"), "请重新核对问题版清单")
    if capture is not None:
        fresh = capture((before, revision, rule["ref"], rule["before"], rule["after"], rule.get("board", "")))
        require(fresh.get("origin") == "native_current" and fresh.get("writeback") is False
                and fresh.get("permission") == rule, "未取得独立采集")
        tag = fresh["run"]
    require(tag != old_tag, "需独立记录")
    second, models = restore(tag, before, revision, rule)
    if capture is not None:
        require(identity(fresh) == identity(second), "采集已变化")
    require(initial == baseline(second, models[0]), "原版不一致")
    preview = req.run(tag, before, revision, text, requested=rule)
    require(preview.get("token") and preview["status"] == "preview", "修订版无法复核")
    revised = req.run(tag, before, revision, text, preview["token"], rule)
    original()
    final, _ = restore(tag, before, revision, rule)
    require(identity(final) == identity(second), "修订版取证已改变")
    result = compare(previous, revised, preview["plan"])
    result["series"] = fingerprint([initial, rule, preview["plan"]])
    result["versions"] = [report["binding"][1]["manifestSha256"] for report in (selected, second)]
    result["records"] = [identity(selected), identity(second)]
    return result


def lines(data, fresh):
    first, second = data["first"], data["second"]
    yield "原理图清单已闭环" if data["complete"] else "未闭环 · 请核对不符项、缺证、单项许可和 DRC"
    yield ("问题版使用历史证据，原版与修订版重新采集。" if fresh else "两份历史记录复核，未重新采集。")
    yield "修订版清单 " + req.LABEL[second["status"]] + "　原单项许可 " + req.PRIMARY[second["primary"]]
    yield "原理图 DRC　" + " → ".join(x + " " + DRC[y] for x, y in
                                   zip(("原版", "问题版", "修订版"), data["drc"]))
    yield "原理图导出字段与单项许可分别判定。PCB、整板、实物未验证。未写回。"
    yield "问题版 → 修订版　" + "　".join(f"{v} {data['states'].count(k)}" for k, v in STATES.items()
                                        if k in data["states"])
    for i, (a, b, state) in enumerate(zip(first["items"], second["items"], data["states"]), 1):
        yield f"{i}. {a['board']} / {a['source']}　{req.LABEL[a['status']]} → {req.LABEL[b['status']]}　·　{STATES[state]}"
    yield "清单外字段变化（不再越界不代表逐字恢复）"
    if not data["changes"]:
        yield "未见清单外字段变化"
    for (board, ref, pin, area, field), state in data["changes"]:
        yield f"{board} / {ref}{'.'+pin if pin else ''} · {area} / {field}　{STATES[state]}"
    for title, report in (("问题版", first), ("修订版", second)):
        yield title + "明细　" + report["run"]
        yield from req.describe(report)
