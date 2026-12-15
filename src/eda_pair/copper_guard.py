"""Two-layer evidence replay and rectangular copper keep-unchanged checks."""
from importlib.util import module_from_spec, spec_from_file_location
from .environment import ROOT
from .native import require

# Reuse the same reviewed geometry code as the controlled ECO suite.
_spec = spec_from_file_location("guard_copper", ROOT/"change-guard/copper.py")
geo = module_from_spec(_spec)
_spec.loader.exec_module(geo)
VERIFIED = "verified_two_layer_geometry"


def board_delta(left,right):
    a,b = left["inventory"],right["inventory"]
    require(a["identity"]==b["identity"],"文档身份不符")
    for uid in a["items"].keys() | b["items"].keys():
        require(uid in a["items"] and uid in b["items"]
                and a["items"][uid]["ref"]==b["items"][uid]["ref"],"端点器件身份变更")
    for side in (left,right):
        raw = side["geometry"]
        require(geo.section(raw,"pours")==[], "存在覆铜或缺少覆铜清单")
        pcb = side["snapshot"]["boards"][0]["pcb"]
        pads = pcb["pads"]["items"]
        require(len({p["id"] for p in pads})==len(pads),"焊盘标识重复")
        require(all(p.get("number") and p["parentId"]==c["id"] for c in pcb["components"]["items"]
                    for p in c["pads"]["items"]),"焊盘归属不明确")
        for group in ("tracks","pads"):
            require(all(type(row["layer"]) is int for row in geo.section(raw,group)),"铜层编号无效")
    delta = geo.copper_delta(left["geometry"],right["geometry"],left["snapshot"],right["snapshot"])
    require(delta["status"]==VERIFIED, "超出几何范围、清单不符或接触不确定")
    return {key:value for key,value in delta.items() if key not in ("before","after")}


def audit(result,sides):
    reports = {}
    for name in [b["board"] for b in result["checked"]]+result["gaps"]:
        try:
            require(name not in result["gaps"],"板卡证据不全")
            reports[name] = board_delta(*(sides[key]["boards"][name] for key in ("before","after")))
        except geo.Unverified:
            reports[name] = dict(status="not_verified",reason="原生铜层清单不完整")
        except (KeyError,TypeError,AttributeError,IndexError,OverflowError):
            reports[name] = dict(status="not_verified",reason="缺少完整几何证据，请附带 PCB 重新采集")
        except ValueError as exc:
            reports[name] = dict(status="not_verified",reason=str(exc))
    result["copper"] = reports
    if reports and all(r["status"]==VERIFIED for r in reports.values()):
        result["physicalConnectivity"] = VERIFIED
    return result


def topology(report):
    if report.get("status")!=VERIFIED:
        return ["铜层未验证 · "+report.get("reason","缺少证据")]
    lines = [f"双层几何 · 合并 {len(report['mergedPairs'])} 对 / 分裂 {len(report['splitPairs'])} 对"
             f" · 跨网铜组 {len(report['crossNetCopperBefore'])} → {len(report['crossNetCopperAfter'])}"]
    for field,label in (("mergedPairs","合并"),("splitPairs","分裂")):
        lines.extend(f"{label}   {a} ↔ {b}" for a,b in report[field])
    for field,label in (("padsAdded","新增端点"),("padsRemoved","删除端点")):
        lines.extend(f"{label}   {pin}" for pin in report[field])
    return lines


def intersects(shape,layer,rect):
    """Closed boundary. A via reserves the full outer disk, including its bore."""
    if layer not in shape["layers"]:
        return False
    points = shape["points"]
    if shape["kind"]=="pad":
        return all(points[0][i]<=rect[2][i] and rect[0][i]<=points[2][i] for i in (0,1))
    return any(geo.inside(p,rect) for p in points) or any(
        geo.segment_gap(a,b,c,d)<=shape["radius"]+1e-9
        for a,b in geo.edges(points) for c,d in geo.edges(rect))


def zone(result,name,layer,*bounds):
    try:
        require(layer in ("1","2"),"层 ID 必须为 1 或 2")
        x,y,u,v = (geo.number(float(val)) for val in bounds)
        require(x<u and y<v,"请依次填写左下、右上坐标")
    except (ValueError,TypeError,OverflowError):
        return dict(status="not_verified",reason="请填写铜层 1 或 2 和有效矩形 xmin ymin xmax ymax（mil）")
    out = dict(board=name,layer=int(layer),bounds=[x,y,u,v],unit="mil",hits=[])
    report = result["copper"].get(name)
    if not report or report["status"]!=VERIFIED:
        return dict(out,status="not_verified",reason="板名或双层铜几何未核实")
    rect = ((x,y),(u,y),(u,v),(x,v))
    for row in report["geometryChanges"]:
        for key in ("before","after"):
            shape = row[key]
            if shape and intersects(shape,int(layer),rect):
                out["hits"].append(dict(id=row["id"],side=key,kind=shape["kind"]))
    return dict(out,status="blocked" if out["hits"] else "clear")
