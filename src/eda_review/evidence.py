"""Bind native DRC evidence to the exact snapshot and expected documents."""
import json
from pathlib import Path

from eda_snapshot.client import ROOT, refuse_link, sha256
from eda_snapshot.drc_result import normalize


class EvidenceError(ValueError):
    pass


def project_path(relative):
    path = ROOT / relative
    if not path.is_relative_to(ROOT) or path.resolve(strict=True) != path:
        raise EvidenceError("证据路径未位于项目内的固定位置")
    for item in (path, *path.relative_to(ROOT).parents):
        refuse_link(item if item.is_absolute() else ROOT / item)
    return path


def rel(path):
    return path.relative_to(ROOT).as_posix()


def folder(base, *names, create=False):
    path = project_path(base)
    for name in names:
        path = path / name
        if create:
            path.mkdir(exist_ok=True)
        refuse_link(path)
    return path


def readlocal(path):
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(ROOT):
        raise EvidenceError("Review input resolves outside the project")
    return json.loads(resolved.read_text(encoding="utf-8-sig"))


def require(condition, reason):
    if not condition:
        raise EvidenceError(reason)


def verify_native(snapshot_path, snapshot, drc_path):
    require(drc_path is not None, "没有本次快照的实际原生 DRC 记录")
    drc_path = drc_path.resolve(strict=True)
    folder = snapshot_path.parent.resolve(strict=True)
    require(drc_path == folder / "drc.json" and snapshot_path.resolve() == folder / "project.json",
            "原生 DRC 须与受检快照来自同一次捕获")
    bundle = readlocal(folder / "capture.json")
    require(bundle.get("kind") == "local_native_capture", "缺少真实 EDA 捕获记录")
    files = bundle.get("files", {})
    required = {"project.json", "drc.json", "../session.json", "../input-integrity.json"}
    require(required <= files.keys(), "捕获清单不完整")

    def verify_file(name):
        file = (folder / name).resolve(strict=True)
        require(file.is_relative_to(ROOT) and sha256(file) == files.get(name), f"捕获校验值不符 {name}")

    for name in sorted(required):
        verify_file(name)
    session = readlocal(folder.parent / "session.json")
    integrity = readlocal(folder.parent / "input-integrity.json")
    require(session.get("mode", {}).get("mode") == "OFFLINE"
            and session.get("started", {}).get("connected") is True
            and session.get("closed", {}).get("status") == "closed"
            and session.get("after", {}).get("connected") is False
            and integrity.get("inputUnchanged") is True
            and integrity.get("beforeSha256") == integrity.get("afterSha256"),
            "未证实隔离捕获、会话关闭或原件完整性")
    report = readlocal(drc_path)
    project = snapshot["project"]["uuid"]
    require(report.get("step") == 6 and report.get("project", {}).get("uuid") == project, "DRC 工程标识不符")

    expected = {}
    for board in snapshot["boards"]:
        pcb = board.get("pcb", {})
        schematic = board.get("schematic", {})
        if pcb.get("status") == "ok":
            expected["pcb", pcb.get("uuid")] = (board.get("name"), None)
        if schematic.get("status") == "ok":
            for page in schematic.get("pages", []):
                expected["schematic", page.get("uuid")] = (board.get("name"), schematic.get("uuid"))
    require(expected, "项目没有可证明已运行 DRC 的图页或 PCB")
    checks = {}
    for row in report.get("checks", []):
        target = row.get("target", {})
        key = target.get("kind"), target.get("uuid")
        if row.get("applicable") is False:
            continue
        require(target.get("projectUuid") == project and key in expected and key not in checks
                and expected[key] == (target.get("boardName"), target.get("schematicUuid")),
                "DRC 文档、板卡或原理图作用域不匹配")
        file = row.get("rawEvidence")
        require(isinstance(file, str) and Path(file).name == file and file.startswith("target-")
                and file.endswith(".raw.json") and file in files, "缺少 DRC 原始回包")
        verify_file(file)
        raw = readlocal(folder / file)
        require(raw.get("ok") is True and normalize(target, raw.get("value", {}), file) == row,
                "DRC 原始回包与步骤 6 状态不一致")
        checks[key] = row
    require(checks.keys() == expected.keys(), "原生 DRC 未覆盖快照的所有图页和 PCB")
    return list(checks.values())
