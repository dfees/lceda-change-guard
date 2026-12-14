"""Deterministic inspection priorities. They never authorize edits or assert failures."""
from collections import defaultdict
import re
from .effects import GROUND, RAIL
from .net_trace import name_text
from .checklist import amount
from .native import Incomplete

LEVELS={"P1":"优先排查","P2":"重点复核","P3":"常规复核","NA":"证据不足"}
MODULES={"swd":"SWD 调试","power":"电源与去耦","sampling":"模拟采样 / 滤波",
         "uart":"UART 串口","i2c":"I²C 通信","spi":"SPI 通信","unknown":"功能未确定"}
NOTE="优先级只安排排查顺序。模块由网表和标称值推断，不代表已确认故障、信号方向或整板合格。"
SIGNALS={"swd":("SWCLK","SWDIO"),"uart":("TX","RX"),"i2c":("SDA","SCL"),
         "spi":("MOSI","MISO","SCK")}
BUS=re.compile(r"(?:(SWD|UART|USART|I2C|SPI)([0-9]*)[_./-])?(SWCLK|SWDIO|TXD?|RXD?|SDA|SCL|MOSI|MISO|SCK|SCLK)")
ADC=re.compile(r"(?:ADC[0-9]*(?:[_./-]?(?:IN|CH)[0-9]*)?|AIN[0-9]+)")
PIN_PREFIX=re.compile(r"P[A-Z][0-9]{1,3}")
REASON={
    "pin_conflict":"同一接口的两个直接端点互换，PCB 两个焊盘仍沿用改前网名。",
    "swap":"导出的同网成员成对交换，PCB 是否沿用原线序尚未证实。",
    "scope":"原理图存在许可之外的改动。",
    "scale":"标称值至少相差十倍。",
    "routine":"已定位改值，所跟踪的直接连接成员未变。",
    "incomplete":"端点记录缺失、相互冲突或身份变化，不能评定电路风险。",
    "no_seed":"此板没有可追踪的实际改值或端点变化，需单独核对许可范围。",
    "network":"已观测到逻辑连接变化。",
    "catalog":"已填商城料号被清空。",
    "unknown":"现有证据不足以判断模块功能。"
}
ACTIONS={
    "swd":"先核对调试器线序、连接器针脚和控制器的时钟、数据脚，再核对 PCB 同步状态。",
    "power":"核对供电轨、额定电压、启动电流限制和封装；结合电源规格复核容值。",
    "sampling":"核对输入源阻抗、滤波参数和采样建立时间，确认采样通道配置。",
    "uart":"核对两端收发方向、引脚复用和逻辑电平。",
    "i2c":"核对时钟、数据接线、上拉电阻及总线电压。",
    "spi":"核对时钟、数据方向和片选关系。",
    "unknown":"结合器件手册及上下游连接核对用途，不凭单个网名确定功能。"
}


def signal(net):
    """Match complete signal tokens, preserving the explicit bus index."""
    text=net.upper()
    if "/" in text and PIN_PREFIX.fullmatch(text.partition("/")[0]):
        text=text.partition("/")[2]
    m=BUS.fullmatch(text)
    if not m:
        return None
    prefix,index,token=m.groups()
    token={"TXD":"TX","RXD":"RX","SCLK":"SCK"}.get(token,token)
    family=next(k for k,v in SIGNALS.items() if token in v)
    if prefix and ("uart" if prefix=="USART" else prefix.lower())!=family:
        return None
    return family,(prefix or "")+(index or ""),token


def direct(pin,role):
    item=pin[role]
    if item["status"]!="observed":
        return []
    return [p["nodes"][-1] for p in item["paths"] if p["depth"]==0]


def confirmed_pair(rows):
    """Two genuinely exchanged peers, not just renamed signal strings."""
    for a in rows:
        for b in rows:
            if a is b or a["delta"]!="members" or b["delta"]!="members":
                continue
            if a["rebound"] or b["rebound"] or not (len(a["lost"])==len(a["gained"])==1):
                continue
            if a["lost"]!=b["gained"] or a["gained"]!=b["lost"]:
                continue
            if not all(len(direct(p,r))==1 for p in (a,b) for r in ("before","after")):
                continue
            if all(p["before"]["seed"]["net"]==q["after"]["seed"]["net"] for p,q in ((a,b),(b,a))):
                return [a,b]
    return []


def pcb_confirms(pair,marks):
    if not pair or any(m.get("status")!="located" for m in marks):
        return False
    for p in pair:
        old=p["before"]["seed"]["net"]
        for role,mark in zip(("before","after"),marks,strict=True):
            matches=[t for t in mark.get("pins",[]) if t["number"]==p["pin"]]
            if len(matches)!=1:
                return False
            t=matches[0]
            if (t["schematic"]!=p[role]["seed"]["net"] or t["pcb"]!=old or
                    t["status"]!=("same_label" if role=="before" else "different_label")):
                return False
    return True


def modules(pins,notes,ref):
    hints=[]
    buses=defaultdict(lambda:defaultdict(list))
    nets={}
    for p in pins:
        item=p["after"]
        if item["status"]!="observed":
            continue
        src=item["seed"]
        net=src["net"]
        nets[net]=src
        s=signal(net)
        for peer in direct(p,"after"):
            if s:
                family,bus,token=s
                buses[family,bus,peer["ref"]][token].append((p,peer))
    for (family,bus,remote),group in sorted(buses.items()):
        required=SIGNALS[family]
        if not all(len(group[token])==1 for token in required):
            continue
        links=[group[token][0] for token in required]
        if len({peer["pin"] for p,peer in links})!=len(required):
            continue
        facts=[f"{p['pin']} 脚 · {p['after']['seed']['net']} — {name_text(peer)}（{peer['page']}）"
               for p,peer in links]
        hints.append((family,"同一对端的成组信号",facts,[p for p,peer in links]))
    if (re.fullmatch(r"C[0-9]+[A-Z]*",ref) and len(nets)==2
            and any(GROUND.fullmatch(n) for n in nets) and any(RAIL.fullmatch(n) for n in nets)):
        facts=[f"{name_text(n)} · {n['net']}（{n['page']}）" for n in nets.values()]
        hints.append(("power","两脚电容与电源、地网命名",facts,[]))
    rc=[n for n in notes if n["code"]=="rc_product" and ref in n["refs"]]
    for p in pins:
        seed=p["after"].get("seed",{})
        net=seed.get("net","")
        if not ADC.fullmatch(net.upper()) or not rc:
            continue
        peers=direct(p,"after")
        sources=[n for n in peers if str(n.get("name") or "").upper() in ("VOUT","OUT","AOUT","ANOUT")
                 or ADC.fullmatch(str(n.get("name") or "").upper())]
        links=[n for n in rc if any(peer["ref"] in n["refs"] for peer in peers)]
        if sources and links:
            facts=[f"{net} — {name_text(n)}（{n['page']}）" for n in sources]+[n["fact"] for n in links]
            hints.append(("sampling","采样网名、同网功能脚和 RC 支路",facts,[]))
    return hints


def changed_scale(rows):
    for row in rows:
        if row["area"]!="component" or row["field"]!="value" or not re.fullmatch(r"[RC][0-9]+[A-Z]*",row["ref"]):
            continue
        try:
            a,b=(amount(row["ref"],row[k]) for k in ("before","after"))
        except Incomplete:
            continue
        if min(a,b)>0 and max(a,b)>=10*min(a,b):
            return True
    return False


def assess(g,trace,rows,notes,marks):
    ref=g["ref"]
    pins=trace["pins"]
    hints=modules(pins,notes,ref)
    kinds=sorted({h[0] for h in hints})
    kind=kinds[0] if len(kinds)==1 else "unknown"
    pair=next((v for family,_,_,ps in hints if family==kind and (v:=confirmed_pair(ps))),[])
    incomplete=trace["omitted"]>0 or not pins or any(
        p["delta"] in ("unverified","identity_changed","rebound") or p.get("rebound") for p in pins)
    reasons=[]
    facts=list(dict.fromkeys(f for _,_,details,_ in hints for f in details))
    if pair:
        for p in pair:
            facts.append(f"{p['pin']} 脚 · 同网端点 {p['lost'][0]} → {p['gained'][0]}")
        conflict=pcb_confirms(pair,marks)
        if conflict:
            facts.extend(f"{p['pin']} 脚 · 改后原理图 {p['after']['seed']['net']} / PCB {p['before']['seed']['net']}" for p in pair)
        reasons.append("pin_conflict" if conflict else "swap")
    for r in rows:
        if r["area"]=="component" and r["field"]=="value":
            facts.append(f"{ref} · 数值 {r['before'] or '—'} → {r['after'] or '—'}")
    if changed_scale(rows):
        reasons.append("scale")
    if any(r["area"]=="bom" and r["field"]=="Supplier Part" and r["before"] and not r["after"] for r in rows):
        reasons.append("catalog")
    if not pair and any(p["delta"] in ("members","added","removed","rename") for p in pins):
        reasons.append("network")
    if g["outside"] and trace["status"]!="no_seed":
        reasons.append("scope")
    if trace["status"]=="no_seed" or incomplete:
        level="NA"
        reasons.insert(0,"no_seed" if trace["status"]=="no_seed" else "incomplete")
    elif "pin_conflict" in reasons:
        level="P1"
    elif reasons:
        level="P2"
    else:
        level="P3"
        reasons.append("routine")
    if not hints and not incomplete:
        for p in pins:
            if p["after"].get("seed"):
                src=p["after"]["seed"]
                peers="、".join(name_text(x) for x in direct(p,"after")[:3])
                facts.append(f"{name_text(src)} · {src['net']}（{src['page']}）"+(" — "+peers if peers else ""))
    action=ACTIONS[kind]
    if level=="NA":
        action="先核对板名、目标位号、图页及导出完整性，补齐证据再评估。"
    if "catalog" in reasons:
        action+=" 另需核对采购料号。"
    if kind=="unknown":
        reasons.append("unknown")
    return dict(board=g["board"],ref=ref,level=level,priority=LEVELS[level],
                module=MODULES[kind],kind=kind,candidates=[MODULES[k] for k in kinds],
                basis=sorted(set(h[1] for h in hints)),facts=facts,codes=reasons,
                reasons=[REASON[r] for r in reasons],action=action)


def rank_objects(report,objects,traces,notes,pcb):
    result=[]
    for g in objects:
        board,ref=g["board"],g["ref"]
        marks=[pcb[r]["boards"].get(board,{}).get("marks",{}).get(ref,{}) for r in ("before","after")]
        rows=[report["changes"][i] for i in g["rows"]]
        scoped=[n for n in notes if n["board"]==board and ref in n["refs"]]
        result.append(assess(g,traces[board,ref],rows,scoped,marks))
    order={"P1":0,"P2":1,"NA":2,"P3":3}
    return sorted(result,key=lambda r:(order[r["level"]],r["board"],r["ref"]))
