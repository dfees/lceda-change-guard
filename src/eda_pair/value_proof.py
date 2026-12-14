"""Additional strict evidence for inherited values and devices without a Value field."""
from collections import defaultdict
from pathlib import Path
from .native import c, fingerprint, require
from .policy import decode_record, index


def records(lines):
    for line in lines:
        # Some wire segment headers have an empty payload, not a component record.
        if line.endswith("|||") and line.startswith('{"type":"LINE",'):
            continue
        yield decode_record(line)


def source_index(source, files):
    pages, definitions = {}, {}
    for name, sha in files.items():
        if Path(name).suffix.lower() not in (".esch2", ".ecfg"):
            continue
        file = source.parent / name
        require(c.sha256(file) == sha, "源图或配置文件已变化。")
        if file.suffix.lower() != ".esch2":
            continue
        doc = {}
        for header, body in records(file.read_text(encoding="utf-8-sig").splitlines()):
            kind = header["type"]
            if kind == "DOCHEAD":
                doc = body
                if doc["docType"] == "SCH_PAGE":
                    require(doc["uuid"] not in pages, "原理图页重复。")
                    pages[doc["uuid"]] = (name, {}, defaultdict(dict))
                elif doc["docType"] == "DEVICE":
                    key = (name, doc["uuid"])
                    require(key not in definitions, "器件库定义重复。")
                    definitions[key] = None
                continue
            if doc.get("docType") == "DEVICE" and kind == "META":
                key = name, doc["uuid"]
                require(definitions[key] is None and isinstance(body["attributes"], dict), "器件库元数据无法核实。")
                definitions[key] = body["attributes"]
            if doc.get("docType") != "SCH_PAGE":
                continue
            _, objects, attrs = pages[doc["uuid"]]
            if kind == "COMPONENT":
                require(header["id"] not in objects, "原始器件重复。")
                objects[header["id"]] = body
            elif kind == "ATTR" and body["key"] in ("Value","Device","Designator","Symbol","Name","Comment"):
                fields = attrs[body["parentId"]]
                require(body["key"] not in fields, "同一对象的字段重复。")
                fields[body["key"]] = (header, body)
    return pages, definitions


def prove_side(model, source, files, ref):
    gaps = []
    data = index(model, evidence_gaps=gaps)
    _, parts, bom, facts = data
    require(ref not in gaps and ref in parts and ref in bom, "授权目标缺少值或 BOM。")
    pages, library = source_index(source, files)
    require(set(pages) == set(data[0][3]), "原始图页与读取清单不一致。")
    proofs = {}
    for key in [ref] + gaps:
        part = parts[key]
        uid = facts["component", key, "page"]
        name, objects, attributes = pages[uid]
        oid = part["id"]
        obj, fields = objects[oid], attributes[oid]
        require(fields["Designator"][1]["value"] == key and not obj.get("attrs"), "器件归属或内嵌覆盖不明确。")
        device = fields["Device"][1]["value"]
        symbol = fields["Symbol"][1]["value"]
        lib = library[name, device]
        require(device and symbol and lib and lib.get("Symbol") == symbol and lib.get("Footprint")
                and part["footprint"], "库符号或封装证据不足。")
        identity = fingerprint([uid, oid, part["uniqueId"], device, lib, obj, part["footprint"]])
        if key != ref:
            require("Value" not in fields and "Value" not in lib and part["value"] is None
                    and bom[key]["Value"] == "", "未证明非目标器件原本没有定义数值。")
            # No. is the generated row number. Quantities and membership were validated by index().
            row = {k:v for k,v in bom[key].items() if k != "No."}
            proofs[key] = fingerprint([identity, fields, dict(part, pins=facts["component",key,"pins"]), row])
        else:
            header, row = fields["Value"]
            effective = lib.get("Value") if row["value"] is None else row["value"]
            require(effective and effective == part["value"] == bom[key]["Value"], "实际值证据不一致。")
            target = (identity, name, header, row)
    return proofs, target


def certify(models, sources, manifests, info, changes):
    """Only a single target record may differ. Other documents and controls stay strict."""
    target = info["target"]
    ref = target["ref"]
    fields = target["sourceFields"]
    require(target["matches"] and fields and changes and
            all(r["ref"] == ref and r["classification"] in ("permitted","derived") for r in changes)
            and {("component","value"),("bom","Value")} <= {(r["area"],r["field"]) for r in changes},
            "变更范围或目标未核实。")
    left, right = [prove_side(m, s, f, ref) for m,s,f in zip(models,sources,manifests)]
    require(left[0] == right[0] and left[1][:3] == right[1][:3], "原始无值器件或目标身份已变化。")
    before, after = left[1][-1], right[1][-1]
    require(before.keys() == after.keys() and
            sorted(k for k in before if fingerprint(before[k]) != fingerprint(after[k])) == fields,
            "实际改动不在所核实的目标字段。")
    # Restrict the editor's ordering adjustment to a non-positioned inherited attribute.
    if "zIndex" in fields:
        require(before["value"] is None and after["value"] and before["zIndex"] >= 0
                and after["zIndex"] == before["zIndex"] + 1 and
                all(k in before and before[k] is None for k in ("x","y","rotation","valueVisible","keyVisible")),
                "层序变化超出已验证的隐藏属性范围。")
    return dict(method="single_record_v1", unchangedValueless=sorted(left[0]),
                identitySha256=fingerprint(left[0]), sourceFields=fields,
                zIndex=[before.get("zIndex"),after.get("zIndex")],
                inheritedBefore=before["value"] is None)
