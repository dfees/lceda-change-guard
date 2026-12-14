"""Read a local, attested schematic copy for navigation only. Never edit or guess coordinates."""
from collections import defaultdict
from math import isfinite
from pathlib import Path
import re

from .native import c, evidence, fingerprint, require
from .value_proof import records


def number(v):
    require(type(v) in (float, int) and isfinite(v) and abs(v) < 1e7, "坐标无效")
    return v


def xy(row):
    return number(row["x"]), number(row["y"])


def rotate(x, y, angle):
    require(angle in (0,90,180,270), "符号角度不受支持")
    return {0:(x,y),90:(-y,x),180:(-x,-y),270:(y,-x)}[angle]


def transform(obj, point):
    require(obj.get("isMirror") is False and obj.get("yAxisDirection")=="up", "镜像或轴向未经验证")
    x,y = rotate(*point, number(obj["rotation"])%360)
    a,b = xy(obj)
    return number(x+a),number(y+b)


def documents(path):
    docs = {}
    current = None
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    # Null group payloads have no drawing geometry. They remain part of the source hash.
    for head, body in records(line for line in lines if not (
            line.startswith('{"type":"GROUP",') and line.endswith("|||"))):
        if head["type"]=="DOCHEAD":
            current = None
            if body["docType"] in ("SCH_PAGE","SYMBOL"):
                uid = (body["docType"],body["uuid"])
                require(uid not in docs, "图页或符号重复")
                current = docs[uid] = []
        elif current is not None:
            current.append((head,body))
    return docs


def as_line(v):
    return ((number(v["startX"]),number(v["startY"])),(number(v["endX"]),number(v["endY"])))


def symbol(obj, native, items, connections):
    """Project symbol-local linework into the sheet. Bind pins by both native ID and number."""
    part = obj["partId"]
    require(sum(h["type"]=="PART" and h.get("id")==part for h,v in items)==1, "符号单元缺失")
    attrs=defaultdict(list)
    for h,v in items:
        if h["type"]=="ATTR" and v.get("key")=="Pin Number" and v.get("partId")==part:
            attrs[v["parentId"]].append(str(v["value"]))
    strokes, pins, circles = [], {}, []
    native_pins = {(p["id"],str(p["number"])) for p in native["pins"]["items"]}
    for h,v in items:
        if v.get("partId") != part:
            continue
        kind = h["type"]
        points = []
        if kind=="RECT" and not v.get("rotation"):
            x,y,x2,y2 = (number(v[k]) for k in ("dotX1","dotY1","dotX2","dotY2"))
            points = [(x,y),(x2,y),(x2,y2),(x,y2),(x,y)]
        elif kind=="POLY":
            points = [xy(p) for p in v["points"]]
            if v.get("closed"):
                points += points[:1]
        elif kind=="CIRCLE":
            circles.append((transform(obj,(number(v["centerX"]),number(v["centerY"]))),number(v["radius"])))
        elif kind=="LINE":
            points = as_line(v)
        elif kind=="PIN" and v.get("display") is not False:
            pin_id = native["id"]+"-"+h["id"]
            ns=attrs[h["id"]]
            if len(ns)!=1 or (pin_id,ns[0]) not in native_pins:
                continue
            n=ns[0]
            require(n not in pins,"引脚重号")
            x,y = xy(v)
            dx,dy = rotate(number(v["length"]),0,number(v["rotation"])%360)
            points=[(x,y),(x+dx,y+dy)]
            pins[n]=dict(point=transform(obj,(x,y)),net=connections.get((native["designator"],n)))
        if len(points)>=2:
            strokes.append([transform(obj,p) for p in points])
    return strokes,circles,pins


def page_view(page, docs, nets):
    rows = docs["SCH_PAGE",page["uuid"]]
    components, wires = {}, []
    attrs = defaultdict(lambda:defaultdict(list))
    for h,v in rows:
        kind=h["type"]
        if kind=="COMPONENT":
            require(h["id"] not in components,"重复器件")
            components[h["id"]]=v
        elif kind=="ATTR":
            attrs[v["parentId"]][v["key"]].append(v)
        elif kind=="LINE" and v.get("lineGroup") and v.get("yAxisDirection")=="up":
            wires.append(as_line(v))
    parts={}
    for native in page["components"]["items"]:
        if native["type"]!="part":
            continue
        ref,oid=native["designator"],native["id"]
        require(ref and ref not in parts,"位号不唯一")
        if oid not in components:
            continue
        obj=components[oid]
        a=attrs[oid]
        if len(a["Designator"])!=1 or a["Designator"][0]["value"]!=ref:
            continue
        if obj.get("yAxisDirection")!="up":
            continue
        item = parts[ref] = dict(point=xy(obj),value=native.get("value"),pins={},strokes=[],circles=[])
        try:
            sym,=a["Symbol"]
            item["strokes"],item["circles"],item["pins"]=symbol(
                obj,native,docs["SYMBOL",sym["value"]],nets)
        except (ValueError,TypeError,KeyError,IndexError):
            # Keep the attested component anchor, never substitute it for an unknown pin.
            continue
    return dict(name=page["name"],parts=parts,wires=wires)


def net_map(sch):
    exports=sch["exports"]
    pages={p["uuid"] for p in sch["pages"]}
    require(len(pages)==len(exports) and pages=={e["activePageUuid"] for e in exports},"导出缺页")
    result=None
    for entry in exports:
        require(entry["netlistCrossCheck"]["status"]=="match","网表不一致")
        net={}
        for n in entry["netlist"]["items"]:
            for p in n["connections"]:
                key=p["designator"],str(p["number"])
                require(key not in net and p["canvasMatch"]=="matched","引脚未绑定")
                net[key]=n["name"]
        require(result is None or result==net, "图页网表不一致")
        result=net
    return result or {}


def load_side(folder, binding, requested):
    cap=folder/"capture"
    require(c.sha256(cap/"capture.json")==binding["nativeEvidenceSha256"],"取证清单已改变")
    model=evidence.readlocal(cap/"project.json")
    evidence.verify_native(cap/"project.json", model, cap/"drc.json")
    manifest=evidence.readlocal(folder/"input-integrity.json")["beforeSha256"]
    require(fingerprint(manifest)==binding["manifestSha256"],"源图未绑定")
    isolated=folder/"isolated"
    c.refuse_link(isolated)
    pages={}
    for name,sha in manifest.items():
        if Path(name).suffix.lower()!=".esch2":
            continue
        path=isolated/name
        require(path.resolve(strict=True)==path and path.is_relative_to(isolated) and ".." not in path.parts,"图页路径异常")
        require(c.sha256(path)==sha,"隔离图页已变化")
        docs=documents(path)
        for k,uid in docs:
            if k=="SCH_PAGE":
                require(uid not in pages,"图页身份重复")
                pages[uid]=docs
    seen=set()
    out=[]
    for b in model["boards"]:
        name=b["name"]
        require(name and name not in seen,"板名重复")
        seen.add(name)
        refs={ref for board,ref in requested if board==name}
        if not refs:
            continue
        sch=b["schematic"]
        nets=net_map(sch)
        used=set()
        for p in sch["pages"]:
            ids=[o["designator"] for o in p["components"]["items"] if o["type"]=="part"]
            require(len(set(ids))==len(ids) and not used.intersection(ids),"不能唯一定位位号")
            used.update(ids)
            if refs.intersection(ids):
                sheet=page_view(p,pages[p["uuid"]],nets)
                sheet["board"]=name
                out.append(sheet)
    return out


def locate(report, root, additional=()):
    """Load only this run's copies. A failed view cannot change the comparison."""
    tag=report["run"]
    require(re.fullmatch("[0-9a-f]{12}",tag) and report["origin"]=="native_current","无本次取证")
    path=root/tag
    c.refuse_link(path)
    require(report==evidence.readlocal(path/"result.json"),"报告已变化")
    requested={(r.get("board"),r["ref"]) for r in report.get("changes",[])}
    requested.update(additional)
    return {role:load_side(path/role,b,requested)
            for role,b in zip(("before","after"),report["binding"],strict=True)}


def lookup(sheets, row, role):
    ref=row["ref"]
    candidates=[sheet for sheet in sheets[role] if sheet["board"]==row.get("board")
                and ref in sheet["parts"] and (not row.get("page") or sheet["name"]==row["page"])]
    if len(candidates)!=1:
        return None
    sheet,=candidates
    part=sheet["parts"][ref]
    if row.get("pin") is not None:
        pin=part["pins"].get(str(row["pin"]))
        if not pin or (row["field"]=="网络" and pin["net"]!=row[role]):
            return None
        return sheet,pin["point"]
    return sheet,part["point"]
