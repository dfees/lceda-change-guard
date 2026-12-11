"""显示公开已说明的对照，或从本地自有原生矩阵提取固定字段。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import stat


ROOT = Path(__file__).resolve().parents[1]
R8 = "6bcd3b6851d8313787b0d16098ad772a61f9f9bd"
DOCUMENTS = {("schematic", "P1"), ("schematic", "P2"), ("pcb", "PCB1")}
PAIRS = ("C12.2–R2.2", "C12.2–R7.2", "R2.2–R8.2", "R7.2–R8.2")
PUBLIC = {
    "T1": "仅允许 R7 从 10k 改为 12k，两侧元件、BOM 与原生 DRC 核验后放行。",
    "T2": "原生 DRC 通过，ECO 定位 C12 从 100nF 改为 220nF 和四对新增连通。",
    "T3": "原生 DRC 通过，ECO 分别定位四对逻辑和铜几何断连。",
}


def need(condition):
    if not condition:
        raise ValueError("invalid or incomplete matrix")


def unique_keys(items):
    result = {}
    for key, value in items:
        need(key not in result)
        result[key] = value
    return result


def matrix_bytes(identifier):
    need(re.fullmatch(r"matrix-[0-9a-f]{8}", identifier) is not None)
    path = ROOT
    for part in ("evidence", "change-guard", "round5", identifier, "acceptance.json"):
        path /= part
        info = path.lstat()
        need(not stat.S_ISLNK(info.st_mode)
             and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    limit = 2 * 1024 * 1024
    need(stat.S_ISREG(info.st_mode) and info.st_size <= limit)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    need(len(raw) <= limit)
    return raw


def scopes(rows):
    need(type(rows) is list and len(rows) == len(DOCUMENTS))
    found = set()
    for row in rows:
        scope = row["scope"]
        need(scope["boardName"] == "Board1" and row["status"] == "pass")
        found.add((scope["kind"], scope["name"]))
    need(found == DOCUMENTS)
    return [name for _, name in sorted(found)]


def matrix_case(case, raw):
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    need(type(data["schemaVersion"]) is int and data["schemaVersion"] == 1
         and data["evidenceKind"] == "local_native_eprj3" and data["modelUsed"] is False
         and data["ok"] is True)
    row = data["cases"][case]
    decision = "allowed" if case == "T1" else "blocked"
    need(row["status"] == "pass" and row["format"] == "eprj3"
         and row["edaVersions"] == ["4.1.126.e878aa07"] * 2 and row["reportDecision"] == decision
         and row["nativeClassification"] == "native_clear" and row["valueReadback"] is True
         and row["missed"] == row["falsePositives"] == []
         and row["scope"] == {"logic": "native_schematic_endpoint_membership",
                              "physical": "verified_two_layer_geometry"})
    direction = {"T2": "MERGED", "T3": "SPLIT"}.get(case)
    findings = {f"{side}_{direction}:{pair}" for side in ("SCH", "PCB") for pair in PAIRS} if direction else set()
    if case == "T2":
        findings.add("C12_VALUE")
    need(row["expectedFindings"] == row["detected"] == sorted(findings))
    return {"evidenceState": "saved_native_matrix", "matrixSha256": sha256(raw).hexdigest(),
            "edaVersion": "4.1.126.e878aa07", "decision": decision,
            "nativeDrc": {phase: scopes(row["nativeBeforeAfter"][phase]) for phase in ("before", "after")},
            "findings": sorted(findings)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=tuple(PUBLIC), default="T2")
    parser.add_argument("--matrix", metavar="matrix-XXXXXXXX", help="本地 Round 5 矩阵编号")
    parser.add_argument("--json", action="store_true", help="输出 UTF-8 JSON")
    args = parser.parse_args()
    result = {"schemaVersion": 1, "case": args.case, "liveRun": "not_run",
              "projectWrittenByCommand": False}
    code = 0
    if not args.matrix:
        result.update(evidenceState="published_description", documentationCommit=R8, description=PUBLIC[args.case])
    else:
        try:
            result.update(matrix_case(args.case, matrix_bytes(args.matrix)))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            result["evidenceState"] = "not_verified"
            code = 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        state = result["evidenceState"]
        print(f"# Change Guard · {args.case}\n")
        if state == "published_description":
            print(f"历史公开说明（R8 {R8[:7]}） · {result['description']} 未读取本机取证。")
        elif state == "saved_native_matrix":
            decision = "放行" if result["decision"] == "allowed" else "拦截"
            print(f"本地保存矩阵 · ECO {decision}。改前、改后原生 DRC 的 P1、P2、PCB1 均通过。")
            for item in result["findings"]:
                print(f"- {item}")
            print(f"\n矩阵 SHA-256 `{result['matrixSha256']}`")
        else:
            print("本地矩阵未验证。请核对编号、生成结果与原生检查是否齐全。")
        print("\n本命令未启动 EDA 或模型，也未写入工程。")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
