"""Build the project-owned two-sheet circuit as a vendor exchange package."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import sys
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

from eda_review.evidence import folder, readlocal, rel
from eda_snapshot.client import Cli, bridge_lock, editor_session, fixture_files, manifest, sha256 as file_sha, write_json
from eda_snapshot.native_drc import execute

NAME = "change-guard-round5"
OWN_DESIGN = HERE / "examples/round4-design.json"
WORK_FOLDER = ".change-guard-round5"


def key(name):
    return sha256(f"change-guard-authored-v1/{name}".encode()).hexdigest()[:16]


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Source:
    def __init__(self):
        self.lines = []

    def atom(self, kind, value, identity=None):
        header = {"type": kind, "ticket": len(self.lines) + 1}
        if identity:
            header["id"] = identity
        self.lines.append(f"{compact(header)}||{compact(value)}|")

    def start(self, kind, name, **meta):
        uuid = key(name)
        self.atom("DOCHEAD", {"docType": kind, "uuid": uuid, "client": key("author"),
                              "editVersion": "4.1.126", "version": "1", "updateTime": 0, "user": {}})
        self.atom("META", {"source": "", **meta}, "META")
        return uuid

    def attribute(self, parent, name, value, *, x=None, y=None, part=None, shown=False, pcb=False, identity=None):
        data = {"parentId": parent, "key": name, "value": value, "keyVisible": False, "valueVisible": shown,
                "x": x, "y": y, "locked": False, "zIndex": len(self.lines)}
        if pcb:
            data.update(groupID=0, partitionId="", layerId=3, angle=0, fontSize=40,
                        strokeWidth=5, origin="LEFT_BOTTOM", fontFamily="default")
        else:
            data.update(rotation=0, align="LEFT_BOTTOM", fontSize=8)
        if part:
            data["partId"] = part
        self.atom("ATTR", data, identity or key(f"{parent}/{name}"))


def library(source, metadata):
    for family, offset in (("resistor", 29.66), ("capacitor", 27.56)):
        part = f"CG-{family}.1"
        source.start("SYMBOL", f"sym-{family}", title=f"CG-{family}", tags=[], docType=2)
        source.atom("CANVAS", {"originX": 0, "originY": 0}, "CANVAS")
        source.atom("PART", {"title": part, "BBOX": [-10, 5, 10, -5]}, part)
        source.atom("RECT", {"partId": part, "dotX1": -10, "dotY1": 5, "dotX2": 10, "dotY2": -5,
                             "radiusX": 0, "radiusY": 0, "rotation": 0, "locked": False}, key(f"{part}/body"))
        for number, x in enumerate((-20, 20), 1):
            pin = key(f"{part}/pin{number}")
            source.atom("PIN", {"partId": part, "x": x, "y": 0, "length": 10,
                                "rotation": 0 if x < 0 else 180, "pinShape": "NONE",
                                "display": True, "locked": False}, pin)
            for name, value in (("Pin Name", str(number)), ("Pin Number", str(number)), ("Pin Type", "IN")):
                source.attribute(pin, name, value, part=part)
        alternate = family == "capacitor" and metadata == "changed"
        suffix = "-wide" if alternate else ""
        footprint = f"CG-{family}-2pad{suffix}"
        source.start("FOOTPRINT", f"fp-{family}{suffix}", title=footprint, tags=[])
        source.atom("CANVAS", {"originX": 0, "originY": 0, "unit": "mil"}, "CANVAS")
        for number, x in enumerate((-offset, offset), 1):
            source.atom("PAD", {"groupId": 0, "layerId": 1, "num": str(number), "netName": "",
                                "centerX": x, "centerY": 0, "padAngle": 0, "hole": None,
                                "defaultPad": {"padType": "RECT", "width": 34 if alternate else 30, "height": 34, "radius": 0},
                                "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0,
                                "plated": True, "padType": "NORMAL", "locked": False, "zIndex": number},
                        f"pad{number}")
        for name, value, identity in (("Footprint", footprint, "e30"), ("Designator", "U?", "e31")):
            source.attribute("", name, value, pcb=True, identity=identity)

    source.start("SYMBOL", "port-symbol", title="CG-bidirectional-port", tags=[], docType=19)
    source.atom("CANVAS", {"originX": 0, "originY": 0}, "CANVAS")
    source.atom("PART", {"title": "", "BBOX": [0, 4, 25, -4]}, "CG-port")
    source.atom("RECT", {"partId": "CG-port", "dotX1": 10, "dotY1": 4, "dotX2": 25, "dotY2": -4,
                         "radiusX": 0, "radiusY": 0, "rotation": 0, "locked": False}, key("port-body"))
    pin = key("port-pin")
    source.atom("PIN", {"partId": "CG-port", "x": 0, "y": 0, "length": 10,
                        "rotation": 0, "pinShape": "NONE", "display": True, "locked": False}, pin)
    source.attribute(pin, "Pin Number", "1", part="CG-port")
    source.attribute(pin, "Pin Name", "1", part="CG-port")
    source.start("DEVICE", "port-device", title="CG-bidirectional-port", tags=[], images=[],
                 attributes={"Symbol": key("port-symbol"), "Name": "BI", "Global Net Name": "BI"})


def family(part):
    return "capacitor" if part["id"].startswith("C") else "resistor"


def footprint_id(part, metadata):
    kind = family(part)
    suffix = "-wide" if kind == "capacitor" and metadata == "changed" else ""
    return key(f"fp-{kind}{suffix}")


def catalog_attrs(ref, metadata):
    if ref != "C12" or metadata is None:
        return {}
    # Known strings from an existing public BOM, assigned only as audit test labels.
    return {"Supplier":"LCSC", "Supplier Part":"C169112" if metadata == "changed" else "C2896063"}


def schematic(source, design, split, metadata):
    for page, title in enumerate(design["sheetNames"], 1):
        source.start("SCH_PAGE", title, title=title, schematic=key("schematic"), zIndex=page)
        source.atom("CANVAS", {"originX": 0, "originY": 0}, "CANVAS")
        refs = {ref for block in design["blocks"] if block["sheet"] == page for ref in block["parts"]}
        for part in design["parts"]:
            ref = part["id"]
            if ref not in refs:
                continue
            x, y, angle = design["sch"]["place"][ref]
            kind = family(part)
            symbol = key(f"sym-{kind}")
            component = key(f"schematic/{ref}")
            attrs = {"DeviceName": device_name(ref), "Footprints": "[]", "Devices": "[]", "Symbols": "[]"}
            source.atom("COMPONENT", {"partId": f"CG-{kind}.1", "x": x, "y": -y, "rotation": angle,
                                      "isMirror": False, "attrs": attrs,
                                      "zIndex": len(source.lines)}, component)
            props = {"Symbol":symbol, "Device":key(f"dev-{ref}"), "Footprint":footprint_id(part, metadata),
                     "Unique ID":ref.lower(), "Designator":ref, "Name":f"CG-{kind}", "Value":part["value"],
                     **catalog_attrs(ref, metadata)}
            for attr, value in props.items():
                source.attribute(component, attr, value, x=x, y=-y, shown=attr == "Designator")
        for port in design["sch"]["ports"]:
            if port["sheet"] != page:
                continue
            net = local_net(port["net"], split and page == 2)
            x, y = port["at"]
            component = key(f"{title}/port/{port['net']}")
            source.atom("COMPONENT", {"partId": "CG-port", "x": x, "y": -y, "rotation": 0,
                                      "isMirror": False, "attrs": {"Footprints": "[]", "Devices": "[]"},
                                      "zIndex": len(source.lines)}, component)
            for attr, value in (("Symbol", key("port-symbol")), ("Device", key("port-device")),
                                ("Name", net), ("Global Net Name", net)):
                source.attribute(component, attr, value, x=x + 27, y=-y, shown=attr == "Name")
        for wire in design["sch"]["wires"]:
            if wire["sheet"] != page:
                continue
            group = key(f"{title}/wire/{wire['net']}")
            source.atom("WIRE", {"zIndex": len(source.lines)}, group)
            points = wire["points"]
            for index, ((x, y), (a, b)) in enumerate(zip(points, points[1:])):
                source.atom("LINE", {"lineGroup": group, "startX": x, "startY": -y, "endX": a, "endY": -b},
                            key(f"{group}/{index}"))


def device_name(ref):
    return compact({"name": f"CG-{ref}", "uuid": key(f"dev-{ref}"), "source": ""})


def local_net(name, split):
    return "LINK_PAGE2" if split and name == "LINK" else name


def pcb(source, design, split, metadata):
    width, height = (design["board"][axis] for axis in ("width", "height"))
    source.start("PCB", "pcb", title="PCB1", parent="", board=key("board"), zIndex=1)
    source.atom("CANVAS", {"originX": 0, "originY": 0, "unit": "mil", "gridXSize": 5, "gridYSize": 5,
                           "snapXSize": 5, "snapYSize": 5}, "CANVAS")
    source.atom("ACTIVE_LAYER", {"layerId": 1}, "ACTIVE_LAYER")
    for number, kind, label, color in ((1, "TOP", "Top Layer", "#ff0000"), (2, "BOTTOM", "Bottom Layer", "#0000ff"),
                                       (3, "TOP_SILK", "Top Silkscreen", "#fafafa"),
                                       (11, "BOARD_OUTLINE", "Board Outline", "#fa00fa")):
        source.atom("LAYER", {"layerId": number, "layerType": kind, "layerName": label, "use": True,
                             "show": True, "locked": False, "activeColor": color}, compact(["LAYER", number]))
    for number, thickness, material, order in ((1, 1.4, None, 1000), (361, 59, "FR4", 1001), (2, 1.4, None, 9000)):
        source.atom("LAYER_PHYS", {"thickness": thickness, "material": material, "zIndex": order},
                    compact(["LAYER_PHYS", number]))
    for name in (["LINK", "LINK_PAGE2", "RETURN"] if split else ["LINK", "RETURN"]):
        source.atom("NET", {"retLine": True}, compact(["NET", name]))
    source.atom("POLY", {"partitionId": "", "groupId": 0, "netName": "", "layerId": 11, "width": 10,
                         "path": ["R", 0, height, width, height, 0, 0], "locked": False,
                         "zIndex": -1, "polyType": "BOARD_OUTLINE"}, key("outline"))
    for part in design["parts"]:
        ref = part["id"]
        x, y, angle = design["pcb"]["place"][ref]
        component = key(f"pcb/{ref}")
        raw_attrs = {"Unique ID": ref.lower(), "DeviceName": device_name(ref), **catalog_attrs(ref, metadata)}
        source.atom("COMPONENT", {"partitionId": "", "groupId": 0, "layerId": 1, "x": x, "y": y,
                                  "angle": angle, "attrs": raw_attrs, "locked": False, "zIndex": -1,
                                  "pinSwap": False, "footprintPrimitives": True,
                                  "pinSwapInfo": {f"{component}pad{i}": {"pinClass": "", "differentialPairClass": ""}
                                                  for i in (1, 2)}}, component)
        for attr, value, suffix in (("Footprint", footprint_id(part, metadata), "e30"), ("Designator", ref, "e31")):
            source.attribute(component, attr, value, x=x, y=y, shown=attr == "Designator", pcb=True,
                             identity=component + suffix)
        for pin, net in part["pins"].items():
            split_page = split and ref in ("C12", "R8")
            source.atom("PAD_NET", {"partitionId": "", "padNet": local_net(net, split_page), "attrsMap": {}},
                        compact(["PAD_NET", component, pin, f"pad{pin}"]))
    for index, line in enumerate(design["pcb"]["tracks"]):
        points = line["points"]
        if split and line["net"] == "LINK" and {y for _, y in points} == {120, 240}:
            continue
        net = local_net(line["net"], split and all(y == 120 for _, y in points))
        for seg, ((x, y), (a, b)) in enumerate(zip(points, points[1:])):
            source.atom("LINE", {"partitionId": "", "groupId": 0, "netName": net, "layerId": line["layer"],
                                 "startX": x, "startY": y, "endX": a, "endY": b, "width": line["width"],
                                 "locked": False, "zIndex": -1}, key(f"route/{index}/{seg}"))
    for index, via in enumerate(design["pcb"]["vias"]):
        x, y = via["at"]
        source.atom("VIA", {"partitionId": "", "groupId": 0, "netName": via["net"],
                            "centerX": x, "centerY": y, "holeDiameter": via["drill"],
                            "viaDiameter": via["diameter"], "viaType": "NORMAL", "ruleName": "viaSize",
                            "unusedInnerLayers": [], "locked": False, "zIndex": -1}, key(f"via/{index}"))


def build(path, *, split, metadata=None, design=None):
    if design is None:
        design = readlocal(OWN_DESIGN)
    source = Source()
    library(source, metadata)
    for part in design["parts"]:
        ref, kind = part["id"], family(part)
        source.start("DEVICE", f"dev-{ref}", title=f"CG-{ref}", tags=[], images=[],
                     attributes={"Symbol": key(f"sym-{kind}"), "Footprint": footprint_id(part, metadata),
                                 "Name": f"CG-{kind}", "Designator": ref,
                                 **catalog_attrs(ref, metadata)})
    source.start("BOARD", "board", title="Board1", zIndex=1)
    source.start("SCH", "schematic", title="Schematic1", board=key("board"), zIndex=1)
    schematic(source, design, split, metadata)
    pcb(source, design, split, metadata)
    source.start("CONFIG", "config", defaultSheet="")
    with ZipFile(path, "x", ZIP_DEFLATED) as archive:
        files = {
            "project2.json": compact({"title": NAME, "editorVersion": "4.1.126",
                                       "cbb_project": 0, "description": "", "introduction": ""}),
            f"{NAME}.epru": "\n".join(source.lines),
            "IMAGE/": "",
        }
        for name, data in files.items():
            entry = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return path


def create(split=False, *, metadata=None, design=None):
    for base in (HERE.parent / "fixture", HERE.parent / "evidence"):
        base.mkdir(exist_ok=True)
    name = f"seed-{uuid4().hex[:8]}"
    evidence = folder("evidence", "change-guard", "round5", name, create=True)
    target = folder("fixture", WORK_FOLDER, name, create=True)
    print(f"Fixture: {rel(evidence)}", flush=True)
    pages = 2 if design is None else len(design["sheetNames"])
    archive = build(evidence / f"{NAME}.epro2", split=split, metadata=metadata, design=design)
    encoded = b64encode(archive.read_bytes()).decode("ascii")
    result = {"ok": False, "split": split, "metadataVariant": metadata, "exchangeSha256": file_sha(archive)}
    try:
        if len(encoded) > 28000:
            raise ValueError("Own fixture exceeds the bounded Windows CLI transport.")
        cli = Cli()
        with bridge_lock(), editor_session(cli, None, evidence) as session:
            imported = execute(cli, session, HERE / "tests/import_round5.js",
                               {"encoded": encoded, "destination": target.as_posix()}, evidence / "import.raw.json")
            if not (imported.get("imported") or {}).get("uuid"):
                raise ValueError("Native importer did not identify a project.")
        project, = [file for file in fixture_files(target) if file.suffix == ".eprj3"]
        checksum = manifest(project)
        if sum(path.endswith(".esch2") for path in checksum) != pages or not any(path.endswith(".epcb2") for path in checksum):
            raise ValueError("Native import did not produce the authored sheets and PCB.")
        result.update(ok=True, project=rel(project), sourceManifest=checksum)
    except Exception as error:
        result["error"] = str(error)
        raise
    finally:
        write_json(evidence / "result.json", result)
    return evidence / "result.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", action="store_true")
    args = parser.parse_args()
    print(f"Registration: {rel(create(args.split))}")


if __name__ == "__main__":
    main()
