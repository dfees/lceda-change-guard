"""Rebuild read-only views from a fully verified run; never change the permission."""
from .recheck import restore
from .native import EVIDENCE, fingerprint, require
from .effects import analyze
from .fault_review import infer
from .board_view import locate_boards
from .pcb_review import compare
from .review import boards
from .locator import locate
from .priorities import priorities
from .net_trace import trace_all, traced_refs
from .module_risk import rank_objects


def build(tag,before,after,requested=None):
    report,models=restore(tag,before,after,requested)
    require(report.get("changes") and not report.get("reviewGaps"),"原理图证据不全或没有可定位的差异。")
    notes=analyze(report,models)
    pcb=locate_boards(report,models,EVIDENCE)
    comparison=compare(pcb,set(boards(models[0])) | set(boards(models[1])))
    from .copper_guard import audit
    audit(comparison,pcb)
    raw={k:v for k,v in report.items() if not k.startswith("_")}
    raw["origin"]="native_current"
    groups={}
    for i,r in enumerate(report["changes"]):
        k=r["board"],r["ref"]
        item=groups.setdefault(k,dict(board=k[0],ref=k[1],rows=[],outside=False,hints=[]))
        item["rows"].append(i)
        item["outside"]|=r["classification"]=="outside"
    for _,r,title in priorities(report):
        groups[r["board"],r["ref"]]["hints"].append(title)
    objects=sorted(groups.values(),key=lambda g:(not g["outside"],g["board"],g["ref"]))
    traces=trace_all(report,models,objects)
    try:
        sheets=locate(raw,EVIDENCE,traced_refs(traces))
    except (ValueError,TypeError,KeyError,AttributeError,OSError,RuntimeError,IndexError):
        sheets={}
    risks=rank_objects(report,objects,traces,notes,pcb)
    ordered={(g["board"],g["ref"]):g for g in objects}
    objects=[ordered[v["board"],v["ref"]] for v in risks]
    impacts=[infer(v,traces[v["board"],v["ref"]],notes) for v in risks]
    return dict(pcbComparison=comparison,report=report,impacts=impacts,effects=notes,pcb=pcb,sheets=sheets,objects=objects,traces=traces,risks=risks,
                sourceHash=fingerprint(raw))


def for_object(bundle,g):
    return [n for n in bundle["effects"] if n["board"]==g["board"] and g["ref"] in n["refs"]]


def placement(bundle,g,role):
    side=bundle["pcb"][role]
    board=side["boards"].get(g["board"],{})
    reason="本次未采集 PCB" if side["status"]=="not_collected" else "缺少匹配的 PCB 定位证据"
    return board.get("points",[]),board.get("marks",{}).get(g["ref"],dict(status="not_verified",reason=reason))


def pin_text(pin):
    state={"same_label":"同名","different_label":"网名不同","not_verified":"未验证"}[pin["status"]]
    return f"{pin['number']} 脚   {pin['schematic'] or '—'}  /  {pin['pcb'] or '—'}   ·   {state}"


def map_points(points,point,width,height,pad=24):
    xs,ys=zip(*points)
    cx,cy=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
    scale=min(max(width-2*pad,1)/max(1,max(xs)-min(xs)),max(height-2*pad,1)/max(1,max(ys)-min(ys)))
    def transform(p):
        return round(width/2+(p[0]-cx)*scale,2),round(height/2-(p[1]-cy)*scale,2)
    return list(map(transform,points)),transform(point)
