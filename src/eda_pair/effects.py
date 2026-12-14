"""Topology-backed review notes. No electrical signoff and no change of permission."""
from collections import defaultdict
from decimal import Decimal
import re

from .checklist import amount, side
from .native import Incomplete, require
from .review import boards

GROUND = re.compile(r"(?:[ADP]?GND|VSS|0V)",re.I)
RAIL = re.compile(r"(?:\+?[0-9]+V[0-9]*|V(?:CC|DD|BAT|BUS|IN|OUT)[\w.+-]*)",re.I)


def endpoint_map(nets):
    by_ref, by_net = defaultdict(dict), defaultdict(list)
    for (ref,pin),net in sorted(nets.items()):
        by_ref[ref][pin]=net
        by_net[net].append(f"{ref}.{pin}")
    return by_ref,by_net


def numeric(ref,parts,table):
    if not re.fullmatch(r"[RC][0-9]+[A-Z]*",ref):
        return None
    part=parts.get(ref,{})
    value=part.get("value")
    if part.get("dnp") or not value or table.get(ref,{}).get("Value")!=value:
        return None
    try:
        n=amount(ref,value)
        return n if n>0 else None
    except Incomplete:
        return None


def rc_branches(snapshot, changed):
    """Nominal products at simple junctions touched by a component value delta."""
    _,parts,bom,_,nets,_=snapshot
    pins,members=endpoint_map(nets)
    for net,points in sorted(members.items()):
        if GROUND.fullmatch(net) or RAIL.fullmatch(net):
            continue
        refs={p.split(".",1)[0] for p in points}
        if not changed.intersection(refs):
            continue
        def candidates(letter):
            return [r for r in refs if re.fullmatch(letter+r"[0-9]+[A-Z]*",r)]
        rs,cs=candidates("R"),candidates("C")
        if len(rs)!=1 or len(cs)!=1:
            continue
        r,c=rs[0],cs[0]
        if not {r,c}.intersection(changed) or not all(len(pins[k])==2 and len(set(pins[k].values()))==2
                   and len(parts[k]["pins"]["items"])==2 for k in (r,c)):
            continue
        other=next(n for n in pins[r].values() if n!=net)
        ground=next(n for n in pins[c].values() if n!=net)
        if not GROUND.fullmatch(ground) or GROUND.fullmatch(other) or RAIL.fullmatch(other):
            continue
        ohm,farad=numeric(r,parts,bom),numeric(c,parts,bom)
        if ohm and farad:
            yield (r,c),dict(ms=ohm*farad*Decimal(1000),node=net,other=other,ground=ground,
                             extra=len(points)-2,values=f"{parts[r]['value']} × {parts[c]['value']}")


def rc_identity(snapshot, refs, branch):
    """Require the same physical part identifiers and pins on all four terminals."""
    _,parts,_,_,nets,members=snapshot
    result=[]
    for ref in refs:
        part=parts[ref]
        if not part.get("id") or not part.get("uniqueId"):
            return None
        for pin in part["pins"]["items"]:
            key=str(pin.get("number") or "")
            net=nets.get((ref,key))
            evidence=members.get(net,{}).get(ref+"."+key)
            if not evidence or not all(evidence) or len(evidence)!=4 or evidence[:3]!=(part["uniqueId"],part["id"],pin.get("id")):
                return None
            result.append((ref,key,net,evidence))
    junction=members.get(branch["node"],{})
    if len(set(result))!=4 or len(junction)!=branch["extra"]+2 or not all(
            len(item)==4 and all(item) for item in junction.values()):
        return None
    return sorted(result),junction


def rc_notes(name,before,after,changed):
    if not changed:
        return
    old,new=(dict(rc_branches(s,changed)) for s in (before,after))
    for refs in sorted(old.keys() | new.keys()):
        a,b=old.get(refs),new.get(refs)
        r,c=refs
        # Preserve the no-inference boundary for an explicitly unpopulated revision.
        if any(after[1].get(k,{}).get("dnp") for k in refs):
            continue
        info=b or a
        fact=f"{info['other']} — {r} — {info['node']} — {c} — {info['ground']}。"
        current=b is not None
        data=dict(status="not_comparable",node=info["node"],beforeMs=None,afterMs=None,ratio=None)
        if current:
            data["afterMs"]=format(b["ms"],"f")
            fact+="改后 "+b["values"]
            text=f"改后标称 R×C 为 {float(b['ms']):.6g} ms。"
            if a is None:
                absent=[k for k in refs if k not in before[1]]
                text+=("改前未见 "+ "、".join(absent)+"。" if absent else "改前未确认同一有效支路。")+"不计算倍数。"
            else:
                prior=rc_identity(before,refs,a)
                if prior is not None and prior==rc_identity(after,refs,b):
                    ratio=b["ms"]/a["ms"]
                    data.update(status="comparable",beforeMs=format(a["ms"],"f"),ratio=format(ratio,"f"))
                    fact+=f"，改前 {a['values']}"
                    text=f"标称 R×C 从 {float(a['ms']):.6g} ms → {float(b['ms']):.6g} ms，改后为原来的 {float(ratio):.6g} 倍。"
                    if before[5].get(b["other"])!=after[5].get(b["other"]):
                        text+="电阻另一端的网络成员或身份已变化，不能按此倍数推断响应变化。"
                else:
                    text+="器件、引脚或公共节点成员无法一致对应，不计算倍数。"
            text+=f"该节点另有 {b['extra']} 个导出端点，实际响应取决于源阻抗和负载。"
        else:
            data.update(status="before_only",beforeMs=format(a["ms"],"f"))
            fact="仅改前确认　"+fact+a["values"]
            text=f"改前标称 R×C 为 {float(a['ms']):.6g} ms。改后未能确认同一支路，不计算倍数。"
        yield dict(board=name,code="rc_product" if current else "rc_before_only",refs=list(refs),pin=None,
                   fact=fact,interpretation=text,comparison=data,
                   check="核对连接、装配、采样周期及输入阻抗。标称乘积不能直接当作实测时间常数。")


def analyze_board(name, before, after, rows):
    require(before[0]==after[0],"图页身份不一致")
    _,parts,bom,_,nets,_=after
    pins,members=endpoint_map(nets)
    value_refs={r["ref"] for r in rows if r["area"]=="component" and r["field"]=="value"}
    notes=[]

    def add(code,refs,evidence,meaning,action,pin=None):
        notes.append(dict(board=name,code=code,refs=refs,pin=pin,fact=evidence,
                          interpretation=meaning,check=action))

    for ref in sorted(value_refs):
        if ref not in parts:
            continue
        old=numeric(ref,before[1],before[2])
        new=numeric(ref,parts,bom)
        links=pins.get(ref,{})
        if not new or len(links)!=2 or len(set(links.values()))!=2:
            continue
        if len(parts[ref]["pins"]["items"])!=2:
            continue
        if old is not None and (before[1][ref]["uniqueId"]!=parts[ref]["uniqueId"] or
                                before[1][ref]["id"]!=parts[ref]["id"]):
            continue
        fact="，".join(f"{p} 脚接 {net}" for p,net in links.items())
        if old:
            fact+=f"。{before[1][ref]['value']} → {parts[ref]['value']}"
        if ref.startswith("R") and old and old!=new:
            peers=[x for n in links.values() for x in members[n] if not x.startswith(ref+".")]
            nearby="、".join(peers[:5])+(" 等" if len(peers)>5 else "")
            add("resistor", [ref],fact+("。同网端点 "+nearby if nearby else ""),
                f"若两端电压不变，理想支路电流为原来的 {float(old/new):.4g} 倍。",
                "核对驱动能力、偏置及两端的实际工作电压。")
        if ref.startswith("C") and old and old!=new and any(GROUND.fullmatch(n) for n in links.values()) and any(
                RAIL.fullmatch(n) for n in links.values()):
            add("rail_cap",[ref],fact,
                f"按网名推测为电源与地之间的电容。同一电压变化量下，理想充电量为原来的 {float(new/old):.4g} 倍。",
                "核对实际供电网络、软启动、浪涌限制、耐压及封装。不能仅据容值判断启动是否失败。")

    notes.extend(rc_notes(name,before,after,value_refs))
    from .passive import passive_notes
    notes.extend(passive_notes(name,before,after,value_refs))
    swaps=[(key,old,nets[key]) for key,old in before[4].items() if key in nets and old!=nets[key]]
    for (ref,pin),a,b in swaps:
        if not re.search(r"(^|[/_])SWCLK$",a,re.I) or not re.search(r"(^|[/_])SWDIO$",b,re.I):
            continue
        reverse=[q for (r,q),x,y in swaps if r==ref and x==b and y==a]
        if len(reverse)!=1 or ref not in parts or parts[ref]["uniqueId"]!=before[1][ref]["uniqueId"]:
            continue
        add("swd_swap",[ref],f"{pin} 脚由 {a} 改接 {b}，{reverse[0]} 脚反向交换。",
            "按网名推测调试时钟与数据线互换。沿用原线序时可能无法建立 SWD 连接。",
            "对照连接器针脚、调试器接线和 MCU 引脚定义，核查是否有配套线序变更。",pin)
    return notes


def analyze(report,models):
    a,b=map(boards,models)
    require(a.keys()==b.keys(),"板卡无法对应。")
    notes=[]
    for name in sorted(a):
        rows=[r for r in report["changes"] if r.get("board")==name]
        if rows:
            notes.extend(analyze_board(name,side(models[0],a[name]),side(models[1],b[name]),rows))
    return notes
