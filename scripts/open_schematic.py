"""Open the read-only schematic comparison desktop or check dependencies."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
TK_HELP = "无法启动 Tk。请使用带 Tk 的 Python 3.11+ 或核对本机 Tk 运行库。命令行仍可用 python -X utf8 -B scripts/compare_schematic.py --help"


def main():
    if sys.platform != "win32" or sys.version_info < (3, 11):
        print("需要 Windows 和 Python 3.11 或以上。")
        return 2
    from eda_pair.environment import eda_problem
    if sys.argv[1:] not in ([], ["--check"]):
        print("运行 scripts/open_schematic.py 打开桌面，追加 --check 检查依赖。")
        return 2
    checking = bool(sys.argv[1:])
    error = eda_problem()
    print("EDA 环境 · " + (error or "入口及离线配置已核对，未打开工程。"), flush=True)
    try:
        import tkinter as tk
    except (ImportError, OSError):
        print(TK_HELP)
        return 2
    try:
        window = tk.Tk()
        window.withdraw()
    except (tk.TclError, OSError):
        print(TK_HELP)
        return 2
    if checking:
        print("Tk 窗口初始化成功。依赖检查不代表工程已验证。")
        window.destroy()
        return 2 if error else 0
    from eda_pair.revision_app import RevisionApp
    RevisionApp(window, error)
    window.deiconify()
    window.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
