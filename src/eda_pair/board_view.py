"""Reference-only PCB centers and assigned pad names. No routing or approval logic."""
from collections import Counter, defaultdict
from pathlib import Path
import json

from eda_snapshot.reader import board_identity
from eda_snapshot.normalize import with_children, objects
from .native import c, evidence, fingerprint, require
from .locator import number, net_map
from .policy import decode_record, unique_fields
from .review import boards


from .pcb_review import RECORDS, inventory


def read_centers(paths, wanted, records=None):
    centers={}
    for path in paths:
        current=None
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            head=json.loads(line.partition("||")[0],object_pairs_hook=unique_fields)
            if head["type"]=="DOCHEAD":
                _,body=decode_record(line)
                current=None
                if body["docType"]=="PCB" and body["uuid"] in wanted:
                    require(body["uuid"] not in centers,"重复 PCB 文档。")
                    current=centers[body["uuid"]]={}
                    if records is not None:
                        data=records[body["uuid"]]=dict(parts={},**{k:[] for k in RECORDS})
            if current is not None and records is not None and head["type"] in RECORDS:
                _,body=decode_record(line)
                data[head["type"]].append(fingerprint([head.get("id"),body]))
            if current is None or head["type"]!="COMPONENT":
                continue
            _,body=decode_record(line)
            pid=head["id"]
            require(pid and pid not in current,"PCB 组件 ID 重复。")
            if records is not None:
                data["parts"][pid]=(body.get("angle"),body.get("layerId"))
            current[pid]=(body.get("attrs",{}).get("Unique ID"),number(body["x"]),number(body["y"]))
    return centers


def link_board(sch, pcb, positions, refs):
    require(pcb["status"]=="ok" and pcb["components"]["status"]=="ok","PCB 组件不可用。")
    components=pcb["components"]["items"]
    sch_parts=[p for page in sch["pages"] for p in page["components"]["items"] if p["type"]=="part"]
    counts=[Counter(p.get("uniqueId") for p in ps) for ps in (components,sch_parts)]
    ids=Counter(p["id"] for p in components)
    nets=net_map(sch)
    marks={}
    for ref in sorted(refs):
        lhs=[p for p in sch_parts if p.get("designator")==ref]
        rhs=[p for p in components if p.get("designator")==ref]
        item=marks[ref]=dict(status="not_verified")
        if not lhs or not rhs:
            item["reason"]="此侧原理图无该位号" if not lhs else "本板 PCB 未找到同位号"
            continue
        if len(lhs)!=1 or len(rhs)!=1:
            item["reason"]="位号重复，未定位"
            continue
        a,b=lhs[0],rhs[0]
        uid=a.get("uniqueId")
        pos=positions.get(b["id"])
        if not (a.get("includeInPcb") is True and uid and uid==b.get("uniqueId") and
                all(x[uid]==1 for x in counts) and ids[b["id"]]==1 and pos and pos[0]==uid):
            item["reason"]="未核实器件身份、PCB 归属或定位坐标"
            continue
        item.update(status="located",point=list(pos[1:]),pins=[])
        pads=b.get("pads",{})
        if pads.get("status")!="ok":
            item["padStatus"]="not_verified"
            continue
        mapping=defaultdict(list)
        for pad in pads["items"]:
            if pad.get("parentId")!=b["id"] or not pad.get("number") or not pad.get("id"):
                mapping.clear()
                break
            mapping[str(pad["number"])].append(pad)
        group=Counter(p.get("id") for p in pads["items"])
        for pin in a["pins"]["items"]:
            n=str(pin["number"])
            candidates=mapping.get(n,[])
            old=nets.get((ref,n))
            new=None
            if len(candidates)==1 and group[candidates[0]["id"]]==1:
                new=candidates[0].get("net")
            status="not_verified" if not (old and new) else "same_label" if old==new else "different_label"
            item["pins"].append(dict(number=n,schematic=old,pcb=new,status=status))
        item["padStatus"]="names_only" if item["pins"] and all(
            t["status"]!="not_verified" for t in item["pins"]) else "not_verified"
    return dict(marks=marks,points=[list(p[1:]) for p in positions.values()])


def locate_side(folder, binding, model, requested):
    cap=folder/"capture"
    hashes=evidence.readlocal(cap/"capture.json")["files"]
    require(c.sha256(cap/"capture.json")==binding["nativeEvidenceSha256"],"取证记录不一致。")
    if "placement.json" not in hashes:
        return dict(status="not_collected",boards={})

    def checked(name):
        p=cap/name
        require(p.resolve(strict=True)==p and c.sha256(p)==hashes[name],"PCB 证据校验失败。")
        return evidence.readlocal(p)
    placement=checked("placement.json")
    tree=checked("api/tree.json")
    require(tree["uuid"]==model["project"]["uuid"]==placement["project"],"工程不匹配。")
    assigned=[b for b in tree["tree"] if b["itemType"]=="Board"]
    registry=tree["boardRegistry"]
    require(registry["status"]=="ok" and Counter(map(board_identity,assigned))==
            Counter(map(board_identity,registry["value"])),"板卡与原生注册表不符。")
    by_name=boards(model)
    require(len(assigned)==len(placement["boards"])==len(by_name)
            and {b["name"] for b in assigned}==set(by_name),"板卡集不匹配。")
    wanted=[b["pcb"]["uuid"] for b in assigned if b.get("pcb")]
    require(len(wanted)==len(set(wanted)),"PCB 归属不唯一。")
    files=evidence.readlocal(folder/"input-integrity.json")["beforeSha256"]
    require(fingerprint(files)==binding["manifestSha256"],"副本清单不一致。")
    paths=[]
    for name,h in files.items():
        if Path(name).suffix.lower()==".epcb2":
            path=folder/"isolated"/name
            require(path.resolve(strict=True)==path and path.is_relative_to(folder/"isolated") and
                    ".." not in path.parts and c.sha256(path)==h,"PCB 源记录已变化。")
            paths.append(path)
    records={}
    positions=read_centers(paths,wanted,records)
    out={}
    for i,(doc,pcb) in enumerate(zip(assigned,placement["boards"])):
        name,sch_id,pid=board_identity(doc)
        if not pid or pcb["status"]!="ok":
            continue
        sch=by_name[name]["schematic"]
        require(sch["uuid"]==sch_id and (name,sch_id,pid)==(pcb["name"],pcb["schematic"],pcb["pcb"]),
                "文档绑定不一致。")
        raw=checked(f"api/placement-{i}-pcb.json")
        require(fingerprint(with_children(raw["components"],"pads"))==fingerprint(pcb["components"]),
                "PCB 回包与归一化记录不一致。")
        out[name]=link_board(sch,pcb,positions[pid],requested.get(name,set()))
        try:
            out[name]["inventory"]=inventory(pcb,positions[pid],records[pid])
        except (ValueError,TypeError,KeyError,AttributeError):
            pass
        if pcb.get("copper")=="captured":
            packet=checked(f"api/placement-{i}-copper.json")
            if packet.get("ok") is True:
                doc=dict(uuid=pid,components=pcb["components"],pads=objects(raw.get("pads",{})))
                out[name].update(geometry=packet["value"],snapshot=dict(
                    project=dict(uuid=tree["uuid"]),boards=[dict(pcb=doc)]))
    return dict(status="reference_only" if out else "not_verified",boards=out)


def locate_boards(report,models,root):
    wanted=defaultdict(set)
    for r in report["changes"]:
        wanted[r["board"]].add(r["ref"])
    result={}
    for role,model,binding in zip(("before","after"),models,report["binding"],strict=True):
        try:
            result[role]=locate_side(root/report["run"]/role,binding,model,wanted)
        except (ValueError,TypeError,KeyError,AttributeError,OSError,RuntimeError,IndexError):
            result[role]=dict(status="not_verified",boards={})
    return result


def load_pair(tag,before,after,requested=None):
    """Common verified capture for both the standalone map and CLI."""
    from . import recheck
    from .pcb_review import compare
    report,models = recheck.restore(tag,before,after,requested)
    sides = locate_boards(report,models,recheck.EVIDENCE)
    names = set(boards(models[0])) | set(boards(models[1]))
    result = dict(compare(sides,names), origin="native_replay", run=tag,
                  captureHashes=[x["nativeEvidenceSha256"] for x in report["binding"]])
    from .copper_guard import audit
    return audit(result,sides),sides
