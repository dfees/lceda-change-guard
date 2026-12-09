"""Validate explicitly approved board mappings and acceptance constraints."""
from dataclasses import dataclass


class ContractError(ValueError):
    pass


SECTIONS = {
    "approvedValueChanges": ("board", "ref"),
    "approvedEndpointChanges": ("board", "ref", "pin"),
    "protectedNets": ("board", "net"),
    "protectedPins": ("board", "ref", "pin"),
    "requiredBom": ("board", "ref", "side"),
    "exceptions": ("board", "ref", "kind"),
}
REQUIRED = {"approvedValueChanges", "protectedNets", "protectedPins", "requiredBom"}


def token(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def require(condition, reason):
    if not condition:
        raise ContractError(reason)


@dataclass(frozen=True)
class Contract:
    document: str
    id: str
    boards: tuple
    entries: dict

    def origin(self, section, key):
        return {"document": self.document, "constraintId": self.id,
                "pointer": f"/{section}/{self.entries[section][key][0]}"}


def parse_contract(raw, document):
    require(isinstance(raw, dict) and type(raw.get("schemaVersion")) is int
            and raw["schemaVersion"] == 1 and token(raw.get("id")), "Invalid constraint document version or ID")
    require(set(raw) <= {"schemaVersion", "id", "boards", *SECTIONS}, "Unknown constraint section")
    boards = raw.get("boards")
    require(isinstance(boards, list) and boards, "At least one explicit board mapping is required")
    keys = set()
    for board in boards:
        require(isinstance(board, dict) and set(board) == {"id", "before", "after"}
                and token(board["id"]) and board["id"] not in keys, "Missing or duplicate board mapping ID")
        for side in ("before", "after"):
            selector = board[side]
            require(isinstance(selector, dict) and token(selector.get("name"))
                    and set(selector) <= {"name", "schematicUuid", "pcbUuid"}
                    and all(token(value) for value in selector.values()), f"Invalid {side} board selector")
        keys.add(board["id"])

    entries = {}
    for section, identity in SECTIONS.items():
        rows = raw.get(section, [] if section not in REQUIRED else None)
        require(isinstance(rows, list), f"Missing or invalid explicit list {section}")
        entries[section] = index = {}
        for offset, row in enumerate(rows):
            require(isinstance(row, dict) and all(token(row.get(key)) for key in identity)
                    and row["board"] in keys and token(row.get("reason")), f"Invalid constraint {section}/{offset}")
            expected = set(identity) | {"reason"}
            if section in {"approvedValueChanges", "approvedEndpointChanges"}:
                expected |= {"before", "after"}
                require({"before", "after"} <= row.keys()
                        and all(value is None or token(value) for value in (row["before"], row["after"]))
                        and row["before"] != row["after"], f"Invalid before/after pair at {section}/{offset}")
            if section == "requiredBom":
                expected.add("quantity")
                require(row["side"] in {"schematic", "pcb"} and type(row.get("quantity")) is int
                        and row["quantity"] == 1, "Required BOM uses quantity 1 per board, side and designator")
            if section == "exceptions":
                require(row["kind"] in {"omit_bom", "pcb_only"}, f"Unsupported exception at {section}/{offset}")
            key = tuple(row[name] for name in identity)
            require(set(row) == expected and key not in index, f"Unknown field or duplicate key at {section}/{offset}")
            index[key] = (offset, row)
    return Contract(document, raw["id"], tuple(boards), entries)
