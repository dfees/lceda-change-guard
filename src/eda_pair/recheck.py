"""Recheck local, paired native captures. No EDA launch and no cached approval."""
import re
from .native import EVIDENCE, Incomplete, c, evidence, fingerprint, local_project, native_files, require
from .policy import permission
from .review import review
from .checklist import evaluate
from .locator import locate


def validate_side(folder, source, files, binding, checks):
    cap = folder/"capture"
    isolated = folder/"isolated"/source.name
    for p in (folder,cap,folder/"isolated",isolated):
        c.refuse_link(p)
    model = evidence.readlocal(cap/"project.json")
    native = evidence.verify_native(cap/"project.json", model, cap/"drc.json")
    meta = evidence.readlocal(folder/"session.json")
    integrity = evidence.readlocal(folder/"input-integrity.json")
    sid = meta["opened"]["sessionId"]
    require(sid and meta["closed"]["sessionId"] == sid and c.same_path(meta["opened"]["path"],isolated)
            and integrity["isolatedPathSha256"]==fingerprint(str(isolated))
            and integrity["selectedPathSha256"]==fingerprint(str(source))
            and files==integrity["beforeSha256"]==integrity["copyBeforeSha256"],
            "原路径、取证副本或工程内容已变化，请重新采集。")
    expected = dict(selectedPathSha256=fingerprint(str(source)), manifestSha256=fingerprint(files),
                    projectIdSha256=fingerprint(model["project"]["uuid"]), sessionSha256=fingerprint(sid),
                    nativeEvidenceSha256=c.sha256(cap/"capture.json"), pathAndSessionMatched=True,
                    inputUnchanged=True, sessionClosed=True)
    require(fingerprint(binding)==fingerprint(expected),"会话或快照校验不符。")
    require(native and all(row["status"] in ("pass","violation") for row in native)
            and checks==[dict(page=r["target"]["name"], status=r["status"],
                              ruleCount=r.get("ruleGroupCount")) for r in native],
            "缺少匹配的原生 DRC 证据。")
    return model


def restore(tag, before, after, requested=None, *, drawing=False):
    require(isinstance(tag,str) and re.fullmatch("[0-9a-f]{12}",tag),"请填写本机 12 位记录号。")
    root=EVIDENCE/tag
    c.refuse_link(EVIDENCE)
    c.refuse_link(root)
    report=evidence.readlocal(root/"result.json")
    require(report["run"]==tag and report["origin"]=="native_current" and report["writeback"] is False
            and report["scope"]=="schematic_only" and report["pcb"]=="out_of_scope"
            and report["wholeBoard"]=="not_verified" and len(report["binding"])==len(report["drc"])==2
            and len({b["sessionSha256"] for b in report["binding"]})==2,"记录来源或范围不符。")
    rule=report["permission"]
    require(permission(rule["ref"],rule["before"],rule["after"],rule.get("board",""))==rule and
            (requested is None or rule==requested),"记录中的许可与当前输入不符。")
    paths=[local_project(v) for v in (before,after)]
    require(not paths[0].samefile(paths[1]) and not any(p.parent.is_relative_to(q.parent)
            for p,q in (paths,paths[::-1])), "需要两个独立的工程目录。")
    files=[native_files(p) for p in paths]
    models=[validate_side(root/role,p,f,b,d) for role,p,f,b,d in zip(
        ("before","after"),paths,files,report["binding"],report["drc"])]
    result=review(*models,paths,files,rule)
    header={"run","scope","wholeBoard","pcb","decision","origin","writeback","permission","binding","drc"}
    require(set(report)==header|set(result) and fingerprint(result)==fingerprint({k:report[k] for k in result}),
            "现有规则无法重现原结论，请重新采集。")
    sheets={}
    if drawing and report.get("changes"):
        sheets=locate(report,EVIDENCE)
    require(files==[native_files(p) for p in paths] and report==evidence.readlocal(root/"result.json"),
            "复核期间文件发生变化。")
    return dict(report,origin="native_replay",_sheets=sheets),models


def recheck(tag, before, after, text, requested=None):
    base=dict(run=tag if re.fullmatch("[0-9a-f]{12}",tag) else None, origin="not_verified",
              writeback=False, wholeBoard="not_verified", pcb="out_of_scope", nativeRerun=False)
    try:
        report,models=restore(tag,before,after,requested)
        base.update(origin="native_replay", primary=report["decision"], permission=report["permission"],
                    drc=report["drc"], captureHashes=[b["nativeEvidenceSha256"] for b in report["binding"]])
        checks=evaluate(text,models)
        return dict(base,**checks)
    except Incomplete as e:
        reason=str(e)
    except Exception:
        reason="未能核对本地记录、输入或原生证据。请确认原路径并重新采集。"
    return dict(base,status="not_verified",incomplete=True,items=[],reason=reason)
