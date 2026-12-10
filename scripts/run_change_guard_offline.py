"""Run the offline Change Guard acceptance using the unpacked source delivery."""
import argparse
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / ".local/eda-4.1.126/app/lceda-pro.exe"
OFFLINE_PROFILE = ROOT / ".local/profile/Documents/LCEDA-Pro/config.json"


def python(*args):
    return subprocess.run([sys.executable, "-X", "utf8", "-B", *args], cwd=ROOT, check=False).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eda", type=Path, help="嘉立创原厂 Windows 安装包")
    parser.add_argument("--inno", type=Path, help="innoextract 发布者 ZIP")
    parser.add_argument("--case", choices=("T1", "T2", "T3", "T2-short"), action="append")
    args = parser.parse_args()
    if sys.version_info < (3, 11) or sys.platform != "win32":
        parser.error("请使用 Windows 和 Python 3.11 或以上。")
    if bool(args.eda) != bool(args.inno):
        parser.error("--eda 与 --inno 需成对提供。")

    ready = EXE.is_file() and OFFLINE_PROFILE.is_file()
    if ready and args.eda:
        parser.error("当前目录已有离线运行时。复跑时省去安装参数，或将交付 ZIP 解压到新目录。")
    if not ready:
        if not args.eda:
            parser.error("首次启动需要 --eda 和 --inno 两份已校验的本机依赖。")
        prepared = python("scripts/prepare_demo_runtime.py", "--eda-only", "--eda", str(args.eda.resolve()),
                          "--inno", str(args.inno.resolve()))
        if prepared:
            return prepared
    tests = python("-m", "unittest", "discover", "-s", "change-guard/tests", "-p", "test_*.py")
    if tests:
        return tests
    cases = [argument for case in (args.case or []) for argument in ("--case", case)]
    return python("change-guard/tests/verify_round5.py", *cases)


if __name__ == "__main__":
    sys.exit(main())
