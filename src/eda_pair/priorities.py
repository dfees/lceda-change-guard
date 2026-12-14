"""Derived operator hints. Keep the comparison and its signed-off scope immutable."""
import re
from fractions import Fraction
from collections import defaultdict
from .checklist import amount
from .native import Incomplete


def ratio(ref, old, new):
    if not re.fullmatch(r"[RC][0-9]+[A-Z]*",ref):
        return ""
    try:
        x,y = amount(ref,old),amount(ref,new)
    except Incomplete:
        return ""
    if min(x,y)<=0 or x==y:
        return ""
    # Show exact integer ratios only; no inferred electrical effect.
    big,small=max(x,y),min(x,y)
    multiple=Fraction(big)/Fraction(small)
    if multiple.denominator!=1 or multiple<10:
        return ""
    k=multiple.numerator
    return f"（改为原值的 {k} 倍）" if y>x else f"（降至原值的 1/{k}）"


def priorities(report):
    """Anchor every hint to its own difference row. Do not combine same names across boards."""
    rows=report.get("changes",[])
    grouped=defaultdict(list)
    for row in rows:
        grouped[row.get("board"),row["ref"]].append(row)
    result=[]
    def add(code,row,title):
        result.append((code,row,title))
    for board in report.get("boardEvidence",[]):
        target=board.get("target")
        if not (report.get("permission",{}).get("board") and target and not board["inScope"]
                and target["matches"] and target["changed"]):
            continue
        anchor=next((r for r in grouped[board["board"],target["ref"]]
                     if r["area"]=="component" and r["field"]=="value"),None)
        if anchor:
            add("other_board",anchor,"目标数值出现在许可之外的板上，请核对板名。许可未切换。")
    for (_,ref),items in sorted(grouped.items(),key=lambda x:str(x[0])):
        outside=[r for r in items if r["classification"]=="outside"]
        anchor=next((r for r in outside if r["area"]=="component" and r["field"]=="designator"
                     and (r["before"] is None or r["after"] is None)),None)
        if anchor:
            added=anchor["before"] is None
            side="after" if added else "before"
            links=[f"{r['pin']} 脚接 {r[side]}" for r in outside if r["area"]=="netlist"
                   and r.get("pin") and r["field"]=="网络" and r[side]]
            value=next((r[side] for r in items if r["area"]=="component" and r["field"]=="value"),None)
            title="新增器件" if added else "移除器件"
            if value:
                title+=" "+str(value)
            if links:
                title+="，"+"、".join(links[:4])+(" 等" if len(links)>4 else "")
            add("part",anchor,title)
            continue
        for r in outside:
            x,y=r["before"],r["after"]
            if r["field"]=="网络" and r.get("pin"):
                add("net",r,f"{r['pin']} 脚  {x or '未导出'} → {y or '未导出'}，核对接口连接。")
            if r["area"]=="bom" and r["field"]=="Supplier Part" and x and not y:
                add("catalog",r,f"商城料号 {x} 已清空，复核采购信息。")
        for r in items:
            if r["area"]=="component" and r["field"]=="value" and r["before"] and r["after"]:
                extra=ratio(ref,r["before"],r["after"])
                if extra or r["classification"]=="outside":
                    add("value",r,f"数值 {r['before']} → {r['after']}"+extra)
    return result
