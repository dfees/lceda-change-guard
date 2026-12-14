"""Print a local JSON path review. No editor launch, no writeback."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.dossier import build
from eda_pair.net_trace import LIMITS


def run(tag,before,after,ref=None,board=None):
    data=build(tag,before,after)
    found=[]
    for group in data["objects"]:
        b,r=group["board"],group["ref"]
        if (not ref or r==ref) and (not board or b==board):
            found.append(dict(board=b,ref=r,**data["traces"][b,r]))
    if not found or (ref and len(found)!=1):
        raise ValueError("ambiguous request")
    keys={(g["board"],g["ref"]) for g in found}
    selected=[r for r in data["risks"] if (r["board"],r["ref"]) in keys]
    rc=[n for n in data["effects"] if "comparison" in n and any((n["board"],r) in keys for r in n["refs"])]
    estimates=[n for n in data["effects"] if "estimate" in n and any((n["board"],r) in keys for r in n["refs"])]
    impacts=[v for v in data["impacts"] if (v["board"],v["ref"]) in keys]
    return dict(faultReview=impacts,passiveEstimates=estimates,rcComparisons=rc,origin="native_replay",primary=data["report"]["decision"],groups=found,
                priorities=selected,priorityVersion=1,actualFailure="not_verified",
                scope="schematic_networks",run=tag,sourceHash=data["sourceHash"],limits=LIMITS,
                writeback=False,physicalConnectivity="not_verified",signalDirection="not_verified")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("run","before","after"):
        parser.add_argument("--"+key,required=True)
    parser.add_argument("--board")
    parser.add_argument("--ref")
    args=parser.parse_args()
    try:
        if args.ref is not None and not args.ref.strip() or args.board is not None and not args.board.strip():
            raise ValueError()
        result=run(args.run,args.before,args.after,args.ref,args.board)
    except Exception:
        print(json.dumps(dict(status="not_verified",writeback=False,
            reason="本地记录、输入或板卡位号无法唯一核实。多板同位号请指定完整板名。"),ensure_ascii=False))
        return 2
    print(json.dumps(result,ensure_ascii=False))
    return {"allowed":0,"blocked":1,"not_verified":2}[result["primary"]]


if __name__=="__main__":
    raise SystemExit(main())
