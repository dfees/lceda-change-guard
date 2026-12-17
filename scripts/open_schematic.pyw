"""Windows no-console entry. Use the same environment checks as the CLI."""
import ctypes
import sys


def run():
    from open_schematic import main
    ctypes.windll.user32.SetProcessDPIAware()
    try:
        if main() == 0:
            return 0
    except Exception:
        pass
    ctypes.windll.user32.MessageBoxW(
        None, "启动失败，请核对 Windows Python 3.11+、Tk 和离线环境。\n"
              "参见 docs/schematic-first-use.md 的环境检查。", "立创智检", 16)
    return 2


if __name__ == "__main__":
    sys.exit(run())
