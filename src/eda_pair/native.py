"""Isolate an EPRJ3 tree and bind a fresh schematic capture to its own offline session."""
from contextlib import contextmanager
from hashlib import sha256
import json
import msvcrt
from pathlib import Path
import shutil
from time import sleep

from .environment import BASE, EXE, PROFILE, ROOT, eda_problem
from eda_snapshot import client as c
from eda_snapshot.reader import SnapshotReader, generate_snapshot
from eda_snapshot.native_drc import check, project_targets, execute
from eda_snapshot.review_capture import attest
from eda_snapshot.drc_result import summarize
from eda_review import evidence

EVIDENCE = ROOT / "evidence"
NATIVE = {".eprj3", ".esch2", ".ecfg", ".epcb2"}


class Incomplete(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Incomplete(reason)


def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def local_project(value):
    raw = str(value).strip()
    require(raw and not raw.startswith(("\\\\", "//")), "请分别选择本机改前、改后的完整工程。")
    path = Path(raw).absolute()
    require(path.suffix.lower() == ".eprj3" and path.is_file() and path.resolve() == path,
            "文件不存在或路径不可核验，请选择完整的 .eprj3。")
    require(not path.is_relative_to(EVIDENCE) and path.parent != Path(path.anchor), "请选择独立的原始输入目录。")
    for item in (path, *path.parents):
        c.refuse_link(item)
    return path


def native_files(project):
    files = {}
    for item in c.fixture_files(project.parent):
        suffix = item.suffix.lower()
        require(suffix != ".eprj2", "输入目录内还有其他工程。")
        if suffix in NATIVE:
            require(item.stat().st_nlink == 1, "不支持链接文件。")
            files[item.relative_to(project.parent).as_posix()] = c.sha256(item)
    require(sum(Path(name).suffix.lower() == ".eprj3" for name in files) == 1 and
            any(Path(name).suffix.lower() == ".esch2" for name in files),
            "每个工程目录须包含一个 .eprj3 和配套原理图。")
    return files


@contextmanager
def bridge():
    if BASE == ROOT:
        # The public installer does not create the lock until the first session.
        with c.bridge_lock():
            yield
        return
    # A separate, already initialized offline workspace owns its own existing lock.
    lock = BASE / ".local/stage2-bridge.lock"
    c.refuse_link(lock)
    with lock.open("rb") as stream:
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as err:
            raise Incomplete("本机 EDA 正忙，请等待当前任务结束。") from err
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


class SchematicReader(SnapshotReader):
    def pcb(self, name, document):
        return {"status": "not_applicable"}


class BoundCli(c.Cli):
    def __init__(self, copy):
        self.copy = copy
        self.owned = None

    def assert_bound(self, session):
        rows = super().command("session", "list")
        require(len(rows) == 1 and session == self.owned and rows[0].get("sessionId") == session
                and rows[0].get("status") == "alive" and c.same_path(rows[0].get("path"), self.copy),
                "会话与当前副本不一致，已停止读取。")

    def command(self, *args, **kwargs):
        if args[0] == "open":
            require(not super().command("session", "list"), "已有会话，已停止。")
            result = super().command(*args, **kwargs)
            require(result.get("headless") and c.same_path(result.get("path"), self.copy)
                    and result.get("sessionId"), "未打开指定的无界面副本。")
            self.owned = result["sessionId"]
            return result
        if args[:2] == ("session", "close"):
            self.assert_bound(args[3])
        if args[0] == "stop":
            for _ in range(4):
                listed = super().command("session", "list")
                c.write_json(self.copy.parent.parent / "post-close.json",
                             [{"own": item.get("sessionId") == self.owned, "status":item.get("status")} for item in listed])
                if all(item.get("sessionId") == self.owned and item.get("status") == "closed" for item in listed):
                    break
                sleep(0.5)
            else:
                raise Incomplete("尚有其它会话，拒绝停止服务。")
        if args[0] == "invoke":
            require(self.owned and args[2] == self.owned, "只读调用的会话未绑定。")
        return super().command(*args, **kwargs)


def capture_placement(cli, session, folder, tree):
    """Optional independent reference. Never used to grant or deny a schematic permission."""
    reader = SnapshotReader(cli, session, folder/"api", tree["uuid"])
    data = {"project":tree["uuid"], "boards":[]}
    for i,board in enumerate(b for b in tree["tree"] if b["itemType"]=="Board"):
        cli.assert_bound(session)
        try:
            pcb=reader.pcb(f"placement-{i}",board.get("pcb"))
            row={"name":board["name"],"schematic":board["schematic"]["uuid"],
                 "pcb":pcb.get("uuid"),"status":pcb["status"],"components":pcb.get("components")}
        except (c.ReadError, KeyError, ValueError, TypeError, AttributeError):
            row={"name":board.get("name"),"status":"unavailable"}
        if row.get("status")=="ok" and row.get("pcb"):
            cli.assert_bound(session)
            target = dict(projectUuid=tree["uuid"],pcbUuid=row["pcb"])
            js = ROOT/"change-guard/read_copper.js"
            try:
                execute(cli,session,js,target,folder/"api"/f"placement-{i}-copper.json")
                row["copper"] = "captured"
            except c.ReadError:
                row["copper"] = "unavailable"
        data["boards"].append(row)
        cli.assert_bound(session)
    c.write_json(folder/"placement.json",data)


def collect(cli, session, folder, placement=False):
    cli.assert_bound(session)
    tree = c.wait_for_tree(cli, session)
    api = folder / "api"
    api.mkdir(parents=True)
    c.write_json(api / "tree.json", tree)
    model = generate_snapshot(tree, SchematicReader(cli, session, api, tree["uuid"]))
    model["source"] = {"kind": "eda_capture", "format": "eprj3", "scope": "schematic_only"}
    c.write_json(folder / "project.json", model)
    targets, _ = project_targets(tree)
    checks = [check(cli, session, target, folder / f"target-{index}.raw.json")
              for index, target in enumerate(targets, 1) if target["kind"] == "schematic"]
    c.write_json(folder / "drc.json", {"schemaVersion": 1, "step": 6, "project": model["project"],
                                       "checks": checks, "summary": summarize(checks)})
    cli.assert_bound(session)
    if placement:
        capture_placement(cli, session, folder, tree)
    return model


def acquire(source, files, out, placement=False):
    out.mkdir()
    folder = out / "capture"
    copy = out / "isolated" / source.name
    for name in files:
        dest = copy.parent / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        src = source.parent / name
        require(src.resolve() == src, "源文件路径已变化。")
        shutil.copyfile(src, dest)
    require(c.manifest(copy) == files, "隔离副本校验失败。")
    cli = BoundCli(copy)
    try:
        with c.editor_session(cli, copy, out) as session:
            model = collect(cli, session, folder, placement)
    finally:
        after = native_files(source)
        c.write_json(out / "input-integrity.json", {
            "selectedPathSha256": fingerprint(str(source)), "beforeSha256": files, "afterSha256": after,
            "inputUnchanged": after == files, "isolatedPathSha256": fingerprint(str(copy)),
            "copyBeforeSha256": files, "copyAfterSha256": c.manifest(copy)})
    require(files == after, "采集期间源文件已变化。")
    meta = json.loads((out / "session.json").read_bytes())
    require(meta["opened"]["sessionId"] == session == meta["closed"]["sessionId"]
            and c.same_path(meta["opened"]["path"], copy) and meta["closed"]["status"] == "closed"
            and meta["after"]["connected"] is False, "副本路径或关闭记录未确认。")
    attest(out, [folder])
    if placement:
        manifest = folder/"capture.json"
        record = evidence.readlocal(manifest)
        for file in [folder/"placement.json", folder/"api/tree.json", *sorted((folder/"api").glob("placement-*.json"))]:
            record["files"][file.relative_to(folder).as_posix()] = c.sha256(file)
        c.write_json(manifest,record)
    checks = evidence.verify_native(folder / "project.json", model, folder / "drc.json")
    require(checks and all(row["status"] in {"pass", "violation"} for row in checks),
            "原理图原生检查没有完整执行。")
    binding = {"selectedPathSha256": fingerprint(str(source)), "manifestSha256": fingerprint(files),
               "sessionSha256": fingerprint(session), "projectIdSha256": fingerprint(model["project"]["uuid"]),
               "nativeEvidenceSha256": c.sha256(folder / "capture.json"),
               "pathAndSessionMatched": True, "sessionClosed": True, "inputUnchanged": True}
    return model, binding, [{"page": row["target"]["name"], "status": row["status"],
                             "ruleCount": row.get("ruleGroupCount")} for row in checks]


@contextmanager
def runtime():
    """Only the CLI worker uses this isolated runtime, never the desktop process."""
    saved = c.FIXTURE, c.EXE, c.PROFILE
    try:
        c.FIXTURE, c.EXE, c.PROFILE = BASE / "fixture", BASE / EXE, BASE / PROFILE
        yield
    finally:
        c.FIXTURE, c.EXE, c.PROFILE = saved


def capture_pair(before, after, run, placement=False):
    inputs = [local_project(path) for path in (before, after)]
    require(not inputs[0].samefile(inputs[1]) and all(not ROOT.is_relative_to(p.parent) for p in inputs),
            "请选择两个不同的完整工程目录。")
    require(not any(p.parent.is_relative_to(q.parent) for p,q in (inputs, inputs[::-1])),
            "两个工程目录不能互相嵌套。")
    problem = eda_problem()
    if problem:
        raise Incomplete(problem)
    manifests = [native_files(p) for p in inputs]
    with bridge(), runtime():
        result = [acquire(path, files, run / role, placement)
                  for role, path, files in zip(("before", "after"), inputs, manifests)]
    require(result[0][1]["sessionSha256"] != result[1][1]["sessionSha256"], "两次采集复用了同一个会话。")
    require([native_files(p) for p in inputs] == manifests, "工程文件已变化，请重新采集。")
    return inputs, manifests, result
