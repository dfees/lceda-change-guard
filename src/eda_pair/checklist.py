"""Read-only, explicit checks on indexed schematic facts. Never grant a permission."""
import re
from decimal import Decimal
from .native import Incomplete, fingerprint, require
from .policy import comparable, index
from .locator import net_map
from .review import boards

REF = r"[A-Z]{1,12}[0-9]{1,10}[A-Z]{0,3}"
CAP = r"([0-9]+(?:\.[0-9]+)?)\s*([pnuµμm]?)F"
SCALE = {"p":-12,"n":-9,"u":-6,"μ":-6,"µ":-6,"m":-3,"":0}


def amount(ref, raw):
    require(isinstance(raw, str) and 0 < len(raw) <= 24, "缺少明确的阻值或容值。")
    if ref.startswith("R"):
        return comparable(ref, raw)
    m = re.fullmatch(CAP, raw.strip())
    require(m, "电容请使用明确的 F、mF、uF、nF 或 pF。")
    return Decimal(m[1]).scaleb(SCALE[m[2]])


def parse(text, names):
    require(isinstance(text, str) and len(text) <= 3000, "清单过长。")
    lines = [s.strip() for s in re.split(r"[\n;；]", text) if s.strip()]
    require(1 <= len(lines) <= 20, "请提供 1 到 20 条核对项。")
    rules, seen = [], set()
    for i, line in enumerate(lines, 1):
        err = f"第 {i} 条"
        require(len(line) <= 180 and line.isprintable(), err + "格式异常。")
        if "::" in line:
            name, line = (s.strip() for s in line.split("::",1))
            require(name in names, err + "板名不存在。")
        else:
            require(len(names)==1, err + "须用 完整板名::要求 指定板卡。")
            name, = names
        m = re.fullmatch(r"(?:把|将)?\s*([RC][0-9]+[A-Z]*)\s*从\s*(.+?)\s*(?:改为|改到)\s*(.+)", line)
        if m:
            key, old, new = m.groups()
            require(amount(key, old) != amount(key, new), err+"前后值相同。")
            kind = "改值"
            rule = dict(old=old, new=new)
        else:
            m = re.fullmatch(r"保护(网络|器件|引脚)\s*(\S+)", line)
            require(m, err+"无法识别，请按示例填写，不能省略目标。")
            kind, key = m.groups()
            if kind != "网络":
                require(re.fullmatch(REF + (r"\.[A-Za-z0-9_-]+" if kind=="引脚" else ""),key),
                        err+"请核对位号或脚号。")
            rule = {}
        token = (name, "器件" if kind=="改值" else kind, key)
        require(token not in seen, err+"目标重复或与前文冲突。")
        seen.add(token)
        rules.append(dict(rule, board=name, kind=kind, key=key))
    return rules


def side(model, board):
    missing = []
    ident, parts, bom, facts = index(dict(model,boards=[board]), evidence_gaps=missing)
    nets = net_map(board["schematic"])
    members = {}
    for (ref,pin), name in nets.items():
        obj = parts[ref]
        p, = [p for p in obj["pins"]["items"] if str(p["number"]) == pin]
        members.setdefault(name,{})[ref+"."+pin] = (obj["uniqueId"], obj["id"], p["id"],
                                                   facts["component",ref,"page"])
    return ident,parts,bom,facts,nets,members


def endpoints(rule, pair):
    key = rule["key"]
    if rule["kind"] == "引脚":
        names = [s[4].get(tuple(key.split("."))) for s in pair]
        require(all(names), "引脚未在两侧导出中唯一匹配。")
    else:
        names = [key,key]
        require(key in pair[0][5], "改前网表无此网络。")
    a,b = [s[5].get(name,{}) for s,name in zip(pair,names)]
    added,removed = sorted(b.keys()-a.keys()), sorted(a.keys()-b.keys())
    rebound = sorted(k for k in a.keys() & b.keys() if a[k]!=b[k])
    return dict(before=names[0], after=names[1] if b else None, added=added, removed=removed,
                rebound=rebound, counts=[len(a),len(b)],
                status="matched" if a==b and names[0]==names[1] else "violated")


def component(rule, pair):
    key = rule["key"]
    old,new = [s[1].get(key) for s in pair]
    require(old and new and old["designator"]==new["designator"]==key, "位号无法在两侧唯一对应。")
    require(all(old[k]==new[k] for k in ("id","uniqueId")), "器件身份变化，请核对。")
    x,y = old["value"],new["value"]
    require(all(v and key in s[2] and s[2][key]["Value"]==v for s,v in zip(pair,(x,y))),
            "缺少器件与 BOM 同值证据。")
    if rule["kind"]=="改值":
        ok = (amount(key,x)==amount(key,rule["old"]) and amount(key,y)==amount(key,rule["new"]))
        return dict(before=x, after=y, status="matched" if ok else "violated")
    def fields(s):
        data = {a+"."+f:fingerprint(v) for (a,r,f),v in s[3].items() if a in ("component","bom") and r==key}
        for p in s[1][key]["pins"]["items"]:
            pin = str(p["number"])
            name = s[4].get((key,pin))
            require(name, "保护器件有未导出的引脚，无法核全。")
            data["pin."+pin]=name
        return data
    a,b=map(fields,pair)
    changed=sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
    return dict(before=x, after=y, fields=changed, status="violated" if changed else "matched")


def evaluate(text, models):
    left,right=map(boards,models)
    require(left.keys()==right.keys(),"板卡集合不一致。")
    rules=parse(text,left)
    indexed={}
    for name in {r["board"] for r in rules}:
        pair=[side(m,b[name]) for m,b in zip(models,(left,right))]
        require(pair[0][0]==pair[1][0],"板卡或图页身份不一致。")
        indexed[name]=pair
    results=[]
    for rule in rules:
        action = endpoints if rule["kind"] in ("引脚","网络") else component
        try:
            facts=action(rule,indexed[rule["board"]])
        except Incomplete as e:
            facts=dict(status="not_verified",reason=str(e))
        results.append(dict(rule,**facts))
    states={item["status"] for item in results}
    return dict(items=results, status="violated" if "violated" in states else
                "not_verified" if "not_verified" in states else "matched",
                incomplete="not_verified" in states)
