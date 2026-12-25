"""Opt-in local series of verified multi-check summaries. Never a release verdict."""
import json
from datetime import datetime, timezone, timedelta

from .brief import DRC
from .environment import ROOT
from .native import c, fingerprint, require
from .repair import key
from .requirements import LABEL, PRIMARY


def snapshot(report, revision, drc):
    return dict(version=revision, states=[item["status"] for item in report["items"]],
                fields=sorted(fingerprint(key(row)) for row in report["outside"]),
                primary=report["primary"], drc=drc)


def series(data):
    base, revision = data["versions"]
    initial = snapshot(data["first"], base, data["drc"][1])
    current = snapshot(data["second"], revision, data["drc"][2])
    group = fingerprint(["review-v1", data["series"], initial])
    return group, initial, current


def folder_for(group, create):
    folder = ROOT
    c.refuse_link(folder)
    for name in ("reports", "history", group):
        folder /= name
        if create:
            folder.mkdir(exist_ok=True)
        elif not folder.exists():
            return None
        c.refuse_link(folder)
        require(folder.is_dir() and folder.resolve(strict=True) == folder, "履历目录异常")
    return folder


def read(group, initial, folder):
    chain = group
    rows = [initial]
    if folder is None:
        return rows, chain
    paths = sorted(folder.iterdir())
    require(len(paths) <= 500, "履历超出上限")
    for number, path in enumerate(paths, 1):
        c.refuse_link(path)
        require(path.name == f"{number:04}.json" and path.is_file() and
                path.stat().st_nlink == 1 and path.stat().st_size <= 2_000_000, "履历文件异常")
        record = json.loads(path.read_bytes())
        row = record["row"]
        chain = fingerprint([chain, number, row])
        require(record["hash"] == chain and len(row["states"]) == len(initial["states"])
                and all(s in ("matched", "violated", "not_verified") for s in row["states"])
                and row["primary"] in PRIMARY and row["drc"] in DRC
                and row["fields"] == sorted(set(row["fields"]))
                and not any(item["version"] == row["version"] for item in rows), "履历校验失败")
        rows.append(row)
    return rows, chain


def history(data, append=False):
    group, initial, current = series(data)
    folder = folder_for(group, append)
    rows, chain = read(group, initial, folder)
    position = next((i for i, row in enumerate(rows) if row["version"] == current["version"]), None)
    if position is not None:
        require(all(rows[position][k] == v for k, v in current.items()), "同版摘要冲突")
        note = f"当前对照为第 {position + 1} 版，已收录，未重复计数。"
    elif append:
        number = len(rows)
        require(number <= 500, "履历已满")
        current["time"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
        record = dict(row=current, hash=fingerprint([chain, number, current]))
        raw = json.dumps(record, ensure_ascii=False, sort_keys=True).encode()
        require(len(raw) <= 2_000_000, "摘要过大")
        with (folder / f"{number:04}.json").open("xb") as stream:
            stream.write(raw)
        rows.append(current)
        note = f"已加入第 {len(rows)} 版。"
    else:
        note = "当前修订版尚未加入。以下仅统计问题版和已收录版本。"
    return list(describe(data, rows, note))


def trend(values):
    if values[-1] == "not_verified":
        return "当前未验证"
    if len(values) == 1:
        return LABEL[values[0]]
    if values[-2] == "not_verified":
        return "前版缺证 · 当前" + LABEL[values[-1]]
    if values[-1] == "matched":
        return "本次恢复符合" if values[-2] == "violated" else "持续符合"
    streak = 0
    for value in reversed(values):
        if value != "violated":
            break
        streak += 1
    if streak > 1:
        return f"连续 {streak} 版不符"
    for value in reversed(values[:-1]):
        if value == "not_verified":
            return "曾缺证 · 本次不符"
        if value == "violated":
            return "复发"
    return "新增不符"


def describe(data, rows, note):
    yield f"工程履历  /  {len(rows)} 版　{note}"
    yield "按手动加入顺序，从问题版起算。历史摘要未重跑，不能证明版本血缘或替代当前验收。"
    yield "各版不符项数　" + " → ".join(str(r["states"].count("violated")) for r in rows)
    yield "各版未验证数　" + " → ".join(str(r["states"].count("not_verified")) for r in rows)
    yield "清单外字段数　" + " → ".join(str(len(r["fields"])) for r in rows)
    yield "末版要求追踪 · 同一要求复发不等于同一故障"
    for i, item in enumerate(data["first"]["items"]):
        values = [row["states"][i] for row in rows]
        yield f"{i+1}. {item['board']} / {item['source']}　{trend(values)}"
    names = {}
    for report in (data["first"], data["second"]):
        for row in report["outside"]:
            board, ref, pin, area, field = key(row)
            names[fingerprint(key(row))] = f"{board} / {ref}{'.'+pin if pin else ''} · {area} / {field}"
    yield "末版清单外字段 · 按板卡、位号、脚号、类别与字段追踪"
    known = [set(r["fields"]) for r in rows]
    for token in rows[-1]["fields"]:
        values = ["violated" if token in fields else "matched" for fields in known]
        yield names.get(token, "历史字段 " + token[:10]) + "　" + trend(values)
    yield "版本明细 · 时间为加入时间（北京时间）"
    for i, r in enumerate(rows, 1):
        yield (f"第 {i} 版　{r.get('time', '问题版')}　{r['version'][:10]}　"
               f"单项{PRIMARY[r['primary']]}　原理图 DRC {DRC[r['drc']]}　"
               f"符合 {r['states'].count('matched')}/{len(r['states'])}")
