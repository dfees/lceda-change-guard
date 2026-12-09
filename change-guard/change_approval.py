"""Issue and consume a one-time approval for a registered, separately copied fixture."""
from argparse import Namespace
import hmac
from hashlib import sha256 as digest
import json
import os
from pathlib import Path
import re
from secrets import token_hex
import shutil
import sys
from time import time
from uuid import uuid4

sys.dont_write_bytecode = True

from baseline import source_fixture
from dry_run import load
from eda_review.evidence import folder, project_path, rel
from eda_snapshot.client import FIXTURE, ROOT, fixture_files, manifest, refuse_link, sha256, write_json
from guard_evidence import json_record
from preview import run as preview


TTL = 600
EDITOR = "change-guard/change_value.js"


class Refused(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def require(condition, code, message):
    if not condition:
        raise Refused(code, message)


def canonical(record):
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def seal(record, code):
    return hmac.digest(code.encode("ascii"), canonical(record), "sha256").hex()


def paths(identifier, *, create=False):
    require(bool(re.fullmatch(r"[a-f0-9]{32}", identifier)), "INVALID_ID", "确认编号格式无效。")
    logs = folder("evidence", "change-guard", "controlled", create=create)
    copies = folder("fixture", ".change-guard-controlled", create=create)
    run, work = logs / identifier, copies / identifier
    if create:
        run.mkdir()
        work.mkdir()
    return project_path(rel(run)), project_path(rel(work))


def tree_stamp(directory):
    root = project_path(rel(directory))
    files = sorted(fixture_files(root))
    result = {}
    directory_stat = root.stat()
    for path in files:
        stat = path.stat()
        require(stat.st_nlink == 1, "PATH_ALIAS", "副本包含硬链接，拒绝使用。")
        result[path.relative_to(root).as_posix()] = {
            "sha256": sha256(path), "fileId": [stat.st_dev, stat.st_ino]
        }
    return {"directoryId": [directory_stat.st_dev, directory_stat.st_ino], "files": result}


def hashes(stamp):
    return {name: row["sha256"] for name, row in stamp["files"].items()}


def copy_files(source, destination, expected):
    project_path(rel(source))
    project_path(rel(destination.parent))
    destination.mkdir()
    for name in sorted(expected):
        parts = Path(name)
        require(not parts.is_absolute() and ".." not in parts.parts and parts.as_posix() == name,
                "PATH_ALIAS", "副本文件清单不是规范相对路径。")
        path = project_path(rel(source / parts))
        require(path.stat().st_nlink == 1, "PATH_ALIAS", "源输入包含硬链接。")
        output = destination / parts
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, output)
    require(hashes(tree_stamp(destination)) == expected, "COPY_HASH", "复制件与登记哈希不符。")


def locally(path):
    absolute = path.absolute()
    return project_path(rel(absolute))


def inspect_inputs(plan_path, constraint_path, baseline_path):
    plan_path, constraint_path, baseline_path = map(locally, (plan_path, constraint_path, baseline_path))
    base, base_sha = load(baseline_path)
    sample = base.get("fixture")
    try:
        source, expected = source_fixture(sample)
    except (KeyError, TypeError) as error:
        raise Refused("FIXTURE_SCOPE", "只允许已经登记的独立验收试件。") from error
    source = project_path(rel(source))
    require(source.is_relative_to(FIXTURE), "FIXTURE_SCOPE", "登记源不在允许的测试目录。")
    require(manifest(source) == expected, "SOURCE_MISMATCH", "登记源工程的内容已变化。")
    snapshot_path = project_path(rel(baseline_path.with_name("snapshot.json")))
    integrity, _ = json_record(project_path(rel(baseline_path.with_name("input-integrity.json"))))
    require(integrity.get("origin") == rel(source) and integrity.get("beforeSha256") == expected
            and integrity.get("afterSha256") == expected and integrity.get("inputUnchanged") is True,
            "SOURCE_MISMATCH", "基线证据未绑定同一登记源和完整文件哈希。")
    plan, plan_sha = load(plan_path)
    preview_result = preview(Namespace(snapshot=snapshot_path, constraints=constraint_path,
                                       plan=plan_path, baseline=baseline_path))
    require(preview_result["status"] == "eligible", "PREVIEW_REJECTED", preview_result.get("reason", "预览未通过。"))
    values = preview_result["valueCheck"]
    require(values["sha256"]["plan"] == plan_sha and preview_result["baseline"]["manifestSha256"] == base_sha,
            "INPUT_CHANGED", "预览期间输入发生变化。")
    change = values["proposedChange"]
    # Independent specimens currently have one schematic page and one PCB.
    documents = preview_result["baseline"]["documents"]
    require(len(documents) == 1 and len(documents[0]["schematicPageUuids"]) == 1
            and documents[0]["board"] == change["board"], "DOCUMENT_SCOPE", "只允许登记的小型单页受控试件。")
    return {"fixture": sample, "format": source.suffix.lower()[1:],
            "source": rel(source), "sourceManifest": expected, "baseline": rel(baseline_path),
            "baselineManifestSha256": base_sha, "snapshotSha256": plan["baselineSha256"],
            "constraints": rel(constraint_path), "constraintsSha256": plan["constraintsSha256"],
            "plan": rel(plan_path), "planFileSha256": plan_sha,
            "canonicalPlan": plan, "canonicalPlanSha256": digest(canonical(plan)).hexdigest(),
            "documents": documents[0], "change": change, "editorScriptSha256": sha256(project_path(EDITOR))}


def propose(plan_path, constraint_path, baseline_path):
    bound = inspect_inputs(plan_path, constraint_path, baseline_path)
    identifier = uuid4().hex
    run, work = paths(identifier, create=True)
    source = project_path(bound["source"])
    target = work / "output" / source.name
    copy_files(source.parent, target.parent, bound["sourceManifest"])
    issued = int(time())
    record = {"schemaVersion": 1, "id": identifier, **bound, "target": rel(target),
              "targetStamp": tree_stamp(target.parent), "issuedAtEpoch": issued, "expiresAtEpoch": issued + TTL}
    code = token_hex(8).upper()
    write_json(run / "proposal.json", record)
    write_json(run / "seal.json", {"seal": seal(record, code)})
    return record, code


def current(record, work):
    original = inspect_inputs(*(project_path(record[key]) for key in ("plan", "constraints", "baseline")))
    require(canonical({key: record.get(key) for key in original}) == canonical(original), "INPUT_CHANGED", "绑定的计划或来源发生变化。")
    source = project_path(original["source"])
    target = work / "output" / source.name
    require(record["target"] == rel(target), "PATH_ALIAS", "目标路径与登记的唯一输出副本不符。")
    target = project_path(record["target"])
    require(not source.samefile(target) and not source.parent.samefile(target.parent),
            "PATH_ALIAS", "目标指向原件或原工程目录。")
    require(tree_stamp(target.parent) == record["targetStamp"],
            "TARGET_CHANGED", "目标副本内容或文件身份已改变，请重新预览。")
    return target


def check_time(record):
    now = time()
    require(record["issuedAtEpoch"] <= now < record["expiresAtEpoch"],
            "EXPIRED", "一次性确认已过期。")
    return now


def proposal(identifier):
    run, work = paths(identifier)
    record, proposal_hash = load(project_path(rel(run / "proposal.json")))
    require(record.get("id") == identifier, "PLAN_TAMPERED", "确认编号与提案不符。")
    return record, proposal_hash, run, work


def consume(identifier, code):
    record, proposal_hash, run, work = proposal(identifier)
    receipt = run / "approval-receipt.json"
    require(not receipt.exists(), "ALREADY_USED", "这份确认已使用。")
    require(isinstance(code, str) and re.fullmatch(r"[0-9a-fA-F]{16}", code.strip()),
            "CONFIRMATION_REQUIRED", "需要手动输入此提案的一次性确认码。")
    expected, _ = json_record(project_path(rel(run / "seal.json")))
    require(hmac.compare_digest(seal(record, code.strip().upper()), expected["seal"]),
            "CONFIRMATION_INVALID", "确认码与这份计划和输出副本不匹配。")
    check_time(record)
    target = current(record, work)
    approved = check_time(record)
    try:
        with receipt.open("x", encoding="utf-8") as file:
            file.write(canonical({"kind": "explicit_one_time_confirmation", "approvedAtEpoch": approved,
                                  "proposalSha256": proposal_hash, "canonicalPlanSha256": record["canonicalPlanSha256"],
                                  "target": record["target"], "targetStamp": record["targetStamp"]}).decode("utf-8") + "\n")
            file.flush()
            os.fsync(file.fileno())
    except FileExistsError as error:
        raise Refused("ALREADY_USED", "这份确认已使用。") from error
    return record, run, work, target
