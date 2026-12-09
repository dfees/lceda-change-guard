"""Check the real native DRC for each schematic page and PCB."""
import json
from pathlib import Path

from .client import ReadError
from .drc_result import normalize


DRC_SCRIPT = Path(__file__).with_name("drc.js")


def project_targets(tree):
    targets = []
    skipped = []
    boards = [item for item in tree["tree"] if item.get("itemType") == "Board"]
    for index, board in enumerate(boards, 1):
        common = {"projectUuid": tree["uuid"], "boardName": board["name"], "boardIndex": index}
        schematic, pcb = board.get("schematic"), board.get("pcb")
        if schematic and schematic.get("page"):
            for page_index, page in enumerate(schematic["page"], 1):
                targets.append({**common, "kind": "schematic", "uuid": page["uuid"],
                                "schematicUuid": schematic["uuid"], "name": page.get("name"),
                                "pageIndex": page_index})
        else:
            skipped.append({"target": {**common, "kind": "schematic"}, "status": "unsupported",
                            "applicable": False, "reason": "The board has no schematic page"})
        if pcb:
            targets.append({**common, "kind": "pcb", "uuid": pcb["uuid"], "name": pcb.get("name")})
        else:
            skipped.append({"target": {**common, "kind": "pcb"}, "status": "unsupported",
                            "applicable": False, "reason": "The board has no PCB document"})
    return targets, skipped


def execute(cli, session, script, target, evidence):
    value = cli.command(
        "invoke", "--session", session, "--code-file", str(script),
        "--args", json.dumps(target), "--timeout", "120000", timeout=130, evidence_file=evidence,
    )
    if not isinstance(value, dict):
        raise ReadError("The native DRC runner did not return an object")
    return value


def check(cli, session, target, path):
    try:
        raw = execute(cli, session, DRC_SCRIPT, target, path)
    except ReadError as error:
        raw = {"executionError": str(error)}
    return normalize(target, raw, path.name if path.is_file() else None)
