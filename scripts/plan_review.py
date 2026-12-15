"""Create a draft only. No project, credentials or tools are opened."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.planner import plan


def main():
    parser=argparse.ArgumentParser(description="离线整段规划 · 仅预览")
    parser.add_argument("--text",required=True)
    data=plan(parser.parse_args().text)
    print(json.dumps(data,ensure_ascii=False,indent=2))
    return 0 if data["status"]=="draft" else 2


if __name__=="__main__":
    sys.exit(main())
