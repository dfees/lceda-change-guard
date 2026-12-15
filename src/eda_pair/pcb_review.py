"""Read-only recorded PCB differences, independent of schematic permissions."""
from .native import require
from .locator import number

RECORDS = ("LINE", "ARC", "VIA", "POUR", "POURED", "FILL", "REGION", "PAD")
FIELDS = {"point":"中心", "angle":"角度", "layer":"层 ID", "footprint":"封装",
          "ref":"位号", "component":"器件", "pad":"焊盘号 / 网名"}
LIMIT = "记录差异与铜几何独立核对。未验证实物导通、覆铜效果、商城料号或整板合规。"


def inventory(pcb, positions, records):
    components = pcb["components"]["items"]
    require(components and len(components) == len(positions) == len(records["parts"]),
            "PCB 组件覆盖不完整。")
    items, refs, ids = {}, set(), set()
    for c in components:
        uid, ref, cid = c["uniqueId"], c["designator"], c["id"]
        require(all(isinstance(x,str) and x.strip() for x in (uid,ref,cid))
                and uid not in items and ref not in refs and cid not in ids, "PCB 身份重复或缺失。")
        refs.add(ref)
        ids.add(cid)
        key,x,y = positions[cid]
        angle,layer = records["parts"][cid]
        require(key == uid and type(layer) is int and layer in (1,2), "PCB 归属或层未验证。")
        fp = c["footprint"]
        require(fp["uuid"] and fp["name"], "封装证据不全。")
        pads = c["pads"]
        require(pads["status"]=="ok" and pads["items"], "焊盘证据不全。")
        pins = {}
        for pad in pads["items"]:
            ident = pad["id"]
            require(ident and ident not in pins and pad["parentId"]==cid and pad["number"]
                    and isinstance(pad["net"],str), "焊盘归属或编号未验证。")
            pins[ident] = [str(pad["number"]),pad["net"]]
        items[uid] = dict(ref=ref, point=[number(x),number(y)], angle=number(angle),
                          layer=layer, footprint=[fp["name"],fp["uuid"]], pads=pins)
    return dict(identity=[pcb["schematic"],pcb["pcb"]], items=items,
                records={k:sorted(records[k]) for k in RECORDS})


def differences(name, a, b):
    require(a["identity"]==b["identity"] and all(a["identity"]), "板卡文档身份变化。")
    rows = []
    def add(ref,field,old,new,**extra):
        if old != new:
            rows.append(dict(board=name, ref=ref, field=field, before=old, after=new, componentId=uid, **extra))
    for uid in sorted(a["items"].keys() | b["items"].keys()):
        left,right = a["items"].get(uid), b["items"].get(uid)
        ref = (right or left)["ref"]
        if not left or not right:
            add(ref,"component",bool(left),bool(right))
            continue
        for field in ("ref","point","angle","layer","footprint"):
            add(ref,field,left[field],right[field])
        for pid in sorted(left["pads"].keys() | right["pads"].keys()):
            add(ref,"pad",left["pads"].get(pid),right["pads"].get(pid),padId=pid)
    from collections import Counter
    for kind in RECORDS:
        old,new = Counter(a["records"][kind]), Counter(b["records"][kind])
        if old != new:
            rows.append(dict(board=name,ref="",field=kind,before=sum(old.values()),after=sum(new.values()),
                             removed=sum((old-new).values()),added=sum((new-old).values())))
    return rows


def compare(sides, names):
    rows, gaps, checked = [], [], []
    for name in sorted(names):
        try:
            a,b = [sides[k]["boards"][name]["inventory"] for k in ("before","after")]
            rows.extend(differences(name,a,b))
            checked.append(dict(board=name, before=len(a["items"]), after=len(b["items"])))
        except (ValueError,TypeError,KeyError,AttributeError):
            gaps.append(name)
    status = "not_verified" if gaps or not checked else "changed" if rows else "unchanged"
    return dict(status=status, rows=rows, gaps=gaps, checked=checked, limit=LIMIT,
                physicalConnectivity="not_verified", wholeBoard="not_verified", writeback=False)


def describe(result):
    state = {"not_verified":"证据不全", "changed":"发现差异", "unchanged":"所查字段未见差异"}
    lines = ["PCB 独立对照 · "+state[result["status"]]+" · "+str(len(result["rows"]))+" 项", LIMIT]
    lines.extend(name+" · 未验证" for name in result["gaps"])
    for row in result["rows"]:
        field = row["field"]
        detail = f"{row['before']} → {row['after']}"
        if field in RECORDS:
            detail += f"（移除 {row['removed']}，新增 {row['added']} 条记录）"
        lines.append(f"{row['board']}  {row['ref']}  {FIELDS.get(field,field)}  {detail}")
    from .copper_guard import topology
    for board,item in result.get("copper",{}).items():
        lines.extend(board+" · "+line for line in topology(item))
    return lines
