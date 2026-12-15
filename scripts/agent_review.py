"""Run a read-only agent against previously captured native evidence."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair import pipeline, relay


def main():
    parser=argparse.ArgumentParser(description="模型规划与只读调度 · 不执行写操作")
    options=parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--text")
    options.add_argument("--packet")
    options.add_argument("--external",choices=["agy","deepseek"],help="仅内置题。将向选定服务发出请求，可能消耗额度")
    parser.add_argument("--model")
    parser.add_argument("--case",choices=list(relay.CASES))
    parser.add_argument("--run")
    parser.add_argument("--before")
    parser.add_argument("--after")
    args=parser.parse_args()
    if bool(args.packet or args.external)!=bool(args.case) or bool(args.external)!=bool(args.model):
        parser.error("回包须配 --case，外部模式须配 --case 和 --model")
    bound=(args.run,args.before,args.after)
    if any(v is not None for v in bound) and not all(bound):
        parser.error("复核需要 --run --before --after")
    try:
        if args.external:
            text,draft=pipeline.connected(args.external,args.model,args.case)
        elif args.packet:
            text,draft=pipeline.imported(relay.read(args.packet),args.case)
        else:
            text=args.text
            draft=pipeline.offline(text)
        data=dict(draft=draft)
        code=0 if draft["status"]=="draft" else 2
        if all(bound):
            data["review"]=pipeline.evaluate(*bound,text,draft)
            code={"completed":0,"review":1,"not_verified":2}[data["review"]["status"]]
    except Exception:
        data,code=dict(status="not_verified",reason="输入或回传记录未核实。",writeback=False),2
    print(json.dumps(data,ensure_ascii=False,indent=2))
    return code


if __name__=="__main__":
    sys.exit(main())
