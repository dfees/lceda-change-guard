"""A printable brief built only from counts and closed vocabularies."""
from uuid import uuid4
from .crosscheck import check
from .environment import ROOT
from .native import c, require

VERDICT = {"allowed": "许可通过", "blocked": "许可拦截", "not_verified": "许可未验证"}
DRC = {"pass": "通过", "violation": "有违规", "unknown": "未验证"}
CHANGE = {"merge": "合并", "split": "分裂", "stable": "未变", "unknown": "未验证"}
RELATION = {"matched": "同向变化", "different": "变化不同", "unknown": "未验证"}


def drc_state(rows):
    if not rows or any(r.get("status") not in ("pass", "violation") for r in rows):
        return "unknown"
    return "violation" if any(r["status"] == "violation" for r in rows) else "pass"


def summary(bundle):
    r = bundle["report"]
    require(r["origin"] == "native_replay" and r["writeback"] is False
            and r["scope"] == "schematic_only" and r["wholeBoard"] == "not_verified",
            "只接受已重核的只读记录")
    drc = r.get("drc")
    old, new = map(drc_state, drc) if isinstance(drc, list) and len(drc) == 2 else ("unknown",)*2
    decision = r.get("decision", "not_verified")
    diff = r.get("changes") or []
    outside = sum(row["classification"] == "outside" for row in diff)
    if decision == "allowed" and (r.get("reviewGaps") or outside or not diff or
                                   r.get("targetMatched") is not True or r.get("remainingSourceEquivalent") is not True or
                                   not all(x["classification"] in ("permitted", "derived") for x in diff)):
        decision = "not_verified"
    groups = bundle["boards"]
    compared = sum(g["status"] == "compared" and g["logical"] and g["copper"] for g in groups)
    rows = [row for group in groups for row in group["rows"]]
    return dict(decision=decision, before=old, after=new, outside=outside, fields=len(diff),
                boards=len(groups), compared=compared,
                merge=sum(x["relation"] == "matched" and x["schematic"] == "merge" for x in rows),
                split=sum(x["relation"] == "matched" and x["schematic"] == "split" for x in rows),
                different=sum(x["relation"] == "different" for x in rows),
                unknown=sum(x["relation"] == "unknown" for x in rows))


def advice(s):
    if s["decision"] == "blocked" and s["before"] == s["after"] == "pass":
        return "两版原理图 DRC 均通过，变更许可仍被拦截。请复查越界字段。"
    if s["decision"] == "blocked":
        return "许可拦截。请先核对越界修改与目标是否达成。"
    if s["decision"] != "allowed":
        return "许可未验证。请补齐原始版本、许可与采集证据。"
    if s["after"] != "pass" or s["before"] != "pass":
        return "原理图许可通过，仍需单独核对原生 DRC。"
    return "所查原理图许可通过。另行核对 PCB 与整板要求。"


def finding(s):
    if not s["boards"] or s["compared"] != s["boards"]:
        return "联查未验证。统计只覆盖可核对的端点，缺证据的板卡不能视作无变化。"
    if s["different"]:
        return "存在单侧变化或方向不同的端点对，请核对同步、断线和误连。"
    if s["merge"] or s["split"]:
        return "网表与双层铜存在同向变化。两侧同步仍须符合改版许可。"
    return "所查端点间的连接关系未见增减。网名或布线路径仍可能变化。"


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f1f5fb;color:#142942;font:16px/1.6 'Microsoft YaHei UI',sans-serif}
main{max-width:920px;margin:32px auto;padding:32px;background:white;border-radius:20px}
header{background:#122540;color:white;border-radius:14px;padding:24px}h1{font-size:27px;margin:6px 0}
h2{font-size:18px;margin:20px 0 8px}p{margin:8px 0}section{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
article{background:#eff5ff;padding:14px;border-radius:10px}b{display:block;font-size:23px}
footer{color:#485f7e;font-size:13px;border-top:1px solid #d6e0ef;margin-top:24px;padding-top:12px}
@media(max-width:600px){main{padding:14px;margin:0}section{grid-template-columns:1fr}}
@media print{body,main,header{background:white;color:#142942;margin:0;padding:0}article{border:1px solid #d6e0ef}}
"""


def render(bundle):
    s = summary(bundle)
    total = s["boards"]
    partial = not total or s["compared"] != total
    def counter(key):
        if partial and not s["compared"]:
            return "未验证"
        return str(s[key]) + " 对" + ("（部分）" if partial else "")
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>立创智检 · 脱敏复核摘要</title><style>{STYLE}</style></head>
<body><main><header>立创智检　 /　 Change Guard　　 只读复核
<h1>{VERDICT[s['decision']]}　·　原理图</h1>{advice(s)}</header>
<h2>01　变更与原生检查</h2><section>
<article>越界字段 / 记录差异<b>{s['outside']} / {s['fields']}</b></article>
<article>改前原理图 DRC<b>{DRC[s['before']]}</b></article>
<article>改后原理图 DRC<b>{DRC[s['after']]}</b></article></section>
<h2>02　网表 × 双层铜　·　已核对 {s['compared']} / {total} 块板</h2><section>
<article>同步分裂<b>{counter('split')}</b></article>
<article>同步合并<b>{counter('merge')}</b></article>
<article>变化不同<b>{counter('different')}</b></article></section>
<p>{finding(s)}</p><p>按板卡内无序引脚对计数，一条走线可能影响多对引脚。只比改前与改后的变化方向。</p>
<footer>历史取证复核，未重跑 DRC，未写入工程。物理实测、覆铜效果和整板合规未验证。
本页省略工程名、标识、位号、网络、坐标与路径，不含原图或审批信息。仅供说明，非放行凭证。</footer>
</main></body></html>"""


def revalidate(args, expected):
    bundle = check(*args)
    require(expected == bundle["binding"], "记录已改变")
    return render(bundle)


def save(text):
    folder = ROOT
    c.refuse_link(ROOT)
    for part in ("reports", "briefs"):
        folder = folder / part
        folder.mkdir(exist_ok=True)
        c.refuse_link(folder)
        require(folder.resolve(strict=True) == folder, "输出位置异常")
    path = folder / ("brief-" + uuid4().hex[:12] + ".html")
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    return path
