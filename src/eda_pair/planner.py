"""Whole-request planning. Only validated, source-bound steps reach the read-only router."""
import json
import re
from time import perf_counter
from . import spoken
from .native import Incomplete, fingerprint, require
from .policy import unique_fields

from .relay import prompt

EXTRA = {
    "铜层":r"(?:请)?(?:检查|核对|查看)(?:PCB)?铜层(?:物理)?连通(?:性)?",
    "PCB":r"(?:请)?(?:检查|核对|查看)PCB(?:变化|差异|改动)",
    "影响":r"(?:请)?(?:分析|推演|评估)(?:改版|改动|故障)影响",
    "DRC":r"(?:请)?(?:检查|核对|查看)原理图DRC",
}


def grammar(text):
    # Shape and source lexemes only. The model chooses tools and binds values.
    def fmt(items):
        return " | ".join(json.dumps(json.dumps(w,ensure_ascii=False),ensure_ascii=False) for w in items)
    rules,names=[],[]
    for i,clause in enumerate(split(text)):
        words=sorted(set(re.findall(r"[a-zA-Z0-9_+#µμΩ./-]+",clause.split("::")[-1])))
        vals=[w for w in words if w[0].isdigit()] or ["?"]
        refs=[w for w in words if not w[0].isdigit()] or ["?"]
        names.append('"[" '+fmt([clause])+' "," '+f"step{i}"+' "]"')
        rules.extend([
            f"step{i} ::= "+r'"[\"改值\"," '+f"ref{i} "+r'",{\"从\":" '+f"old{i} "+r'",\"到\":" '+f"val{i} "+r'"}]" | "[\"保护\"," '+f"obj{i} "+r'"]" | "[\"铜层\"]" | "[\"PCB\"]" | "[\"影响\"]" | "[\"DRC\"]" | "[\"澄清\"]"',
            f"ref{i} ::= "+fmt(refs),f"obj{i} ::= "+fmt(sorted(set(refs+["SWD","电源网络","其他"]))),
            f"val{i} ::= "+fmt(vals),f"old{i} ::= "+fmt([""]+vals)])
    return 'root ::= "[" '+' "," '.join(names)+' "]"\n'+"\n".join(rules)


def local(text):
    return spoken.generate(prompt(text),grammar(text),384)


def split(text):
    require(type(text) is str and len(text)<=500,"请缩短需求。")
    parts=spoken.split(re.sub(r"(?:同时|并且|然后|并(?=检查|分析|核对|评估))","，",text))
    require(all(s.isprintable() and len(s)<=150 for s in parts),"单项格式异常或过长。")
    return parts


def grounded(raw):
    board,sep,body=raw.partition("::")
    if not sep:
        board,body="",raw
    require(not sep or board.strip() and "::" not in body,"需要完整板名。")
    body=body.strip()
    for label,pat in EXTRA.items():
        if re.fullmatch(pat,body):
            require(not board,"附加检查核对全工程，不能指定局部范围。")
            return [label],""
    kind,ref,line=spoken.literal(body)
    if kind=="改值":
        lhs,new=line.split(" 改为 ")
        step=[kind,ref,{"从":lhs.partition(" 从 ")[2],"到":new}]
    else:
        obj=line.rsplit(" ",1)[-1]
        obj={"保护电源网络":"电源网络","其他不变":"其他","保护 SWD 接口":"SWD"}.get(line,obj)
        step=[kind,obj]
    return step,board+sep+line


def validate(text,reply):
    parts=split(text)
    require(type(reply) is str and len(reply)<=8192,"返回为空或过长。")
    steps=json.loads(reply,object_pairs_hook=unique_fields)
    require(type(steps) is list and len(steps)==len(parts),"模型漏项或增加了任务。")
    rows,seen=[],set()
    for i,(raw,step) in enumerate(zip(parts,steps),1):
        wanted,line=grounded(raw)
        require(step==[raw,wanted],f"第 {i} 项工具、目标或数值与原文不符。")
        step=step[1]
        key=(raw.partition("::")[0].strip() if "::" in raw else "",step[1] if line else step[0])
        require(key not in seen,"目标重复或存在冲突，请拆开核实。")
        seen.add(key)
        rows.append(dict(source=raw,task=step,proposal=line))
    return rows


def plan(text,provider=None):
    started=perf_counter()
    meta=dict(writeback=False,executed=False)
    try:
        parts=split(text)
        for i,raw in enumerate(parts,1):
            try:
                grounded(raw)
            except Incomplete as exc:
                return dict(meta,status="clarify",index=i,reason=str(exc))
        info=provider or local_provider()
        meta.update(platform=info.platform,model=info.model,revision=info.revision,
                    requestHash=fingerprint(text),promptHash=fingerprint(prompt(text)))
        try:
            answer=info.complete(prompt(text)) if provider else local(text)
        except Exception:
            return dict(meta,status="not_verified",reason="规划模型调用失败或超时。")
        meta["elapsedMs"]=round(1000*(perf_counter()-started))
        rows=validate(text,answer)
        return dict(meta,status="draft",rows=rows,planHash=fingerprint([text,rows]))
    except Incomplete as exc:
        return dict(meta,status="not_verified",reason=str(exc))
    except (ValueError,TypeError,RecursionError,OverflowError):
        return dict(meta,status="not_verified",reason="模型未返回合规计划。")


def local_provider():
    from .providers import local as pinned
    return pinned()
