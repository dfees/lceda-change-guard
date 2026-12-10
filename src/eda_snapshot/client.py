"""Project-local fixture handling and the LCEDA offline CLI session."""
from contextlib import contextmanager
from hashlib import file_digest
import json
import msvcrt
import os
from pathlib import Path
import shutil
import stat
import subprocess
from time import monotonic, sleep


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "fixture"
EXE = ROOT / ".local/eda-4.1.126/app/lceda-pro.exe"
PROFILE = ROOT / ".local/profile/Documents/LCEDA-Pro/config.json"
SNAPSHOT = Path(__file__).with_name("read.js")
PROJECT_SUFFIXES = {".eprj2", ".eprj3"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ReadError(Exception):
    """An input, CLI, or connection could not be verified."""


def write_json(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def refuse_link(path):
    item = path.lstat()
    if stat.S_ISLNK(item.st_mode) or (
        getattr(item, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ReadError(f"Fixture contains a link or junction: {path}")


def fixture_files(folder):
    refuse_link(folder)
    for path in sorted(folder.iterdir()):
        refuse_link(path)
        if path.is_dir():
            yield from fixture_files(path)
        elif path.is_file():
            yield path
        else:
            raise ReadError(f"Unsupported fixture entry: {path}")


def select_fixture(kind):
    refuse_link(FIXTURE)
    if kind == "official":
        folder = FIXTURE / "original"
        refuse_link(folder)
        candidates = sorted(path for path in folder.glob("*.eprj2") if path.is_file())
    else:
        folder = FIXTURE / "stage2"
        if not folder.is_dir():
            raise ReadError("fixture/stage2 is missing")
        candidates = [path for path in fixture_files(folder)
                      if path.suffix.casefold() in PROJECT_SUFFIXES]
    if len(candidates) != 1:
        raise ReadError(f"Expected exactly one {kind} fixture, found {len(candidates)}")
    refuse_link(candidates[0])
    return candidates[0]


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def manifest(project):
    refuse_link(project)
    files = [project] if project.suffix.casefold() == ".eprj2" else fixture_files(project.parent)
    return {path.relative_to(project.parent).as_posix(): sha256(path) for path in files}


def copy_fixture(source, name, original_manifest, *, work_folder=".stage2-work"):
    work_root = FIXTURE / work_folder
    work_root.mkdir(exist_ok=True)
    refuse_link(work_root)
    work = work_root / name
    work.mkdir()
    for relative in original_manifest:
        original = source.parent / relative
        target = work / relative
        refuse_link(original)
        if original.resolve() != original:
            raise ReadError(f"Fixture file resolved through a link: {original}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target)
    project = work / source.name
    if manifest(project) != original_manifest:
        raise ReadError("Work copy does not match the source manifest")
    return project


def same_path(value, path):
    return isinstance(value, str) and os.path.normcase(os.path.abspath(value)) == os.path.normcase(str(path))


class Cli:
    def command(self, *args, timeout=30, evidence_file=None):
        try:
            process = subprocess.run(
                [str(EXE), *args], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                encoding="utf-8", timeout=timeout, creationflags=NO_WINDOW,
            )
            if evidence_file is not None:
                evidence_file.write_text(process.stdout, encoding="utf-8")
            result = json.loads(process.stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise ReadError(f"{' '.join(args[:2])}: {error}") from error
        if not isinstance(result, dict) or process.returncode or result.get("ok") is not True:
            detail = result.get("error", result) if isinstance(result, dict) else result
            raise ReadError(f"{' '.join(args[:2])}: {detail}")
        if "value" not in result:
            raise ReadError(f"{args[0]} returned no value field")
        return result["value"]

    def invoke(self, session, operation, uuid=None):
        data = {"operation": operation, "uuid": uuid}
        return self.command(
            "invoke", "--session", session, "--code-file", str(SNAPSHOT),
            "--args", json.dumps(data), "--timeout", "120000", timeout=130,
        )


def start_editor(cli, record):
    deadline = monotonic() + 25
    while monotonic() < deadline:
        doctor = cli.command("doctor")
        if doctor.get("connected"):
            if doctor.get("endpoint") != record["before"].get("endpoint") or doctor.get("versionMatch") is not True:
                raise ReadError("The bridge endpoint or client version changed")
            mode = cli.command("mode", "query")
            if mode.get("mode") != "OFFLINE":
                raise ReadError("The project editor is not in offline mode")
            record["started"] = doctor
            record["mode"] = mode
            return
        sleep(1)
    raise ReadError("The project editor did not start")


@contextmanager
def bridge_lock():
    """Serialize Stage 2 clients while they own the same project-local bridge."""
    lock_path = ROOT / ".local/stage2-bridge.lock"
    if lock_path.exists():
        refuse_link(lock_path)
    with lock_path.open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ReadError("Another Stage 2 run owns the project bridge") from error
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def editor_session(cli, project, evidence):
    if not EXE.is_file() or not (EXE.parent / "resources/app/stage1-profile.js").is_file():
        raise ReadError("The isolated Stage 1 client is missing")
    settings = json.loads(PROFILE.read_text(encoding="utf-8-sig"))
    if settings.get("type") != "OFFLINE" or settings.get("APP_PROJECT_DIR") != [str(FIXTURE)]:
        raise ReadError("The Stage 1 editor profile is not scoped to the offline fixture directory")

    record = {"before": cli.command("doctor")}
    if record["before"].get("connected") is not False:
        raise ReadError("The project bridge is already running")
    owner = None
    session = None
    try:
        with (evidence / "editor.log").open("wb") as stream:
            owner = subprocess.Popen(
                [str(EXE), "--owner"], cwd=ROOT, stdin=subprocess.DEVNULL,
                stdout=stream, stderr=subprocess.STDOUT,
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        start_editor(cli, record)
        path_args = ("--path", project.as_posix()) if project is not None else ()
        opened = cli.command("open", *path_args, "--headless", "true", timeout=55)
        session = opened.get("sessionId")
        record["opened"] = opened

        def matches_opened(row):
            return same_path(row.get("path"), project) if project is not None else row.get("path") in (None, "")

        if not isinstance(session, str) or not session or not matches_opened(opened):
            raise ReadError("The editor did not confirm the requested project copy or empty editor")
        sessions = cli.command("session", "list")
        if not any(row.get("sessionId") == session and row.get("status") == "alive"
                   and matches_opened(row) for row in sessions):
            raise ReadError("The editor did not list the requested live session")
        yield session
    finally:
        try:
            try:
                if session:
                    record["closed"] = cli.command("session", "close", "--session", session, "--destroy")
                    if record["closed"].get("status") != "closed":
                        raise ReadError("The editor did not confirm session closure")
            finally:
                if owner is not None and owner.poll() is None:
                    try:
                        doctor = cli.command("doctor")
                        if doctor.get("connected") and doctor.get("endpoint") == record["before"].get("endpoint"):
                            record["stop"] = cli.command("stop")
                            owner.wait(timeout=12)
                    finally:
                        if owner.poll() is None:
                            owner.terminate()
                            owner.wait(timeout=8)
                            record["terminatedOwnedProcess"] = True
                record["after"] = cli.command("doctor")
                if record["after"].get("connected") is not False:
                    raise ReadError("Project bridge is still connected after cleanup")
        finally:
            write_json(evidence / "session.json", record)


def wait_for_tree(cli, session, timeout=50):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        tree = cli.invoke(session, "tree")
        if (isinstance(tree, dict) and tree.get("ready") is True
                and tree.get("uuid") and isinstance(tree.get("tree"), list)):
            return tree
        sleep(2)
    raise ReadError("The project session opened but did not return a populated project tree")
