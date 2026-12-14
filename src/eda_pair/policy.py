"""Deterministic single-value permission over schematic facts and native source records."""
from decimal import Decimal
import json
from pathlib import Path
import re

from .native import Incomplete, fingerprint, require
from eda_review.inventory import data_items, read_bom


def comparable(ref, value):
    require(isinstance(value, str) and 0 < len(value.strip()) <= 96 and value.isprintable(),
            "许可值须为单行非空文本。")
    value = value.strip()
    if not re.fullmatch(r"R\d+[A-Z]*", ref):
        return value
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kKM]?)\s*(?:Ω|Ω|[oO][hH][mM][sS]?|[rR])?", value)
    require(match is not None, "电阻值请用数字及 Ω、kΩ 或 MΩ，避免含义不明的单位。")
    return Decimal(match[1]) * {"":1, "K":1000, "k":1000, "M":1000000}[match[2]]


def permission(ref, old, new, board=""):
    ref = ref.strip().upper()
    require(re.fullmatch(r"[A-Z]{1,12}\d{1,10}[A-Z]{0,3}", ref), "请填写一个明确的器件位号。")
    require(comparable(ref, old) != comparable(ref, new), "旧值和新值相同，请核对许可。")
    require(isinstance(board, str) and len(board) <= 100 and (not board or board.isprintable()), "板名必须为单行文本。")
    result = {"ref":ref, "before":old.strip(), "after":new.strip()}
    if board.strip():
        result["board"] = board.strip()
    return result


def rows(node):
    try:
        return data_items(node, "schematic")
    except ValueError as err:
        raise Incomplete("原理图对象、引脚或网表读取不完整。") from err


def index(model, *, evidence_gaps=None):
    require(not model["readIssues"] and model["boardCrossCheck"]["status"] == "match"
            and len(model["boards"]) == 1 and not model["unassigned"]["schematics"],
            "需要一个明确的板卡和完整的原理图。")
    board, = model["boards"]
    sch = board["schematic"]
    require(sch["status"] == "ok" and sch["uuid"] and sch["pages"], "原理图未就绪。")
    facts, parts, pages = {}, {}, {}
    for page in sch["pages"]:
        uid = page["uuid"]
        require(uid and uid not in pages, "原理图页标识缺失或重复。")
        require(page.get("name"), "原理图页名称缺失。")
        pages[uid] = page["name"]
        for obj in rows(page["components"]):
            oid = obj["id"]
            require(oid and obj.get("type"), "原理图对象标识缺失。")
            pins = rows(obj["pins"])
            require(all(p.get("id") and "number" in p for p in pins), "引脚证据缺失。")
            ref = obj.get("designator")
            if obj["type"] == "part":
                require(ref and obj["uniqueId"] and "value" in obj and "includeInBom" in obj,
                        "器件位号、标识或数值字段缺失。")
                require(type(obj["includeInBom"]) is bool and pins and all(pin["number"] for pin in pins)
                        and len({pin["id"] for pin in pins}) == len(pins), "器件 BOM 标志或引脚证据不完整。")
                require(ref.upper() not in parts, "位号重复，无法唯一定位。")
                parts[ref.upper()] = obj
            else:
                ref = oid
            for key, value in obj.items():
                locator = ("component", ref, key)
                require(locator not in facts, "原理图对象定位重复。")
                if key == "pins":
                    value = {**value, "items": sorted(pins, key=fingerprint)}
                facts[locator] = value
            facts["component", ref, "page"] = uid
    require(parts and len({p["uniqueId"] for p in parts.values()}) == len(parts),
            "器件唯一标识缺失或重复。")
    exports = sch["exports"]
    require(len(exports) == len(pages) and {e["activePageUuid"] for e in exports} == set(pages),
            "导出未覆盖全部图页。")
    canvas = {}
    for ref, obj in parts.items():
        for pin in rows(obj["pins"]):
            key = ref, str(pin["number"])
            require(key not in canvas, f"{ref} 的引脚 {key[1]} 无法唯一定位。")
            canvas[key] = {"pageUuid": facts["component", obj["designator"], "page"],
                           "componentId": obj["id"], "pinId": pin["id"]}
    for item in exports:
        nets = rows(item["netlist"])
        cross = item["netlistCrossCheck"]
        points = [conn for net in nets for conn in net["connections"]]
        require(nets and all(n.get("name") and n["connections"] for n in nets)
                and item["netlist"]["exportedComponentCount"] == len(parts)
                and cross["status"] == "match" and cross["jlcEdaCount"] == cross["protel2Count"] == len(points)
                and not cross["onlyJlcEda"] and not cross["onlyProtel2"]
                and len({(p["sourceComponentId"], p["sourcePinId"]) for p in points}) == len(points)
                and all(p["canvasMatch"] == "matched" and p["sourceComponentId"] and p["sourcePinId"]
                        and p["number"] and p["designator"].upper() in parts for p in points),
            "网表与引脚对应关系无法核实。")
        seen = set()
        for point in points:
            key = point["designator"].upper(), str(point["number"])
            require(key not in seen and key in canvas and point.get("canvasCandidates") == [canvas[key]],
                    f"{key[0]} 引脚 {key[1]} 的位号、图页或器件标识矛盾。")
            seen.add(key)
        require(len({net["name"] for net in nets}) == len(nets), "存在重复网络名称。")
        canonical = [{**net, "connections": sorted(net["connections"], key=fingerprint)} for net in nets]
        facts["netlist", item["activePageUuid"], "connections"] = sorted(canonical, key=lambda n: n["name"])
    bom = {}
    for row in read_bom(sch, "schematic"):
        require({"Value", "Comment"} <= row["fields"].keys(), "原理图 BOM 数值或注释列缺失。")
        refs = row["designators"]
        require(refs and type(row["quantity"]) is int and len(refs) == row["quantity"],
                "原理图 BOM 数量与位号不一致。")
        for ref in refs:
            require(ref and ref not in bom and ref.upper() in parts, "原理图 BOM 位号缺失、重复或无法定位。")
            bom[ref] = row["fields"]
            for key, value in row["fields"].items():
                if key not in {"No.", "Designator", "Quantity"}:
                    facts["bom", ref, key] = value
    require(all(p["designator"] in bom for p in parts.values() if p["includeInBom"] is True),
            "原理图 BOM 缺少器件。")
    for ref, fields in bom.items():
        part = parts[ref.upper()]
        require(part["includeInBom"] and part["designator"] == ref, f"{ref} 的 BOM 收录标志或位号矛盾。")
        value = part["value"]
        # A partial index can be used to locate faults, never to grant permission.
        if evidence_gaps is not None and value is None and fields["Value"] == "":
            evidence_gaps.append(ref)
            continue
        require(isinstance(value, str) and value.strip() and value == fields["Value"],
                f"{ref} 的器件值缺失或与原理图 BOM 不一致。")
    return (board["name"], sch["uuid"], sch["name"], pages), parts, bom, facts


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "原生字段重复，无法安全比较。")
        result[key] = value
    return result


def decode_record(line):
    head, body = line.split("||", 1)
    return (json.loads(head, object_pairs_hook=unique_fields),
            json.loads(body.removesuffix("|"), object_pairs_hook=unique_fields))


EMPTY_CATALOG = {"Manufacturer", "Manufacturer Part", "Supplier", "Supplier Part"}


def saved_encoding(left, right, page, target_id, bom):
    """Explain a narrow editor serialization change, never arbitrary text or movement."""
    if not all(isinstance(line, str) and "||" in line and line.endswith("|") for line in (left, right)):
        return None
    h1, a = decode_record(left)
    _, b = decode_record(right)
    if left.partition("||")[0] != right.partition("||")[0] or not isinstance(a, dict) or not isinstance(b, dict) or a.keys() != b.keys():
        return None
    fields = {k for k in a if fingerprint(a[k]) != fingerprint(b[k])}
    if h1.get("type") == "DOCHEAD" and fields == {"client", "version", "updateTime"}:
        if all(r.get("docType") == "SCH_PAGE" and r.get("uuid") == page
               and r.get("editVersion") == "4.1.126" and type(r.get("updateTime")) is int
               and r.get("version") == str(r["updateTime"]) and len(r["version"]) == 13
               and re.fullmatch(r"[a-f0-9]{16}", r.get("client", "")) for r in (a, b)):
            return "pageRevision"
    key = a.get("key")
    if (h1.get("type") == "ATTR" and h1.get("id") and a.get("parentId") == target_id
            and key in EMPTY_CATALOG and fields == {"value"} and a["value"] is None and b["value"] == ""
            and not a.get("valueVisible") and all(row.get(key) == "" for row in bom)):
        return key
    return None


def source_check(sources, manifests, target, page, bom, notes):
    """Mask only the authorized value. Keep separate evidence for vendor save metadata."""
    normalized = []
    value_files = []
    independent_comment = False
    for source, files, part in zip(sources, manifests, target):
        records = {}
        matched = 0
        for name, sha in files.items():
            suffix = Path(name).suffix.lower()
            if suffix == ".ecfg":
                records[name] = sha
            if suffix != ".esch2":
                continue
            lines = (source.parent / name).read_text(encoding="utf-8-sig").splitlines()
            for i, line in enumerate(lines):
                if part["id"] not in line or "||" not in line:
                    continue
                header, attrs = decode_record(line)
                if header.get("type") != "ATTR" or attrs.get("parentId") != part["id"]:
                    continue
                if attrs["key"] == "Value":
                    require(attrs["value"] == part["value"], "原生属性与读取值不一致。")
                    matched += 1
                    value_files.append(name)
                    attrs["value"] = None
                    lines[i] = (line.partition("||")[0], fingerprint(attrs))
                if attrs["key"] in ("Comment", "Name") and attrs.get("value") not in ("", None, "={Value}"):
                    independent_comment = True
            records[name] = lines
        require(matched == 1, "目标 Value 原生属性不可唯一定位。")
        normalized.append(records)

    first, last = normalized
    if first == last:
        return True, independent_comment, []
    if first.keys() != last.keys():
        return False, independent_comment, []
    explained = []
    for name in first:
        a, b = first[name], last[name]
        if a == b:
            continue
        # Explain changed records without copying entire raw lines into the report.
        if isinstance(a, list) and isinstance(b, list):
            for number in range(max(len(a), len(b))):
                old = a[number] if number < len(a) else None
                new = b[number] if number < len(b) else None
                if old == new or len(notes) >= 20:
                    continue
                def brief(record):
                    if record is None:
                        return None
                    if isinstance(record, str) and "||" in record:
                        try:
                            head, body = decode_record(record)
                            if isinstance(body, dict) and isinstance(head, dict):
                                kind = head.get("type", "记录")
                                text = body.get("text") if kind == "TEXT" else None
                                if isinstance(text, str):
                                    return f"文字 · {text[:160]}"
                                return f"{kind} · {fingerprint(record)[:10]}"
                        except ValueError:
                            pass
                    return f"记录 · {fingerprint(record)[:10]}"
                notes.append({"file": name, "line": number + 1, "before": brief(old), "after": brief(new)})
        if value_files != [name, name] or not isinstance(a, list) or len(a) != len(b):
            return False, independent_comment, []
        for left, right in zip(a, b):
            if left == right:
                continue
            key = saved_encoding(left, right, page, target[0]["id"], bom)
            if not key or key in explained:
                return False, independent_comment, []
            explained.append(key)
    if len(explained) == 5 and set(explained) == EMPTY_CATALOG | {"pageRevision"}:
        return True, independent_comment, sorted(explained)
    return False, independent_comment, []


def endpoint_delta(left, right, pages):
    def lookup(networks):
        result = {}
        for net in networks:
            for pin in net["connections"]:
                key = pin["designator"], str(pin["number"])
                result[key] = (net["name"], pin)
        return result

    a, b = lookup(left), lookup(right)
    for key in sorted(a.keys() | b.keys()):
        old, p = a.get(key, (None, None))
        new, q = b.get(key, (None, None))
        if old == new and fingerprint(p) == fingerprint(q):
            continue
        uid = (q or p)["canvasCandidates"][0]["pageUuid"]
        field = "网络" if old != new else "引脚属性"
        if old == new:
            old, new = fingerprint(p)[:12], fingerprint(q)[:12]
        yield {"area": "netlist", "ref": key[0], "pin": key[1], "page": pages[uid],
               "field": field, "before": old, "after": new, "classification": "outside"}


def compare(left, right, sources, manifests, rule):
    def checked(model, role):
        try:
            return index(model)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            detail = str(error) if isinstance(error, Incomplete) else "原理图证据缺失或格式异常。"
            raise Incomplete(f"{role} · {detail}") from error
    first, last = checked(left, "改前"), checked(right, "改后")
    require(len(sources) == len(manifests) == 2, "缺少成对原理图源文件。")
    require(first[0] == last[0], "板卡、原理图或图页标识不一致，无法确认为同一工程。")
    ref = rule["ref"]
    target, bom = [], []
    for _, parts, table, _ in (first, last):
        require(ref in parts and parts[ref]["designator"] == ref and ref in table, "目标位号在器件或 BOM 中缺失。")
        obj = parts[ref]
        require(obj["value"] and obj["value"] == table[ref].get("Value"), "目标器件值与原理图 BOM 数值不一致。")
        target.append(obj)
        bom.append(table[ref])
    require(all(target[0][key] == target[1][key] for key in ("id", "uniqueId")), "改前、改后目标器件身份不一致。")
    page = first[-1]["component", ref, "page"]
    notes = []
    source_equal, independent, encoding = source_check(sources, manifests, target, page, bom, notes)
    matches = all(comparable(ref, obj["value"]) == comparable(ref, rule[phase])
                  for obj, phase in zip(target, ("before", "after")))
    changes = changed_fields(first, last, ref, matches, independent, bom)
    outside = [item for item in changes if item["classification"] == "outside"]
    return conclusion(changes, outside, matches, source_equal, encoding, notes, target, first)


def changed_fields(first, last, ref, matches, independent, bom):
    permitted = {("component", ref, "value"), ("bom", ref, "Value")}
    comment = ("bom", ref, "Comment")
    a, b = first[-1], last[-1]
    changes = []
    endpoints = set()
    for key in sorted(a.keys() | b.keys()):
        if key in a and key in b and fingerprint(a[key]) == fingerprint(b[key]):
            continue
        if key[0] == "netlist" and key in a and key in b:
            delta = list(endpoint_delta(a[key], b[key], first[0][3]))
            if delta:
                for row in delta:
                    token = fingerprint(row)
                    if token not in endpoints:
                        changes.append(row)
                        endpoints.add(token)
                continue
        category = "outside"
        if matches and key in permitted:
            category = "permitted"
        elif key == comment and matches and not independent and all(
                row.get("Comment") == row["Value"] for row in bom):
            category = "derived"
        area, loc, field = key
        page_uid = b.get(("component", loc, "page")) or a.get(("component", loc, "page"))
        changes.append({"area":area, "ref":loc, "page":first[0][3].get(page_uid),
                        "field":field, "before":a.get(key),
                        "after":b.get(key), "classification":category})
    return changes


def conclusion(changes, outside, matches, source_equal, encoding, notes, target, first):
    if not matches:
        reason = "实际改前或改后数值与许可不符。"
    elif outside:
        reason = "发现许可之外的原理图改动。"
    elif not source_equal:
        reason = "发现其他原理图原始记录变化，含文本、属性或图形，需人工核对。"
    elif encoding:
        reason = "许可改值符合。另有图页版本更新及目标器件四项空采购字段的保存格式变化，已核实两侧 BOM 仍为空。"
    else:
        reason = "原理图与 BOM 只包含许可改值及其同值显示。"
    return {"decision":"allowed" if matches and source_equal and not outside else "blocked",
            "reason":reason, "changes":changes, "targetMatched":matches,
            "sourceNotes":[] if source_equal else notes,
            "actual":[part["value"] for part in target], "remainingSourceIdentical":source_equal and not encoding,
            "remainingSourceEquivalent":source_equal, "sourceEncodingDifferences":encoding,
            "outsideRefs":sorted({item["ref"] for item in outside}),
            "comparedParts":len(first[1]), "pages":len(first[0][3])}
