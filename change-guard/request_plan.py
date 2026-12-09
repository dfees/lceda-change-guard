"""Turn one grounded Chinese value-change request into a hash-bound plan."""
import argparse
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
REQUEST = re.compile(
    r"(?:本次\s*)?(?:(?:请|只|仅)?\s*(?:允许|批准)?\s*)?(?:将|把)?\s*"
    r"(?P<ref>[A-Za-z][A-Za-z0-9_-]{0,20}\d[A-Za-z0-9_-]{0,12})\s*"
    r"(?:的?(?:阻值|容值|数值|值))?\s*(?:由|从)\s*"
    r"(?P<before>[A-Za-z0-9µμΩΩ][A-Za-z0-9µμΩΩ._/+%-]{0,31})\s*"
    r"(?:改为|变为|改成|改到|调成|调整为|到|→)\s*"
    r"(?P<after>[A-Za-z0-9µμΩΩ][A-Za-z0-9µμΩΩ._/+%-]{0,31})[。]?"
)
GRAMMAR = "change-guard/plan.gbnf"
PROMPT = """你是本地电子设计改版计划解析器。输入是一条中文改值命令，只输出一个JSON对象。
按输入逐字复制位号、旧值和新值。动作固定为 set_value。禁止改写或换算输入中的值。
示例：请将 C18 的容值由 22nF 改为 33nF
输出：{"action":"set_value","ref":"C18","before":"22nF","after":"33nF"}
示例：把 R4 从 1k 改为 2k
输出：{"action":"set_value","ref":"R4","before":"1k","after":"2k"}
"""


class Clarify(ValueError):
    """The request or model output does not resolve exactly one allowed action shape."""


def grounded(request):
    if not isinstance(request, str) or len(request) > 160 or any(ord(char) < 32 for char in request):
        raise Clarify("请用一句话给出一个位号、明确的旧值和新值。")
    parsed = REQUEST.fullmatch(request.strip())
    if not parsed:
        raise Clarify("请只写一个改值动作，例如「将 R4 从 1k 改为 2k」。保护条款请在约束文件声明。")
    result = parsed.groupdict()
    if result["before"] == result["after"]:
        raise Clarify("改前值和改后值相同，请确认实际改动。")
    return result


def prompt(request):
    user = json.dumps(request, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return (f"<|im_start|>system\n{PROMPT}<|im_end|>\n"
            f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n")


def strict_action(raw, expected):
    from dry_run import unique_keys

    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 256:
        raise Clarify("模型输出长度或类型无效。")
    try:
        item = json.loads(raw, object_pairs_hook=unique_keys)
    except (ValueError, RecursionError) as error:
        raise Clarify("模型未给出无重复字段的单一 JSON 对象。") from error
    if item != {"action": "set_value", **expected}:
        raise Clarify("模型输出与原句中的位号或前后值不一致，或者含多余字段。")
    return item


def main():
    sys.path.insert(0, str(ROOT / "src"))
    from dry_run import Blocked, constraint_board, load, object_fields, rows, value_change
    from eda_agent.model import MODEL_SHA, RUNNER_SHA, ModelError, infer
    from eda_review.evidence import folder, project_path, rel
    from eda_snapshot.client import write_json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--constraints", type=Path, required=True)
    args = parser.parse_args()
    base = folder("evidence", "change-guard", "weeks2-3", "requests", create=True)
    run = base / uuid4().hex[:12]
    run.mkdir()
    report = {"schemaVersion": 1, "status": "incomplete", "modelAttempted": False, "modelReturned": False,
              "edaStarted": False, "model": {"vendor": "Qwen", "name": "Qwen2.5-0.5B-Instruct Q4_K_M",
                                             "sha256": MODEL_SHA, "runnerSha256": RUNNER_SHA}}
    try:
        expected = grounded(args.request)
        snapshot = project_path(args.snapshot.absolute())
        policy = project_path(args.constraints.absolute())
        _, snapshot_sha = load(snapshot)
        contract, policy_sha = load(policy)
        object_fields(contract, "schemaVersion board allowedValueChanges", "约束文件")
        board = constraint_board(contract)
        report["modelAttempted"] = True
        raw = infer(prompt(args.request), run, GRAMMAR, max_tokens=96)
        report["modelReturned"] = True
        parsed = strict_action(raw, expected)
        change = {"board": board["name"], "field": "Value", **{key: parsed[key] for key in expected}}
        allowed = [value_change(item, "允许动作") for item in rows(contract["allowedValueChanges"], "允许动作")]
        if change not in allowed:
            raise Blocked("模型解析的改值动作超出约束白名单。")
        plan = {"schemaVersion": 1, "baselineSha256": snapshot_sha, "constraintsSha256": policy_sha,
                "changes": [change]}
        write_json(run / "plan.json", plan)
        report.update(status="planned", plan=rel(run / "plan.json"), change=change)
    except Clarify as error:
        report.update(status="clarify", reason=str(error))
    except Blocked as error:
        report.update(status="blocked", reason=str(error))
    except (OSError, ModelError, ValueError, TypeError, KeyError) as error:
        report["reason"] = str(error)
    report["evidence"] = rel(run / "result.json")
    write_json(run / "result.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return {"planned": 0, "blocked": 1, "clarify": 2, "incomplete": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
