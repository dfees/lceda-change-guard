"""复核本机双工程记录的 PCB 差异，不启动 EDA。"""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.board_view import load_pair


def run(tag,before,after):
    return load_pair(tag,before,after)[0]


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
