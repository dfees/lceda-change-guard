"""Resolve board identity and require a complete strict proof for every permission."""
from .value_proof import certify
from pathlib import Path
from .policy import compare, index, changed_fields, comparable, decode_record
from .native import Incomplete, fingerprint, require
from .impact import from_indexes

BAD = (KeyError, TypeError, ValueError, AttributeError, IndexError)


def boards(model):
    require(not model["readIssues"] and model["boardCrossCheck"]["status"] == "match"
            and not model["unassigned"]["schematics"], "板卡归属不明确或采集不完整。")
    result = {}
    seen = set()
    for b in model["boards"]:
        name = b["name"]
        uid = b["schematic"]["uuid"]
        require(name and uid and name not in result and uid not in seen, "板名或原理图身份重复。")
        result[name] = b
        seen.add(uid)
    require(result, "无可核验板卡。")
    return result


def value_proof(source, manifest, obj, page, bom):
    """Match a unique page-level Value to a device definition in this same file."""
    found = []
    for name in manifest:
        if Path(name).suffix.lower() != ".esch2":
            continue
        doc = None
        attrs = {}
        definitions = {}
        for line in (source.parent/name).read_text(encoding="utf-8-sig").splitlines():
            if "||" not in line:
                continue
            head = line.partition("||")[0]
            if '"DOCHEAD"' in head:
                _, doc = decode_record(line)
                continue
            if not doc:
                continue
            if doc.get("docType") == "DEVICE" and '"META"' in head:
                _, meta = decode_record(line)
                definitions.setdefault(doc["uuid"], []).append(meta.get("attributes", {}))
            if doc.get("docType") != "SCH_PAGE" or doc.get("uuid") != page:
                continue
            if '"ATTR"' not in head or obj["id"] not in line:
                continue
            header, data = decode_record(line)
            if header.get("type") == "ATTR" and data.get("parentId") == obj["id"]:
                attrs.setdefault(data["key"], []).append(data)
        if not attrs:
            continue
        def single(key):
            rows = attrs.get(key, [])
            require(len(rows) == 1, "图页属性缺失或重复。")
            return rows[0]
        require(single("Designator")["value"] == obj["designator"], "图页位号不符。")
        device = single("Device")["value"]
        value_row = single("Value")
        value = value_row["value"]
        inherited = value is None
        if inherited:
            entries = definitions.get(device, [])
            require(len(entries) == 1, "无法唯一确定器件库默认值。")
            value = entries[0]["Value"]
        require(value and value == obj["value"] == bom["Value"], "图页、器件读回与 BOM 不一致。")
        separate = any(row.get("value") not in ("", None, "={Value}")
                       for k in ("Name","Comment") for row in attrs.get(k, []))
        found.append(dict(value=value, inherited=inherited, zIndex=value_row.get("zIndex"),
                          independentComment=separate, deviceDigest=fingerprint(device)))
    require(len(found) == 1, "目标页或器件标识无法唯一定位。")
    return found[0]


def value_record_change(sources, manifests, ref, indexes, evidence):
    """Describe a single value record change only. Never turns a strict refusal into approval."""
    def relevant(files):
        return {name:sha for name,sha in files.items() if Path(name).suffix.lower() in (".esch2",".ecfg")}
    a,b = map(relevant, manifests)
    if a.keys() != b.keys():
        return None
    changed = [name for name in a if a[name] != b[name]]
    if len(changed)!=1 or not changed[0].lower().endswith(".esch2"):
        return None
    old,new = [(path.parent/changed[0]).read_text(encoding="utf-8-sig").splitlines() for path in sources]
    if len(old)!=len(new):
        return None
    diffs = [(x,y) for x,y in zip(old,new) if x!=y]
    if len(diffs)!=1:
        return None
    headers, values = zip(*(decode_record(line) for line in diffs[0]))
    if headers[0]!=headers[1] or headers[0].get("type")!="ATTR" or not headers[0].get("id"):
        return None
    for v,i,e in zip(values,indexes,evidence):
        if (v.get("key")!="Value" or v.get("parentId")!=i[1][ref]["id"] or "value" not in v
                or v["value"] != (None if e["inherited"] else e["value"])):
            return None
    if values[0].keys()!=values[1].keys():
        return None
    fields=sorted(k for k in values[0] if fingerprint(values[0][k])!=fingerprint(values[1][k]))
    if fields not in (["value"], ["value","zIndex"]):
        return None
    if "zIndex" in fields and not all(type(v["zIndex"]) is int for v in values):
        return None
    return fields


def inspect_board(models, pair, sources, manifests, ref, rule):
    indexes, blanks = [], []
    for model, board in zip(models, pair):
        missing = []
        indexes.append(index(dict(model, boards=[board]), evidence_gaps=missing))
        blanks.append(sorted(missing))
    left, right = indexes
    require(left[0] == right[0], "板卡或图页无法对应。")
    name = pair[0]["name"]
    info = dict(board=name, parts=[len(i[1]) for i in indexes], emptyValues=blanks,
                coverage="partial" if any(blanks) else "complete", target=None)
    matches = False
    separate = True
    boms = []
    if any(ref in i[1] for i in indexes):
        target = []
        for i in indexes:
            require(ref in i[1] and ref in i[2] and i[1][ref]["designator"] == ref,
                    "目标位号或 BOM 无法对应。")
            target.append(i[1][ref])
            boms.append(i[2][ref])
        require(all(target[0][k] == target[1][k] for k in ("id","uniqueId")), "目标身份变化。")
        evidence = [value_proof(src, files, part, i[3]["component",ref,"page"], bom)
                    for src,files,part,i,bom in zip(sources,manifests,target,indexes,boms)]
        require(evidence[0]["deviceDigest"] == evidence[1]["deviceDigest"], "目标器件库绑定发生变化。")
        matches = all(comparable(ref, v["value"]) == comparable(ref, rule[k])
                      for v,k in zip(evidence, ("before","after")))
        separate = any(v["independentComment"] for v in evidence)
        fields = value_record_change(sources, manifests, ref, indexes, evidence) if matches else None
        info["target"] = dict(ref=ref, evidence=evidence, matches=matches, sourceFields=fields,
                              changed=evidence[0]["value"] != evidence[1]["value"])
    selected = not rule.get("board") or rule["board"] == name
    changes = changed_fields(left,right,ref,matches and selected,separate,boms)
    if selected and rule.get("board") and info["target"] and not matches:
        changes.append(dict(area="component", ref=ref, field="目标未达 · 需 " + rule["after"],
                            before=target[0]["value"], after=target[1]["value"], classification="outside"))
    info["inScope"] = selected and bool(info["target"])
    for row in changes:
        row["board"] = name
    info["impact"] = from_indexes(left, right)
    return info, changes


def review(left, right, sources, manifests, rule):
    try:
        strict = compare(left, right, sources, manifests, rule)
    except BAD as err:
        reason = str(err) if isinstance(err, Incomplete) else "证据结构不完整。"
        strict = dict(decision="not_verified",reason=reason)
    findings = []
    details = []
    errors = []
    try:
        require(len(sources) == len(manifests) == 2, "缺少输入。")
        a,b = boards(left),boards(right)
        require(a.keys() == b.keys(), "板卡无法对应。")
        for name in sorted(a):
            try:
                info, rows = inspect_board((left,right),(a[name],b[name]),sources,manifests,rule["ref"],rule)
                details.append(info)
                findings.extend(rows)
            except BAD as err:
                errors.append(name + " · " + (str(err) if isinstance(err,Incomplete) else "缺少图页或网络证据"))
    except BAD as err:
        errors.append(str(err) if isinstance(err,Incomplete) else "缺少采集信息")
    requested = rule.get("board")
    targets = [i for i in details if i["target"]]
    selected = [i for i in targets if i["inScope"]]
    ambiguous = not requested and len(targets) > 1
    if ambiguous:
        errors.append("多块板含同名位号，请指定完整板名。")
    if not selected:
        errors.append("未核实指定板和目标位号。")
    outside = [r for r in findings if r["classification"] == "outside"]
    if (strict["decision"] == "not_verified" and not errors and not outside
            and len(details) == 1 and len(selected) == 1 and selected[0]["target"]["sourceFields"]):
        try:
            proof = certify((left,right), sources, manifests, selected[0], findings)
        except BAD as err:
            errors.append(str(err) if isinstance(err, Incomplete) else "无法确认完整的器件库和图页证据。")
        else:
            info = selected[0]
            info["coverage"] = "verified_delta"
            target = info["target"]
            detail = "，层序变化已单列" if "zIndex" in proof["sourceFields"] else ""
            strict = dict(decision="allowed", strictProof=proof, targetMatched=True,
                          reason=f"仅许可改值。{len(proof['unchangedValueless'])} 个无值器件前后一致{detail}。",
                          actual=[v["value"] for v in target["evidence"]], outsideRefs=[],
                          remainingSourceIdentical=False, remainingSourceEquivalent=True,
                          sourceEncodingDifferences=proof["sourceFields"][1:], comparedParts=info["parts"][0])
    # Partial evidence cannot confer permission, even on an apparently correct target.
    if strict["decision"] != "allowed" or errors or outside:
        for r in findings:
            if r["classification"] == "permitted":
                r["classification"] = "observed"
    result = dict(strict,strictDecision=strict["decision"],strictReason=strict["reason"],
                  boardEvidence=details,reviewGaps=errors,ambiguousTarget=ambiguous,
                  scopedTargetMatched=(selected[0]["target"]["matches"]
                                       if len(selected)==1 and not ambiguous else None))
    if requested and not selected:
        result.update(decision="not_verified", reason="未能确认指定板及位号，请核对板名和证据。")
        for r in findings:
            r["classification"] = "observed"
    elif outside:
        reason = "发现许可外变化，请查看红色行和影响分析。"
        if requested and selected and not selected[0]["target"]["matches"]:
            reason = "指定板未按要求改值。"
            if any(not item["inScope"] and item["target"]["changed"] for item in targets):
                reason += "另一块板的同名器件被改动。"
        result.update(decision="blocked", reason=reason,
                      outsideRefs=sorted({r["ref"] for r in outside}))
    elif errors and strict["decision"] == "allowed":
        result.update(decision="not_verified",reason=errors[0])
    elif strict["decision"] == "not_verified" and details:
        result["reason"] = errors[0] if errors else "已列出实际变化，完整许可尚未核实。"
        if not errors and len(details) == 1 and selected[0]["target"]["sourceFields"]:
            result["reason"] = "目标改值吻合，仅该值记录变化。仍有空值证据待核。"

    if details:
        result["changes"] = findings
    return result
