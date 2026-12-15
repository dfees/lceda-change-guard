"""Only the pinned offline runner is connected by default."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.providers import RUNNER_SHA, benchmark, inputs, local


def main():
    parser = argparse.ArgumentParser(description="中文意图分类开发集 · 无工程输入")
    parser.add_argument("--cases", action="store_true", help="只列合成提示词，不调用模型")
    args = parser.parse_args()
    result = inputs() if args.cases else dict(benchmark(local()), runnerSha256=RUNNER_SHA, mode="local")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if args.cases or result["counts"]["correct"] == len(result["rows"]) else 1


if __name__ == "__main__":
    sys.exit(main())
