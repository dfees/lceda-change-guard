"""复核本机双工程记录的 PCB 差异，不启动 EDA。"""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair import recheck
from eda_pair.board_view import locate_boards
from eda_pair.pcb_review import compare
from eda_pair.review import boards


def run(tag,before,after):
    report,models = recheck.restore(tag,before,after)
    sides = locate_boards(report,models,recheck.EVIDENCE)
    names = set(boards(models[0])) | set(boards(models[1]))
    return dict(compare(sides,names), origin="native_replay", run=tag,
                captureHashes=[x["nativeEvidenceSha256"] for x in report["binding"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("run","before","after"):
        parser.add_argument("--"+key,required=True)
    args = parser.parse_args()
    try:
        result = run(args.run,args.before,args.after)
    except Exception:
        result = dict(status="not_verified",writeback=False,reason="无法核对原路径与采集证据。")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return {"unchanged":0,"changed":1,"not_verified":2}[result["status"]]


if __name__=="__main__":
    sys.exit(main())
