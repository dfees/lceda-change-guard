"""从已下载的固定版本安装包准备项目内离线运行环境。"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eda_agent.model import MODEL, MODEL_SHA, RUNNER, RUNNER_SHA
from eda_snapshot.client import EXE, PROFILE, refuse_link, sha256, write_json


INPUTS = {
    "eda": "37d7aaf239cdb4397309c20d21aeaa0d5e214973b941aa384fc35fc5883fce36",
    "inno": "6989342c9b026a00a72a38f23b62a8e6a22cc5de69805cf47d68ac2fec993065",
    "llama": "1c61e1b217253870cd32b1f8b066c8d9873776b30a3f26720f33468361dd78f8",
    "model": MODEL_SHA,
}
EDA_EXE_SHA = "6595d03d5a4416fd7390bb07269384df3151a276d9aa2f345e2babed9f0633f4"


def expected(path, digest):
    if sha256(path) != digest:
        raise ValueError(f"SHA-256 核验失败 {path.name}")


def prepare(args):
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    refuse_link(local)
    for name in ("fixture", "evidence"):
        folder = ROOT / name
        folder.mkdir(exist_ok=True)
        refuse_link(folder)
    inputs = {name: digest for name, digest in INPUTS.items() if not args.eda_only or name in {"eda", "inno"}}
    for name, digest in inputs.items():
        expected(getattr(args, name), digest)

    destinations = [EXE.parents[1], local / "profile"]
    if not args.eda_only:
        destinations.append((ROOT / MODEL).parent)
    if args.tcl_tk_dir:
        destinations.append(local / "stage5-ui")
    if any(path.exists() or path.is_symlink() for path in destinations):
        raise ValueError("已存在运行目录，请使用全新解包目录。")
    stage = local / f"demo-setup-{uuid4().hex[:8]}"
    stage.mkdir()
    temp = stage / "temp"
    temp.mkdir()

    # The complete publisher archives above are pinned before extraction.
    with ZipFile(args.inno) as archive:
        extractor = Path(archive.extract("innoextract.exe", stage))
    eda = stage / destinations[0].name
    env = os.environ | {"TMP": str(temp), "TEMP": str(temp)}
    with (stage / "extract.log").open("wb") as log:
        subprocess.run([str(extractor), "-q", "-d", str(eda), str(args.eda.resolve())],
                       cwd=stage, env=env, stdin=subprocess.DEVNULL, stdout=log,
                       stderr=subprocess.STDOUT, timeout=180, check=True)
    expected(eda / "app" / EXE.name, EDA_EXE_SHA)
    data = eda / "app/resources/app"
    package = data / "package.json"
    original = json.loads(package.read_text(encoding="utf-8-sig"))
    if original.get("main") != "./app.js" or original.get("version") != "4.1.126.e878aa07":
        raise ValueError("嘉立创原厂入口与已验版本不符。")
    shutil.copyfile(package, data / "package.vendor.json")
    shutil.copyfile(ROOT / "scripts/release_profile.js", data / "stage1-profile.js")
    write_json(package, original | {"main": "./stage1-profile.js"})

    if not args.eda_only:
        model = stage / (ROOT / MODEL).parent.name
        with ZipFile(args.llama) as archive:
            # Keep the offline completion entry and its DLLs. No serving entry is needed.
            for name in archive.namelist():
                if "/" not in name and (name.endswith(".dll") or name in {Path(RUNNER).name, "LICENSE-LLVM-OpenMP"}):
                    archive.extract(name, model / "llama")
        expected(model / "llama" / Path(RUNNER).name, RUNNER_SHA)
        shutil.copyfile(args.model, model / Path(MODEL).name)
        expected(model / Path(MODEL).name, MODEL_SHA)

    config = stage / PROFILE.relative_to(local)
    config.parent.mkdir(parents=True)
    write_json(config, {"type": "OFFLINE", "APP_PROJECT_DIR": [str(ROOT / "fixture")],
                        "firstRun": False, "crashUploadToServer": False})
    if args.tcl_tk_dir:
        for directory, entry in (("tcl8.6", "init.tcl"), ("tk8.6", "tk.tcl")):
            source = args.tcl_tk_dir / directory
            if not (source / entry).is_file():
                raise ValueError("未找到与本机 Python 配套的 Tcl/Tk 初始化脚本。")
            shutil.copytree(source, stage / "stage5-ui" / directory)
    for destination in destinations:
        (stage / destination.name).rename(destination)
    result = {"ok": True, "eda": "4.1.126.e878aa07", "llama": None if args.eda_only else "b12977", "inputsSha256": inputs,
              "profile": PROFILE.relative_to(ROOT).as_posix(), "mode": "OFFLINE"}
    write_json(stage / "result.json", result)
    print(f"离线运行环境已就绪。记录 {stage.relative_to(ROOT) / 'result.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in INPUTS:
        parser.add_argument(f"--{name}", type=Path, required=name in {"eda", "inno"})
    parser.add_argument("--eda-only", action="store_true", help="只准备无模型的原生 EDA 验收环境。")
    parser.add_argument("--tcl-tk-dir", type=Path, help="可选，与正在使用的 Python 匹配的 Tcl/Tk 脚本目录")
    args = parser.parse_args()
    if not args.eda_only and (not args.llama or not args.model):
        parser.error("完整桌面演示需要 --llama 和 --model，纯 EDA 验收可用 --eda-only。")
    try:
        prepare(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"离线运行环境准备失败。{error}\n")


if __name__ == "__main__":
    main()
