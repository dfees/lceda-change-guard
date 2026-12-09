"""Build conservative, board-local views of Stage 2 inventory."""
from collections import defaultdict
from dataclasses import dataclass, field

from .contract import token


class MissingData(ValueError):
    pass


def data_items(node, label):
    if not isinstance(node, dict) or node.get("status") != "ok" or not isinstance(node.get("items"), list):
        raise MissingData(f"{label} is not a verified collection")
    return node["items"]


def read_bom(section, side):
    if side == "schematic":
        exports = section.get("exports")
        if not isinstance(exports, list) or not exports:
            raise MissingData("schematic BOM export is missing")
        tables = [data_items(context.get("bom"), "schematic BOM") for context in exports]
        if any(table != tables[0] for table in tables[1:]):
            raise MissingData("BOM exports differ across pages; document scope is ambiguous")
        return tables[0]
    return data_items(section.get("bom"), "PCB BOM")


def component_rows(section, side):
    if side == "pcb":
        return data_items(section.get("components"), "PCB components")
    pages = section.get("pages")
    if not isinstance(pages, list) or not pages:
        raise MissingData("schematic page inventory is missing")
    return [p for page in pages for p in data_items(page.get("components"), "schematic components")
            if p.get("type") == "part"]


def component_fields(row, bom):
    fields = bom.get("fields", {}) if bom else {}
    footprint = row.get("footprint") if "footprint" in row else fields.get("Footprint")
    if isinstance(footprint, dict):
        footprint = footprint.get("name") or footprint.get("uuid")
    value = row.get("value")
    if value in ("", None):
        value = fields.get("Value")
    return {"value": (str(value).strip() or None) if value is not None else None,
            "valueKnown": "value" in row or "Value" in fields,
            "footprint": footprint or None,
            "footprintKnown": "footprint" in row or "Footprint" in fields,
            "manufacturerPart": fields.get("Manufacturer Part") or None,
            "supplierPart": fields.get("Supplier Part") or None}


def dnp(row):
    flag = row.get("dnp")
    return flag is True or (isinstance(flag, str) and flag.strip().casefold() in {"yes", "true", "1", "dnp"})


@dataclass
class Inventory:
    side: str
    section: dict
    parts: dict = field(default_factory=dict)
    endpoints: dict = field(default_factory=dict)
    bom_rows: list = field(default_factory=list)
    bom_refs: dict = field(default_factory=dict)
    parts_ok: bool = True
    nets_ok: bool = True
    bom_ok: bool = True


def multipart(rows):
    parts = [row.get("subPart") for row in rows]
    ids = {row.get("uniqueId") for row in rows}
    return all(token(part) for part in parts) and len(set(parts)) == len(parts) and len(ids) == 1 and None not in ids and "" not in ids


def build_inventory(section, side, finding):
    result = Inventory(side, section)
    if not isinstance(section, dict) or section.get("status") != "ok":
        finding("DATA.DOCUMENT", "incomplete", f"{side} document was not read", evidence=section)
        result.parts_ok = result.nets_ok = result.bom_ok = False
        return result

    try:
        result.bom_rows = read_bom(section, side)
        for index, row in enumerate(result.bom_rows, 1):
            refs = row.get("designators")
            amount = row.get("quantity")
            if not isinstance(refs, list) or not all(token(ref) for ref in refs) or type(amount) is not int:
                raise MissingData("BOM row is missing quantity or positioned designators")
            if amount != len(refs):
                finding("BOM.QUANTITY", "violation", f"{side} BOM row quantity differs from its positions",
                        evidence={"row": index, "quantity": amount, "refs": refs})
            for ref in refs:
                if ref in result.bom_refs:
                    finding("BOM.DUPLICATE", "violation", f"{side} BOM repeats a position", ref=ref,
                            evidence={"row": index})
                else:
                    result.bom_refs[ref] = row
    except (MissingData, AttributeError) as error:
        result.bom_ok = False
        finding("BOM.DATA_UNAVAILABLE", "incomplete", str(error))

    try:
        groups = defaultdict(list)
        for row in component_rows(section, side):
            ref = row.get("designator")
            if not token(ref):
                if side == "schematic" and row.get("includeInPcb") is False and row.get("includeInBom") is False:
                    continue
                pads = row.get("pads", {})
                if (side == "pcb" and row.get("includeInBom") is False and pads.get("status") == "ok"
                        and not any(pad.get("net") for pad in pads.get("items") or [])):
                    continue
                finding("PART.MISSING_REF", "incomplete" if side == "pcb" else "violation",
                        f"{side} device lacks a designator", evidence={"primitiveId": row.get("id")})
                result.parts_ok = result.nets_ok = False
            else:
                groups[ref].append(row)
        for ref, rows in groups.items():
            if len(rows) > 1 and not (side == "schematic" and multipart(rows)):
                ambiguous_units = side == "schematic" and any(row.get("subPart") for row in rows)
                finding("PART.DUPLICATE_REF", "incomplete" if ambiguous_units else "violation",
                        f"{side} designator maps to multiple devices", ref=ref,
                        evidence=[row.get("id") for row in rows])
                result.parts_ok = result.nets_ok = False
                continue
            row = rows[0]
            fields = component_fields(row, result.bom_refs.get(ref))
            if any(component_fields(other, result.bom_refs.get(ref)) != fields
                   or any(other.get(key) != row.get(key) for key in ("includeInPcb", "includeInBom", "dnp"))
                   for other in rows[1:]):
                result.parts_ok = result.nets_ok = False
                finding("DATA.MULTIPART", "incomplete", "Multipart properties are inconsistent", ref=ref)
                continue
            result.parts[ref] = {**fields, "bom": row.get("includeInBom"),
                                 "pcb": row.get("includeInPcb"), "dnp": dnp(row)}
            for member in rows:
                child = "pins" if side == "schematic" else "pads"
                try:
                    pins = data_items(member.get(child), f"{side} {ref} {child}")
                except MissingData as error:
                    result.nets_ok = False
                    finding("DATA.PINS", "incomplete", str(error), ref=ref)
                    continue
                for pin in pins:
                    number = pin.get("number")
                    if not token(number):
                        if side == "pcb" and not pin.get("net"):
                            continue  # Unnumbered mechanical pads with no net.
                        result.nets_ok = False
                        finding("DATA.PIN_NUMBER", "incomplete", f"{side} pin identity is missing", ref=ref)
                        continue
                    net = (pin.get("net") or None) if side == "pcb" else None
                    key = ref, number
                    if key in result.endpoints and result.endpoints[key] != net:
                        result.nets_ok = False
                        finding("DATA.PAD_NET_CONFLICT", "incomplete", "Same pad number has distinct PCB networks",
                                ref=ref, pin=number, evidence={"first": result.endpoints[key], "other": net})
                    result.endpoints[key] = net
        if side == "schematic":
            connected = {}
            exports = section.get("exports", [])
            if not exports:
                raise MissingData("No schematic netlist export is available")
            for export in exports:
                for net in data_items(export.get("netlist"), "schematic netlist"):
                    name = net.get("name")
                    if not token(name):
                        raise MissingData("A schematic network name is missing")
                    connections = net.get("connections")
                    if not isinstance(connections, list):
                        raise MissingData("A schematic network does not contain a verified endpoint list")
                    for pin in connections:
                        key = (pin.get("designator"), pin.get("number"))
                        if key not in result.endpoints or pin.get("canvasMatch") != "matched":
                            finding("DATA.NET_ENDPOINT", "incomplete", "Netlist endpoint is absent or ambiguous in inventory",
                                    ref=key[0], pin=key[1], net=name, evidence=pin.get("canvasMatch"))
                            result.nets_ok = False
                            continue
                        if key in connected and connected[key] != name:
                            finding("DATA.NET_CONFLICT", "incomplete", "Schematic endpoint appears on multiple networks",
                                    ref=key[0], pin=key[1], net=name, evidence={"other": connected[key]})
                            result.nets_ok = False
                        connected[key] = name
            result.endpoints.update(connected)
    except (MissingData, AttributeError) as error:
        finding("DATA.INVENTORY", "incomplete", str(error), evidence={"side": side})
        result.parts_ok = result.nets_ok = False
    return result
