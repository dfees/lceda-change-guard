"""From an existing verified record, create a private local HTML report."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.dossier import build
from eda_pair.local_report import export


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("run","before","after"):
        parser.add_argument("--"+key,required=True)
    opts=parser.parse_args()
    try:
        bundle=build(opts.run,opts.before,opts.after)
        record=export(bundle)
        decision=bundle["report"]["decision"]
        print(json.dumps(dict(report=record,status="created",primary=decision,
            effects=len(bundle["effects"]),boards={k:v["status"] for k,v in bundle["pcb"].items()},
            wholeBoard="not_verified",origin="native_replay",writeback=False),ensure_ascii=False))
        return {"allowed":0,"blocked":1,"not_verified":2}[decision]
    except Exception:
        print(json.dumps({"status":"not_verified","reason":"输入、报告目录或历史证据无法复核。","writeback":False},ensure_ascii=False))
        return 2


if __name__=="__main__":
    raise SystemExit(main())
