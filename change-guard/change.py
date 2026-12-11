"""Preview, explicitly confirm and apply one approved value to an isolated EDA copy."""
import argparse
from getpass import getpass
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from change_approval import EDITOR, Refused, check_time, consume, copy_files, current, hashes
from change_approval import proposal, propose, require, tree_stamp
from copper_capture import capture_copper, compare_copper, compare_pours
from dry_run import before_values, load
from eco import add_copper, add_pour_definitions, compare, delta, facts, native_delta
from eda_review.evidence import project_path, readlocal, rel
from eda_snapshot.client import Cli, bridge_lock, editor_session, manifest, wait_for_tree, write_json
from eda_snapshot.native_drc import execute, project_targets
from eda_snapshot.review_capture import attest, capture


def expect(snapshot, change, key):
    values = before_values(snapshot, change["board"], change["ref"])
    require(all(value == change[key] for value in values.values()), "OLD_VALUE_DRIFT" if key == "before" else "READBACK_MISMATCH",
            f"原理图、PCB 或 BOM 的{'改前' if key == 'before' else '改后'}值不符。")
    return values


def edit_args(tree, record):
    change, docs = record["change"], record["documents"]
    targets, skipped = project_targets(tree)
    require(not skipped and len(targets) == 2 and {t["boardName"] for t in targets} == {change["board"]}
            and {t["kind"] for t in targets} == {"schematic", "pcb"}, "DOCUMENT_SCOPE", "实际隔离项目的板卡或文档范围变化。")
    sch = next(t for t in targets if t["kind"] == "schematic")
    pcb = next(t for t in targets if t["kind"] == "pcb")
    require(sch["uuid"] == docs["schematicPageUuids"][0] and sch["schematicUuid"] == docs["schematicUuid"]
            and pcb["uuid"] == docs["pcbUuid"], "DOCUMENT_SCOPE", "实际原理图或 PCB UUID 与批准的基线不符。")
    return {"projectUuid": tree["uuid"], "page": sch["uuid"], "schematicUuid": sch["schematicUuid"], "pcb": pcb["uuid"],
            "projectFormat": record["format"],
            **{name: change[name] for name in ("ref", "before", "after")}}


def session_capture(staging, path, record, target_work, *, allow_edit=False):
    path.mkdir()
    out = path / "capture"
    cli = Cli()
    source = project_path(record["source"])
    try:
        with editor_session(cli, staging, path) as session:
            tree = wait_for_tree(cli, session)
            args = edit_args(tree, record)
            capture(cli, session, tree, out, record["format"])
            capture_copper(cli, session, tree, out)
            if allow_edit:
                snapshot = readlocal(out / "project.json")
                expect(snapshot, record["change"], "before")
                frozen, _ = load(project_path(rel(project_path(record["baseline"]).with_name("snapshot.json"))))
                difference = delta(facts(frozen), facts(snapshot))
                if difference:
                    write_json(path / "baseline-drift.json", list(difference.values()))
                    raise Refused("BASELINE_DRIFT", "副本实际改前对象与已绑定基线不一致。")
                native = readlocal(out / "drc.json")
                require(all(row["status"] in ("pass", "violation") and row["detailsStatus"] == "provided"
                            for row in native["checks"]) and len(native["checks"]) == 2,
                        "DRC_NOT_VERIFIED", "原生改前检查没有完整结果。")
                current(record, target_work)
                check_time(record)
                result = execute(cli, session, project_path(EDITOR), args, path / "edit.raw.json")
                require(result.get("applied") is True and all(result.get(field) == record["change"][field]
                                                             for field in ("ref", "before", "after")),
                        "EDIT_UNVERIFIED", "嘉立创未证实获准动作的保存与即时读回。")
    finally:
        now = manifest(source)
        write_json(path / "input-integrity.json", {"source": record["source"], "beforeSha256": record["sourceManifest"],
                                                  "afterSha256": now, "inputUnchanged": now == record["sourceManifest"]})
        require(now == record["sourceManifest"], "SOURCE_CHANGED", "源工程内容发生变化。")
    attest(path, [out])
    return out / "project.json"


def promote(staging, target, previous, expected, original):
    require(not previous.exists() and not previous.is_symlink(), "TARGET_CHANGED", "目标保留目录已存在。")
    require(tree_stamp(target) == original, "TARGET_CHANGED", "交付前目标文件身份或内容发生变化。")
    target.rename(previous)
    try:
        require(tree_stamp(previous) == original, "TARGET_CHANGED", "移交过程中检测到目标文件变化。")
        staging.rename(target)
        require(tree_stamp(target) == expected, "PUBLICATION_HASH", "输出目录与已验证副本哈希或身份不符。")
    except (Exception, KeyboardInterrupt):
        if target.exists() and not staging.exists() and tree_stamp(target)["directoryId"] == expected["directoryId"]:
            target.rename(staging)
        if not target.exists():
            previous.rename(target)
        raise


def apply(identifier, code):
    record, run, work, target = consume(identifier, code)
    expected = record["sourceManifest"]
    staging, backup, previous = (work / name for name in ("staging", "backup", "previous-output"))
    change = record["change"]
    result = {"schemaVersion": 1, "id": identifier, "target": record["target"], "format": record["format"],
              "source": record["source"], "evidence": rel(run), "status": "failed", "change": change}
    try:
        copy_files(target.parent, backup, expected)
        copy_files(target.parent, staging, expected)
        result["backup"] = rel(backup)
        with bridge_lock():
            left = session_capture(staging / target.name, run / "initial", record, work, allow_edit=True)
            after_save = tree_stamp(staging)
            right = session_capture(staging / target.name, run / "reopened", record, work)
        before, after = readlocal(left), readlocal(right)
        eco = add_copper(compare(before, after, change), compare_copper(left, right, before, after))
        add_pour_definitions(eco, compare_pours(left, right, before, after))
        values = {"before": before_values(before, change["board"], change["ref"]),
                  "after": before_values(after, change["board"], change["ref"])}
        eco["valueReadback"] = values
        # Always keep the measured deltas, even if a native check cannot be compared.
        write_json(run / "eco.json", eco)
        result.update(eco=rel(run / "eco.json"), values=values, savedCandidate=rel(staging / target.name))
        native = native_delta(before, after, left, right)
        eco["nativeDrc"] = native
        if native["unlocatedAfter"]:
            eco["unverified"].append("残留原生规则缺少对象级位置，无法证明没有新的对象违规")
        write_json(run / "eco.json", eco)
        expect(after, change, "after")
        require(not eco["outsideScope"] and not eco["missingExpected"], "ECO_SCOPE", "读回差分与获准的单一变更不一致。")
        require(not native["added"] and not native["unlocatedAfter"], "DRC_REGRESSION", "原生检查有新增项或无法定位的残留项。")
        current(record, work)
        check_time(record)
        final = tree_stamp(staging)
        changed = sorted(name for name in expected.keys() | hashes(final).keys() if expected.get(name) != hashes(final).get(name))
        require(changed, "PERSISTENCE_MISSING", "保存并重开后没有可核验的落盘变化。")
        write_json(run / "commit-ready.json", {"output": rel(target.parent), "retainedOriginal": rel(previous),
                                              "backup": rel(backup), "staging": rel(staging), "savedSha256": hashes(after_save),
                                              "reopenedSha256": hashes(final)})
        require(hashes(tree_stamp(backup)) == expected, "BACKUP_CHANGED", "交付前备份校验失败。")
        promote(staging, target.parent, previous, final, record["targetStamp"])
        result.update(status="applied", outputManifest=hashes(final), changedFiles=changed)
        result.pop("savedCandidate", None)
    except (Exception, KeyboardInterrupt) as error:
        result.update(errorCode=getattr(error, "code", "EDIT_FAILED"), reason=str(error) or "本次执行中断。")
    finally:
        checks = (
            ("sourceUnchanged", lambda: manifest(project_path(record["source"])) == expected),
            ("backupVerified", lambda: backup.is_dir() and hashes(tree_stamp(backup)) == expected),
            ("targetStillOriginal", lambda: target.parent.is_dir() and tree_stamp(target.parent) == record["targetStamp"]),
        )
        for field, check in checks:
            try:
                result[field] = check()
            except (OSError, ValueError, RuntimeError) as error:
                result[field] = False
                result.setdefault("auditErrors", {})[field] = str(error)
        if result["status"] == "applied" and not (result["sourceUnchanged"] and result["backupVerified"]):
            result.update(status="failed", errorCode="INTEGRITY_AUDIT_FAILED", reason="最终完整性复核未通过，请保留备份。")
        write_json(run / "result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    prepare = subs.add_parser("prepare", help="只创建候选副本和人工确认预览")
    for option in ("plan", "constraints", "baseline"):
        prepare.add_argument(f"--{option}", type=Path, required=True)
    confirm = subs.add_parser("apply", help="由操作员现场输入本次确认码")
    confirm.add_argument("id")
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            record, code = propose(args.plan, args.constraints, args.baseline)
            print(json.dumps({key: record[key] for key in ("id", "target", "change", "canonicalPlanSha256",
                       "snapshotSha256", "sourceManifest", "expiresAtEpoch")}, ensure_ascii=False, indent=2))
            print(f"一次性确认码（不要写进日志） {code}", flush=True)
            return 0
        record, _, _, _ = proposal(args.id)
        require(sys.stdin.isatty(), "CONFIRMATION_REQUIRED", "请在交互终端手动确认。")
        print(json.dumps({key: record[key] for key in ("id", "target", "change", "canonicalPlanSha256",
                                                      "snapshotSha256", "expiresAtEpoch")}, ensure_ascii=False, indent=2))
        result = apply(args.id, getpass("输入上述改动的一次性确认码："))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "applied" else 1
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as error:
        print(json.dumps({"status": "refused", "code": getattr(error, "code", "INPUT_NOT_VERIFIED"),
                          "reason": str(error)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
