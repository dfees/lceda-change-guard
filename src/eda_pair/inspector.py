"""Plain text evidence for the local inspector. No raw file paths."""
def text(value):
    if value is None:
        return "—"
    if value == "":
        return "（空）"
    if isinstance(value, (dict,list)):
        return "结构化证据，详见本地结果"
    return str(value).replace("\n"," ")


def swap_pair(info):
    """Describe a pure two-pin exchange once instead of four overlapping labels."""
    direct = [p for p in info["affected"] if p["before"] != p["after"]]
    if len(direct) == 2:
        a,b = direct
        if a["before"] and a["after"] and (a["before"], a["after"]) == (b["after"], b["before"]):
            return f"{a['ref']}.{a['pin']} ↔ {b['ref']}.{b['pin']}   ·   {a['before']} / {a['after']}"
    return None


def overview(report):
    result = ["原理图逻辑连接 · 不证明 PCB 铜线导通", report["reason"]]
    if report.get("strictReason"):
        result.append("严格检查 · " + report["strictReason"])
    result.extend(report.get("reviewGaps",[]))
    for board in report.get("boardEvidence",[]):
        result.extend(["", "▍" + board["board"] + ("   ·   许可目标" if board["inScope"] and not report.get("ambiguousTarget") else "   ·   核对范围")])
        result.append("器件数   %s → %s" % tuple(board["parts"]))
        if board["target"]:
            t = board["target"]
            a,b = t["evidence"]
            result.append(f"{t['ref']}   {a['value']} → {b['value']}   ·   器件与 BOM 一致")
            if a["inherited"] or b["inherited"]:
                result.append("值来源   " + " → ".join("内嵌器件库默认值" if v["inherited"] else "图页显式值" for v in (a,b)))
            if t.get("sourceFields"):
                result.append("源图对照   仅目标 Value 记录变化" +
                              (f"（含层序 {a['zIndex']} → {b['zIndex']}）" if "zIndex" in t["sourceFields"] else ""))
        if board.get("coverage") == "verified_delta":
            proof = report["strictProof"]
            result.append("已逐件核对 · 图页和内嵌器件库均未定义 Value，器件身份、BOM、引脚及源记录未改。")
            result.append("无值器件   " + ("、".join(proof["unchangedValueless"]) or "无"))
        elif any(board["emptyValues"]):
            result.append("未填写值的器件   改前 %s 个，改后 %s 个。未以空值作通过依据。" % tuple(map(len,board["emptyValues"])))
        info = board["impact"]
        result.append(f"共同端点的同网关系   减少 {info['lostCommonPairs']} 对，增加 {info['gainedCommonPairs']} 对")
        result.append(f"导出端点   新增 {info['newlyInExport']} 个，移除 {info['noLongerInExport']} 个")
        for old,new in info["renames"]:
            result.append(f"仅改名   {old} → {new}")
        swap = swap_pair(info)
        if swap:
            result.append("两个引脚交换网络   " + swap)
        else:
            for old,new in info["splits"]:
                result.append(f"分裂   {old} → " + " / ".join(new))
            for new,old in info["merges"]:
                result.append("合并   " + " / ".join(old) + " → " + new)
        direct = [p for p in info["affected"] if p['before']!=p['after']]
        peers = [p for p in info["affected"] if p['before']==p['after']]
        result.append(f"直接变更 {len(direct)} 脚，网络名未变但同网成员变化 {len(peers)} 脚（含地网等共享节点）")
        for p in direct + peers[:12]:
            page = p.get("afterPage") or p.get("beforePage")
            result.append(f"  {page}  ·  {p['ref']}.{p['pin']}    {text(p['before'])} → {text(p['after'])}    同网对象 −{p['lostPeers']} / +{p['gainedPeers']}")
        if len(peers)>12:
            result.append("仅列前 12 个间接受影响引脚，完整列表见本地结果。")
    return "\n".join(result)
