"""Route only validated requests over already bound native captures."""
import json
from . import planner, recheck, requirements
from .native import fingerprint, require, Incomplete
from .board_view import load_pair
from .effects import analyze
from .copper_guard import VERIFIED, topology
from .checklist import amount


def schedule(text,draft):
    require(draft.get("status")=="draft" and draft["requestHash"]==fingerprint(text),
            "输入已变更，请重新规划。")
    rows=draft["rows"]
    answer=json.dumps([[r["source"],r["task"]] for r in rows],ensure_ascii=False)
    require(rows==planner.validate(text,answer) and draft["planHash"]==fingerprint([text,rows]),
            "计划有变，请重新规划。")
    tools=[]
    for row in rows:
        key="清单" if row["proposal"] else row["task"][0]
        if key not in tools:
            tools.append(key)
    return tools,"\n".join(r["proposal"] for r in rows if r["proposal"])


def dispatch(tag,before,after,text,draft,requested=None):
    out=dict(status="not_verified",executed=[],writeback=False,nativeRerun=False,wholeBoard="not_verified")
    try:
        tools,clauses=schedule(text,draft)
        report,models=recheck.restore(tag,before,after,requested)
        require(not report.get("reviewGaps") and not report.get("ambiguousTarget"),
                "原取证有缺口或位号歧义。")
        out.update(run=tag,planHash=draft["planHash"],primary=report["decision"],
                   captureHashes=[x["nativeEvidenceSha256"] for x in report["binding"]])
        if clauses:
            preview=requirements.run(tag,before,after,clauses,None,report["permission"])
            require(preview["status"]=="preview",preview.get("reason","无法核对原要求。"))
            for entry in preview["plan"]:
                if entry["kind"]=="改值":
                    require(amount(entry["key"],entry["old"])==amount(entry["key"],entry["baseline"]),
                            "用户旧值与基线不符，请重新核对。")
        pending=[]
        pcb=None
        for key in tools:
            if key=="清单":
                data=requirements.run(tag,before,after,clauses,preview["token"],report["permission"])
                status=data["status"]
            elif key=="DRC":
                data=report["drc"]
                status="matched" if all(r["status"]=="pass" for role in data for r in role) else "violated"
            elif key=="影响":
                data=analyze(report,models)
                status="advisory" if data else "not_verified"
            elif key in ("PCB","铜层"):
                if pcb is None:
                    pcb=load_pair(tag,before,after,report["permission"])[0]
                    require(pcb["captureHashes"]==out["captureHashes"],"铜层证据已变更。")
                if key=="PCB":
                    data=dict(rows=pcb["rows"],gaps=pcb["gaps"])
                    status={"unchanged":"matched","changed":"changed","not_verified":"not_verified"}[pcb["status"]]
                else:
                    data=pcb["copper"]
                    status="not_verified"
                    if pcb["physicalConnectivity"]==VERIFIED:
                        status="changed" if any(any(r[k] for k in ("mergedPairs","splitPairs","padsAdded",
                            "padsRemoved","crossNetCopperAfter")) for r in data.values()) else "matched"
            else:
                raise Incomplete("未知任务。")
            pending.append(dict(tool=key,status=status,data=data))
        end,_=recheck.restore(tag,before,after,report["permission"])
        require(end["binding"]==report["binding"],"验收期间证据已变化。")
        states={r["status"] for r in pending}
        status=("not_verified" if "not_verified" in states or report["decision"]=="not_verified"
                else "review" if states & {"violated","changed"} or report["decision"]=="blocked"
                else "completed")
        out.update(status=status,executed=pending)
    except Incomplete as exc:
        out["reason"]=str(exc)
    except Exception:
        out["reason"]="计划或本机证据无法核验，已停止。"
    return out


def describe(result):
    yield {"not_verified":"未验证","review":"需要复核","completed":"所选任务已完成"}[result["status"]]
    if result.get("reason"):
        yield result["reason"]
    if result.get("primary"):
        yield "原单项判定 · "+requirements.PRIMARY[result["primary"]]+"　未写入，未重跑 DRC，整板未验证"
    for item in result["executed"]:
        key,data=item["tool"],item["data"]
        state={"changed":"有差异","advisory":"条件推演",**requirements.LABEL}[item["status"]]
        yield f"\n{key} · {state}"
        if key=="清单":
            yield from requirements.describe(data)
        elif key=="铜层":
            for name,r in data.items():
                yield name+"　"+"\n".join(topology(r))
        elif key=="影响":
            for note in data:
                yield " / ".join([note["board"],note["fact"],note["interpretation"],note["check"]])
        elif key=="PCB":
            yield f"记录变化 {len(data['rows'])} 项，证据缺失 {len(data['gaps'])} 板。详见 PCB 对照。"
        elif key=="DRC":
            for label,side in zip(("改前","改后"),data):
                yield label+"　"+"、".join(r["page"]+" "+r["status"] for r in side)
