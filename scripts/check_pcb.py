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
    parser.add_argument("--zone",nargs=6,action="append",metavar=("BOARD","LAYER","XMIN","YMIN","XMAX","YMAX"),
                        help="核对本板矩形铜几何禁改区（mil），可重复指定")
    parser.add_argument("--physical",action="store_true",help="要求双层几何可验证，比较端点分区")
    args = parser.parse_args()
    try:
        result = run(args.run,args.before,args.after)
        from eda_pair.copper_guard import zone, VERIFIED
        if args.zone:
            result["zones"]=[zone(result,*z) for z in args.zone]
    except Exception:
        result = dict(status="not_verified",writeback=False,reason="无法核对原路径与采集证据。")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.zone or args.physical:
        zones=result.get("zones",[])
        if (result["status"]=="not_verified" or any(z["status"]=="not_verified" for z in zones)
                or (args.physical and result["physicalConnectivity"]!=VERIFIED)):
            return 2
        if any(z["status"]=="blocked" for z in zones):
            return 1
        if args.physical and any(any(r[key] for key in ("mergedPairs","splitPairs","padsAdded","padsRemoved","crossNetCopperAfter"))
                                 for r in result["copper"].values()):
            return 1
        return 0
    return {"unchanged":0,"changed":1,"not_verified":2}[result["status"]]


if __name__=="__main__":
    sys.exit(main())
