"""Check the existing offline runtime without starting EDA or loading a model."""
import json
import os
from pathlib import Path

from eda_snapshot.client import ReadError, refuse_link, sha256

ROOT = Path(__file__).resolve().parents[2]
APP = ".local/eda-4.1.126/app"
EXE = APP + "/lceda-pro.exe"
PROFILE = ".local/profile/Documents/LCEDA-Pro/config.json"
EXE_SHA = "6595d03d5a4416fd7390bb07269384df3151a276d9aa2f345e2babed9f0633f4"


def location():
    explicit = os.environ.get("CG_PROJECT_ROOT")
    if explicit is None:
        return ROOT
    path = Path(explicit)
    if path.is_absolute() and not path.drive.startswith("\\"):
        return path
    return None


BASE = location()


def checked(relative):
    path = BASE / relative
    for parent in reversed(path.relative_to(BASE).parents):
        refuse_link(BASE / parent)
    refuse_link(path)
    if path.resolve(strict=True) != path:
        raise ValueError("unexpected path")
    return path


def verify_bootstrap():
    reference = (ROOT / "scripts/release_profile.js").read_text(encoding="utf-8").strip()
    actual = checked(APP + "/resources/app/stage1-profile.js").read_text(encoding="utf-8").strip()
    # The earlier local bootstrap omitted the release script's introductory comment.
    code = reference.partition("*/")[2].strip() if reference.startswith("/*") else reference
    if not code or actual not in (reference, code):
        return False
    package = json.loads(checked(APP + "/resources/app/package.json").read_bytes())
    return package.get("main") == "./stage1-profile.js"


def eda_problem():
    missing = "需要已配置的离线 EDA 4.1.126。请查看 docs/schematic-pair.md 或核对 CG_PROJECT_ROOT。"
    if BASE is None:
        return missing
    try:
        if sha256(checked(EXE)) != EXE_SHA or not verify_bootstrap():
            return missing
        settings = json.loads(checked(PROFILE).read_text(encoding="utf-8-sig"))
        if (settings.get("type") != "OFFLINE" or settings.get("APP_PROJECT_DIR") != [str(BASE / "fixture")]
                or not checked("fixture").is_dir()):
            return "隔离配置不匹配。仅支持已核验的离线测试环境。"
        lock = BASE / ".local/stage2-bridge.lock"
        if BASE != ROOT or lock.exists() or lock.is_symlink():
            if not checked(".local/stage2-bridge.lock").is_file() or lock.stat().st_nlink != 1:
                return missing
    except (OSError, ValueError, RuntimeError, AttributeError, ReadError):
        return missing
    return None
