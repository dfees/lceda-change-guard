"""Read board-scoped snapshots and retain API evidence for each document."""
from collections import Counter

from .client import Cli, ReadError, ROOT, bridge_lock, copy_fixture, editor_session, manifest, select_fixture, wait_for_tree, write_json
from .normalize import FAILURES, bom_table, failed_sections, missing, native_netlist, objects, parse_protel, with_children


def identity(document):
    if not isinstance(document, dict) or not isinstance(document.get("uuid"), str) or not document["uuid"]:
        raise ReadError("Document metadata is missing its UUID")
    return {"uuid": document["uuid"], "name": document.get("name")}


def board_identity(board):
    return board.get("name"), (board.get("schematic") or {}).get("uuid"), (board.get("pcb") or {}).get("uuid")


class SnapshotReader:
    def __init__(self, cli, session, evidence, project_uuid):
        self.cli = cli
        self.session = session
        self.evidence = evidence
        self.project_uuid = project_uuid

    def request(self, name, operation, uuid):
        try:
            result = self.cli.invoke(self.session, operation, uuid)
            if not isinstance(result, dict):
                raise ReadError("Unexpected response from the document API")
        except ReadError as error:
            result = {"status": "error", "reason": str(error)}
        write_json(self.evidence / f"{name}.json", result)
        return result

    def schematic(self, name, document):
        if document is None:
            return missing("not_applicable", "No schematic assigned")
        if not isinstance(document, dict) or not isinstance(document.get("page"), list):
            return missing("error", "Schematic metadata has no page array")
        model = {**identity(document), "status": "ok", "pages": [], "exports": []}
        for index, page in enumerate(document["page"], 1):
            ids = identity(page)
            raw = self.request(f"{name}-page-{index}", "page", ids["uuid"])
            model["pages"].append({**ids, "components": with_children(raw, "pins")})
        if not model["pages"]:
            reason = "The schematic has no pages"
            return {**model, "exportStatus": "not_applicable", "exportReason": reason}

        for index, page in enumerate(model["pages"], 1):
            raw = self.request(f"{name}-exports-{index}", "exports", page["uuid"])
            fallback = raw if raw.get("status") in FAILURES else {}
            netlist = native_netlist(raw.get("netlist", fallback), self.project_uuid, model["pages"])
            bom = bom_table(raw.get("bom", fallback))
            protel = parse_protel(raw.get("protel", fallback))
            model["exports"].append({
                "activePageUuid": page["uuid"], "netlist": netlist, "bom": bom,
                "netlistCrossCheck": compare_netlists(netlist, protel),
            })
        return model

    def pcb(self, name, document):
        if document is None:
            return missing("not_applicable", "No PCB assigned")
        ids = identity(document)
        raw = self.request(f"{name}-pcb", "pcb", ids["uuid"])
        if raw.get("status") in FAILURES:
            return {**ids, **missing(raw["status"], raw.get("reason", "PCB document read failed"))}
        return {
            **ids, "status": "ok",
            "components": with_children(raw.get("components", {}), "pads"),
            "pads": objects(raw.get("pads", {})),
            "netNames": objects(raw.get("netNames", {}), str),
            "bom": bom_table(raw.get("bom", {})),
            "outline": raw.get("outline", {"status": "unsupported", "reason": "PCB outline read was unavailable"}),
        }


def compare_netlists(netlist, protel):
    if netlist["status"] != "ok" or protel["status"] != "ok":
        return {"status": "unavailable", "native": netlist["status"], "protel2": protel["status"],
                "reason": protel.get("reason", netlist.get("reason"))}
    native = {(net["name"], f"{pin['designator']}-{pin['number']}")
              for net in netlist["items"] for pin in net["connections"] if pin["designator"]}
    printed = set(protel["items"])
    return {
        "status": "match" if native == printed else "different",
        "jlcEdaCount": len(native), "protel2Count": len(printed),
        "onlyJlcEda": sorted(native - printed), "onlyProtel2": sorted(printed - native),
    }


def board_problems(schematic, pcb):
    problems = failed_sections(schematic, pcb)
    for export in schematic.get("exports", []):
        problems.extend(f"schematic/{export['activePageUuid']}/{key}" for key in ("netlist", "bom")
                        if export[key]["status"] in FAILURES)
    return problems


def generate_snapshot(tree, reader):
    boards = []
    unassigned = {"schematics": [], "pcbs": [], "otherDocuments": []}
    failures = []
    source_boards = []
    for index, item in enumerate(tree["tree"], 1):
        if not isinstance(item, dict):
            raise ReadError("Invalid project tree item")
        category = item.get("itemType")
        if category == "Board":
            source_boards.append(item)
            key = f"board-{len(boards) + 1}"
            schematic = reader.schematic(key, item.get("schematic"))
            pcb = reader.pcb(key, item.get("pcb"))
            boards.append({"id": key, "name": item.get("name"), "schematic": schematic, "pcb": pcb})
            failures.extend(f"{key}/{failure}" for failure in board_problems(schematic, pcb))
        elif category in {"Schematic", "CBB Schematic"}:
            schematic = reader.schematic(f"unassigned-{index}", item)
            unassigned["schematics"].append(schematic)
            failures.extend(f"unassigned-{index}/{failure}" for failure in board_problems(schematic, {}))
        elif category in {"PCB", "CBB PCB"}:
            pcb = reader.pcb(f"unassigned-{index}", item)
            unassigned["pcbs"].append(pcb)
            failures.extend(f"unassigned-{index}/{failure}" for failure in board_problems({}, pcb))
        else:
            unassigned["otherDocuments"].append({
                "type": category, "uuid": item.get("uuid"), "name": item.get("name"),
            })

    registry = tree.get("boardRegistry", {})
    if registry.get("status") == "ok":
        primary = Counter(board_identity(board) for board in source_boards)
        secondary = Counter(board_identity(board) for board in registry["value"])
        cross_check = {"status": "match" if primary == secondary else "different",
                       "projectTreeCount": len(source_boards), "boardRegistryCount": len(registry["value"])}
    else:
        cross_check = {"status": registry.get("status", "unavailable"), "reason": registry.get("reason")}
    return {
        "schemaVersion": 1,
        "project": {key: tree.get(key) for key in ("uuid", "name", "friendlyName")},
        "boards": boards,
        "boardCrossCheck": cross_check,
        "unassigned": unassigned,
        "drc": {"status": "not_run", "reason": "Reserved for Stage 3", "items": None},
        "readIssues": failures,
    }


def read_snapshot(kind, evidence):
    source = select_fixture(kind)
    before = manifest(source)
    integrity = {
        "kind": kind, "format": source.suffix.casefold()[1:],
        "input": source.relative_to(ROOT).as_posix(), "beforeSha256": before,
    }
    write_json(evidence / "input-integrity.json", integrity)
    try:
        project = copy_fixture(source, evidence.name, before)
        integrity["workCopy"] = project.relative_to(ROOT).as_posix()
        integrity["copiedSha256"] = before
        cli = Cli()
        api = evidence / "api"
        api.mkdir()
        with bridge_lock(), editor_session(cli, project, evidence) as session:
            tree = wait_for_tree(cli, session)
            write_json(api / "tree.json", tree)
            snapshot = generate_snapshot(tree, SnapshotReader(cli, session, api, tree["uuid"]))
    finally:
        try:
            integrity["afterSha256"] = manifest(source)
            integrity["inputUnchanged"] = integrity["afterSha256"] == before
        finally:
            write_json(evidence / "input-integrity.json", integrity)
    if not integrity["inputUnchanged"]:
        raise ReadError("The fixture input changed during the run")
    snapshot["source"] = {key: integrity[key] for key in ("kind", "format", "input")}
    return snapshot
