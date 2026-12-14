"""只读比较两个 EPRJ3 的原理图。"""
import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eda_pair.native import EVIDENCE, Incomplete, c, capture_pair, native_files, require
from eda_pair.policy import permission
from eda_pair.review import review


def run(before, after, ref, old, new, board="", locate_pcb=False):
    label = uuid4().hex[:12]
    folder = EVIDENCE / label
    report = {"run": label, "scope":"schematic_only", "wholeBoard":"not_verified",
              "pcb":"out_of_scope", "decision":"not_verified", "origin":"not_run", "writeback":False}
    created = False
    try:
        rule = permission(ref, old, new, board)
        report["permission"] = rule
        EVIDENCE.mkdir(exist_ok=True)
        c.refuse_link(EVIDENCE)
        folder.mkdir()
        created = True
        sources, manifests, pair = capture_pair(before, after, folder, locate_pcb)
        report.update(origin="native_current", binding=[item[1] for item in pair],
                      drc=[item[2] for item in pair])
        result = review(pair[0][0], pair[1][0], sources, manifests, rule)
        require([native_files(p) for p in sources] == manifests, "比较期间输入已改变。")
        report.update(result)
    except Incomplete as err:
        report["reason"] = str(err)
    except Exception as err:
        report["reason"] = "原生采集或证据校验失败，请检查完整工程、离线环境及会话状态。"
        if created:
            (folder / "failure.txt").write_text(f"{type(err).__name__}: {err}", encoding="utf-8")
    if created:
        c.write_json(folder / "result.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "ref", "old", "new"):
        parser.add_argument("--"+name, required=True)
    parser.add_argument("--board", default="", help="许可限定的完整板名。多板同位号请指定。")
    parser.add_argument("--locate-pcb", action="store_true", help="附带读取同板 PCB 器件和焊盘网络，仅供定位。")
    report = run(**vars(parser.parse_args()))
    print(json.dumps(report, ensure_ascii=False))
    return {"allowed":0, "blocked":1, "not_verified":2}[report["decision"]]


if __name__ == "__main__":
    raise SystemExit(main())
