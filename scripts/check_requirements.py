"""仅复核已采集的原理图证据，不调用 EDA，不签发新的许可。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.recheck import recheck


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("run","before","after","text"):
        parser.add_argument("--"+key,required=True)
    a=parser.parse_args()
    result=recheck(a.run,a.before,a.after,a.text)
    print(json.dumps(result,ensure_ascii=False))
    if result["status"]=="violated" or result.get("primary")=="blocked":
        return 1
    return 0 if result["status"]=="matched" and result.get("primary")=="allowed" else 2


if __name__=="__main__":
    raise SystemExit(main())
