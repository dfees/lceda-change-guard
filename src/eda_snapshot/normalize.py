"""Translate observed LCEDA data into the Stage 2 JSON representation."""
from collections import defaultdict
import csv
from io import StringIO
import json
import re


FAILURES = {"error", "unavailable", "unsupported"}


class FormatError(ValueError):
    """The returned data cannot be interpreted as the requested collection."""


def missing(status, reason):
    return {"status": status, "items": None, "reason": reason}


def collection(items):
    return {"status": "ok", "items": items}


def failed_read(result):
    return {
        **missing(result.get("status", "unavailable"), result.get("reason", "No API response")),
        **({"code": result["code"]} if result.get("code") is not None else {}),
    }


def objects(result, row_type=dict):
    if result.get("status") != "ok":
        return failed_read(result)
    rows = result.get("value")
    if not isinstance(rows, list) or not all(isinstance(row, row_type) for row in rows):
        return missing("error", "Unexpected row type")
    return collection(rows)


def with_children(result, key):
    rows = objects(result)
    if rows["status"] == "ok":
        rows["items"] = [{**row, key: objects(row.get(key, {}))} for row in rows["items"]]
    return rows


def text(result):
    value = result["value"]["text"]
    if not isinstance(value, str) or not value.strip():
        raise FormatError("Expected a text export with content")
    return value.lstrip("\ufeff")


def pin_number(value):
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    raise FormatError("Invalid pin number in JLCEDA export")


def native_netlist(result, project_uuid, pages):
    if result.get("status") != "ok":
        return failed_read(result)
    try:
        native = json.loads(text(result))
        if not isinstance(native, dict) or native.get("projectId") != project_uuid:
            raise FormatError("JLCEDA export did not identify this project")
        part_map = native.get("components")
        if not isinstance(part_map, dict):
            return missing("unsupported", "Unrecognized JLCEDA components layout")
        by_unique_id = defaultdict(list)
        by_designator = defaultdict(list)
        for page in pages:
            for part in page["components"]["items"] or []:
                for pin in part["pins"]["items"] or []:
                    reference = {"pageUuid": page["uuid"], "componentId": part.get("id"), "pinId": pin.get("id")}
                    if part.get("uniqueId"):
                        by_unique_id[part["uniqueId"], pin.get("number")].append(reference)
                    if part.get("designator"):
                        by_designator[part["designator"], pin.get("number")].append(reference)

        nets = defaultdict(list)
        for component_id, part in part_map.items():
            properties = part["props"]
            designator = properties.get("Designator")
            unique_id = properties.get("Unique ID") or component_id
            if not isinstance(part.get("pinInfoMap"), dict):
                return missing("unsupported", "Unrecognized JLCEDA pinInfoMap layout")
            for pin_id, pin in part["pinInfoMap"].items():
                net = pin["net"]
                if not isinstance(net, str):
                    raise FormatError("JLCEDA pin net is not text")
                if not net:
                    continue
                number = pin_number(pin["number"])
                matches = by_unique_id[unique_id, number] or by_designator[designator, number]
                nets[net].append({
                    "designator": designator, "number": number, "name": pin.get("name"),
                    "sourceComponentId": component_id, "sourcePinId": pin_id,
                    "canvasMatch": {0: "unmatched", 1: "matched"}.get(len(matches), "ambiguous"),
                    "canvasCandidates": matches,
                })
        return {**collection([{"name": name, "connections": nets[name]} for name in sorted(nets)]),
                "format": "JLCEDA", "version": native.get("version"), "exportedComponentCount": len(part_map)}
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return missing("error", f"Invalid JLCEDA netlist: {error}")


def parse_protel(result):
    """Return pairs of network name and the exact printed designator-pin label."""
    if result.get("status") != "ok":
        return failed_read(result)
    try:
        lines = text(result).splitlines()
        if not lines or lines[0].strip() != "PROTEL NETLIST 2.0":
            return missing("unsupported", "Unrecognized Protel2 header")
        pairs = set()
        in_component = False
        in_network = False
        net_name = None
        for line in (line.strip() for line in lines[1:]):
            if not line:
                continue
            if in_component:
                in_component = line != "]"
            elif line == "[" and not in_network:
                in_component = True
            elif line == "(" and not in_network:
                in_network = True
                net_name = None
            elif in_network and line == ")" and net_name is not None:
                in_network = False
            elif in_network:
                if net_name is None:
                    net_name = line
                else:
                    pairs.add((net_name, line.split()[0]))
            else:
                raise FormatError("Unexpected content outside Protel2 component and network blocks")
        if in_component or in_network:
            raise FormatError("An export block was not closed")
        return collection(sorted(pairs))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return missing("error", f"Invalid Protel2 netlist: {error}")


def bom_table(result):
    if result.get("status") != "ok":
        return failed_read(result)
    try:
        raw = text(result)
        delimiter = "\t" if "\t" in raw.splitlines()[0] else ","
        rows = csv.reader(StringIO(raw), delimiter=delimiter, strict=True)
        headers = [field.strip() for field in next(rows)]
        columns = {field.casefold(): index for index, field in enumerate(headers)}
        quantity_column = next((columns[name] for name in ("quantity", "数量") if name in columns), None)
        designator_column = next((columns[name] for name in ("designator", "位号") if name in columns), None)
        if quantity_column is None or designator_column is None or len(columns) != len(headers):
            return missing("unsupported", "The BOM quantity or designator column is unavailable")
        items = []
        for row in rows:
            if not any(row):
                continue
            if len(row) != len(headers):
                raise FormatError("BOM row width differs from its header")
            quantity = int(row[quantity_column].strip())
            if quantity < 0:
                raise FormatError("Negative BOM quantity")
            designators = [ref.strip() for ref in re.split(r"[,，]", row[designator_column]) if ref.strip()]
            items.append({"quantity": quantity, "designators": designators,
                          "fields": dict(zip(headers, row))})
        return {**collection(items), "columns": headers, "delimiter": delimiter}
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration, csv.Error) as error:
        return missing("error", f"Invalid BOM export: {error}")


def failed_sections(schematic, pcb):
    failures = []
    for path, section in (("schematic", schematic), ("pcb", pcb)):
        if section.get("status") in FAILURES:
            failures.append(path)
    if schematic.get("status") == "ok":
        for page in schematic["pages"]:
            components = page["components"]
            if components["status"] in FAILURES:
                failures.append(f"schematic/{page['uuid']}/components")
            else:
                failures.extend(f"schematic/{page['uuid']}/{row.get('id')}/pins"
                                for row in components["items"] if row["pins"]["status"] in FAILURES)
    if pcb.get("status") == "ok":
        failures.extend(f"pcb/{key}" for key in ("components", "pads", "netNames", "bom")
                        if pcb[key]["status"] in FAILURES)
        if pcb["components"]["status"] == "ok":
            failures.extend(f"pcb/{row.get('id')}/pads" for row in pcb["components"]["items"]
                            if row["pads"]["status"] in FAILURES)
    return failures
