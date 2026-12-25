"""Constrained Chinese requirements over read-only, independently restored evidence."""
import re
from .checklist import amount, component, endpoints, parse, side
from .effects import RAIL, GROUND
from .module_risk import signal
from .native import Incomplete, fingerprint, require
from .review import boards


def compile_plan(text, left):
    require(isinstance(text, str) and len(text) <= 3000, "输入过长。")
    clauses = [s.strip() for s in re.split(r"[\n,，;；。]", text) if s.strip()]
    require(1 <= len(clauses) <= 20, "请输入 1 至 20 条要求。")
    items, seen = [], set()
    for i, raw in enumerate(clauses, 1):
        err = f"第 {i} 条："
        require(len(raw) <= 180 and raw.isprintable(), err + "格式异常。")
        if "::" in raw:
            board, line = map(str.strip, raw.split("::", 1))
            require(board in left, err + "板名不存在。")
        else:
            require(len(left) == 1, err + "请为每条要求加 完整板名:: 前缀。")
            board, = left
            line = raw
        base = left[board]
        rule = dict(board=board, source=raw)
        change = re.fullmatch(r"(?:请\s*)?(?:将|把)?\s*([RC]\d+[A-Z]*)\s*(?:从\s*(.+?)\s*)?(?:修改为|改为|改成|改到|调整为)\s*(.+)", line)
        bom = re.fullmatch(r"(?:保护|冻结)\s*BOM\s*([A-Z]{1,12}\d+[A-Z]*)", line)
        if bom:
            ref = bom[1]
            require(ref in base[2] and ref in base[1], err + "原版 BOM 中找不到该位号。")
            rule.update(kind="BOM", key=ref)
        elif change:
            ref, old, new = change.groups()
            part = base[1].get(ref, {})
            value = part.get("value")
            require(value and base[2].get(ref, {}).get("Value") == value, err + "改前位号或 BOM 无法核实。")
            require(amount(ref, old or value) != amount(ref, new), err + "前后数值相同。")
            rule.update(kind="改值", key=ref, old=old or value, new=new,
                        fromBaseline=old is None, baseline=value)
        elif re.fullmatch(r"(?:禁止修改|保护)\s*SWD\s*接口|保持\s*SWD\s*接口不变", line):
            nets = sorted(n for n in base[5] if (signal(n) or ("",))[0] == "swd")
            require(len(nets) == 2 and len({signal(n)[1] for n in nets}) == 1
                    and {signal(n)[2] for n in nets} == {"SWCLK","SWDIO"},
                    err + "SWD 时钟和数据网无法唯一配对，请逐条指定网络。")
            rule.update(kind="网络组", key="SWD", nets=nets)
        elif re.fullmatch(r"保持(?:所有)?电源网络(?:和其他器件)?不变|(?:禁止修改|保护)(?:所有)?电源网络", line):
            nets = sorted(n for n in base[5] if GROUND.fullmatch(n) or RAIL.fullmatch(n))
            require(any(RAIL.fullmatch(n) for n in nets), err + "未识别电源网，请指定网名。")
            rule.update(kind="网络组", key="电源及地候选", nets=nets)
        elif line in ("保持其他器件不变","其他器件不变","其余不变","其他不变"):
            rule.update(kind="范围", key="清单外不变")
        else:
            line = re.sub(r"^禁止修改\s*", "保护", line)
            line = re.sub(r"^保持(网络|器件|引脚)\s*(.+?)\s*不变$", r"保护\1 \2", line)
            require(line.startswith("保护"), err + "无法解析，请明确位号、网络或引脚。")
            try:
                entry, = parse(line, [board])
            except (Incomplete, ValueError):
                raise Incomplete(err + "无法识别保护要求。")
            rule.update(entry)
            if rule["kind"] == "网络":
                require(rule["key"] in base[5], err + "找不到该网络，请提供准确网名。")
            elif rule["kind"] == "引脚":
                require(tuple(rule["key"].split(".")) in base[4], err + "找不到该引脚。")
            else:
                require(rule["key"] in base[1], err + "找不到该器件。")
        token = board, "器件" if rule["kind"] == "改值" else rule["kind"], rule["key"]
        if rule["kind"] in ("BOM", "改值"):
            require(not any(v["board"] == board and v["key"] == rule["key"] and
                            {v["kind"], rule["kind"]} == {"BOM", "改值"} for v in items),
                    err + "同一位号不能既改值又冻结 BOM。")
        require(token not in seen, err + "目标重复或与其他要求冲突。")
        seen.add(token)
        items.append(rule)
    return items


def frozen_bom(ref, pair):
    a, b = pair
    require(all(ref in side[1] and ref in side[2] and side[2][ref].get("Value") and
                side[2][ref]["Value"] == side[1][ref]["value"] for side in pair),
            "两版 BOM 收录或器件值无法核实。")
    require(all(a[1][ref][k] and a[1][ref][k] == b[1][ref][k] for k in ("id", "uniqueId")),
            "器件身份变化，BOM 无法唯一对应。")
    x, y = [s[2][ref] for s in pair]
    fields = sorted(k for k in (x.keys() | y.keys()) - {"No.", "Quantity", "Designator"}
                    if k not in x or k not in y or fingerprint(x[k]) != fingerprint(y[k]))
    return dict(before=x["Value"], after=y["Value"], fields=fields,
                status="violated" if fields else "matched")


def assess(plan, pairs, derived):
    """Match exported facts only. Never reinterpret the source-level verdict."""
    from .policy import changed_fields
    targets, results = {}, []
    for r in plan:
        pair = pairs[r["board"]]
        kind, key = r["kind"], r["key"]
        try:
            if kind == "BOM":
                facts = frozen_bom(key, pair)
            elif kind == "网络组":
                checks = [endpoints(dict(kind="网络", key=n), pair) for n in r["nets"]]
                bad = [v for v in checks if v["status"] != "matched"]
                facts = dict(status="violated" if bad else "matched", differences=bad)
            elif kind == "范围":
                facts = dict(status="matched")
            elif kind in ("网络", "引脚"):
                facts = endpoints(r, pair)
            else:
                facts = component(r, pair)
                if kind == "改值" and facts["status"] == "matched":
                    targets[r["board"], key] = pair
        except Incomplete as exc:
            facts = dict(status="not_verified", reason=str(exc))
        results.append(dict(r, **facts))

    outside, linked = [], []
    for name, pair in sorted(pairs.items()):
        for row in changed_fields(pair[0][:4], pair[1][:4], "", False, True, []):
            ref = row["ref"]
            field = row["area"], row["field"]
            if (name, ref) in targets:
                if field in (("component","value"), ("bom","Value")):
                    continue
                if (field == ("bom","Comment") and
                        all(s[2][ref].get("Comment") == s[2][ref]["Value"] for s in pair)
                        and derived(name, ref)):
                    linked.append(dict(board=name, ref=ref))
                    continue
            outside.append(dict(row, board=name))
    for item in results:
        if item["kind"] == "范围" and any(o["board"] == item["board"] for o in outside):
            item["status"] = "violated"
    counts = {k: sum(v["status"] == k for v in results) for k in ("matched","violated","not_verified")}
    status = "violated" if outside or counts["violated"] else "not_verified" if counts["not_verified"] else "matched"
    return dict(status=status, items=results, outside=outside, derived=linked, counts=counts)


def run(tag, before, after, text, token=None, requested=None):
    from .native import local_project, native_files
    from .recheck import restore
    from .review import value_proof
    base = dict(run=tag, writeback=False, wholeBoard="not_verified", nativeRerun=False,
                scope="schematic_exported_fields", status="not_verified")
    try:
        report, models = restore(tag, before, after, requested)
        base.update(primary=report["decision"], drc=report["drc"])
        require(not report["reviewGaps"] and not report["ambiguousTarget"], "原取证有缺口，请补齐后重新比较。")
        a, b = map(boards, models)
        require(a.keys() == b.keys(), "板卡集合不一致。")
        pairs = {k: (side(models[0], a[k]), side(models[1], b[k])) for k in sorted(a)}
        require(all(x[0] == y[0] for x,y in pairs.values()), "板卡或图页身份不一致。")
        plan = compile_plan(text, {k:v[0] for k,v in pairs.items()})
        stamp = fingerprint([tag, text, plan, report["binding"]])
        if token is None:
            return dict(base, status="preview", plan=plan, token=stamp)
        require(token == stamp, "输入或证据已变化，请重新预览。")
        paths = [local_project(p) for p in (before,after)]
        manifests = [native_files(p) for p in paths]
        def derived(name, ref):
            proof = [value_proof(p, m, s[1][ref], s[3]["component",ref,"page"], s[2][ref])
                     for p,m,s in zip(paths, manifests, pairs[name])]
            return (proof[0]["deviceDigest"] == proof[1]["deviceDigest"] and
                    not any(v["independentComment"] for v in proof))
        result = assess(plan, pairs, derived)
        require(all(fingerprint(m) == r["manifestSha256"] and native_files(p) == m
                    for p,m,r in zip(paths,manifests,report["binding"])), "复核期间文件已变化。")
        return dict(base, **result, token=stamp)
    except Incomplete as e:
        return dict(base, reason=str(e))
    except Exception:
        return dict(base, reason="无法核实原始记录或输入，未执行完整验收。")



LABEL = {"matched":"符合", "violated":"不符", "not_verified":"未验证","preview":"预览"}
PRIMARY = {"allowed":"通过", "blocked":"拦截", "not_verified":"未验证"}


def describe(data):
    yield "多项需求 · " + LABEL[data["status"]] + "　原单项判定 · " + PRIMARY[data["primary"]]
    yield "只读复核原理图导出字段。原始图文、PCB 和整板不在此范围。未重跑 DRC，不签发许可。"
    if data.get("reason"):
        yield data["reason"]
        return
    yield "默认核对所有板卡清单外字段。网络组仅覆盖列出的网名，别名请另行补充。"
    if "counts" in data:
        c = data["counts"]
        yield f"符合 {c['matched']}/{len(data['items'])} 条 · 不符 {c['violated']} · 未验证 {c['not_verified']} · 清单外 {len(data['outside'])} 字段"
        if data["outside"]:
            first=data["outside"][0]
            yield f"建议先查 {first['board']} / {first['ref']} 的 {first['field']}。清单外变动需单独核对，不能仅按完成率放行。"
        elif data["primary"]=="blocked":
            yield "原单项检查仍拦截，请回到差异明细核对原始许可及未覆盖的源记录。"
        for item in data["items"]:
            if item["status"]=="violated" and item["kind"]=="改值":
                yield f"请核对 {item['board']} / {item['key']}：要求 {item['old']} → {item['new']}，实际 {item['before']} → {item['after']}。"
            if item["status"]=="violated" and item["kind"] in ("引脚","网络","网络组"):
                yield f"{item['key']} 的保护条件未满足，请核对同网成员、网络名称和引脚身份。"
    for i,r in enumerate(data.get("plan",data.get("items",[])),1):
        title = f"{i}. {r['board']} / {r['kind']} {r['key']}"
        if "new" in r:
            title += f"　{r['old']} → {r['new']}" + ("（旧值取自基线）" if r["fromBaseline"] else "")
        if "nets" in r:
            title += "　" + "、".join(r["nets"])
        yield title + ("　·　"+LABEL[r["status"]] if "status" in r else "")
        if "before" in r:
            yield f"    实际 {r['before']} → {r['after']}"
        if r.get("reason"):
            yield "    " + r["reason"]
        for item in r.get("differences",[r]):
            for k,caption in (("removed","移出"),("added","加入"),("rebound","身份变化"),("fields","字段")):
                if item.get(k):
                    yield f"    {item.get('before','')} {caption} " + "、".join(item[k])
    for row in data.get("outside",[]):
        def display(v):
            return "结构已记录 " + fingerprint(v)[:10] if isinstance(v,(list,dict)) else str(v)
        pin = "."+str(row["pin"]) if row.get("pin") else ""
        yield (f"清单外　{row['board']} / {row['ref']}{pin} · {row['area']} / {row['field']}　"
               f"{display(row['before'])} → {display(row['after'])}")


def export(data):
    from html import escape
    from uuid import uuid4
    from .environment import ROOT
    from .native import c
    folder = ROOT / "reports"
    folder.mkdir(exist_ok=True)
    c.refuse_link(folder)
    require(folder.resolve()==folder and data.get("items"), "无法生成报告。")
    path = folder / ("requirements-" + uuid4().hex[:12] + ".html")
    with path.open("x", encoding="utf-8") as f:
        f.write("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>多项改版需求</title><style>body{margin:4vw auto;max-width:950px;padding:1em;background:#f3f6fa;
color:#192f4c;font:16px/1.6 sans-serif}p{overflow-wrap:anywhere;background:white;padding:10px}</style>
<h1>多项改版需求 · 本机复核</h1>""")
        f.write("<small>记录 "+escape(data["run"])+" · "+escape(data["token"])+"</small>")
        f.write("".join("<p>"+escape(s)+"</p>" for s in describe(data)))
    return path.name
