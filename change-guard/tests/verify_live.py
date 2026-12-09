"""Replay local Qwen planning and audited zero-write preview on registered captures."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from uuid import uuid4

from test_dry_run import AUDITED_RUN

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from baseline import source_fixture
from eda_snapshot.client import manifest


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def invoke(command, params, cwd, exit_code, *, audit=False):
    runner = [sys.executable, "-X", "utf8", "-B"]
    if audit:
        runner.extend(("-c", AUDITED_RUN))
    start = perf_counter()
    process = subprocess.run([*runner, str(HERE / command), *map(str, params)],
                             cwd=cwd, capture_output=True, encoding="utf-8", timeout=140)
    if process.returncode != exit_code or process.stderr:
        raise RuntimeError(f"{command}: expected exit {exit_code}, got {process.returncode}\n"
                           f"{process.stderr}\n{process.stdout}")
    return json.loads(process.stdout), round((perf_counter() - start) * 1000, 1)


def rel(path):
    return path.relative_to(ROOT).as_posix()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resistor-baseline", type=Path, required=True)
    parser.add_argument("--official-baseline", type=Path, required=True)
    args = parser.parse_args()
    res, official = args.resistor_baseline.resolve(strict=True), args.official_baseline.resolve(strict=True)
    for path in (res, official):
        if not path.is_relative_to(ROOT / "evidence/change-guard/weeks2-3/baselines"):
            raise ValueError("This test accepts only the project-local baseline evidence.")
    folder = ROOT / "evidence/change-guard/weeks2-3/acceptance" / uuid4().hex[:12]
    folder.mkdir(parents=True)
    print(f"Evidence: {rel(folder)}", flush=True)
    snapshots = {"resistor": res.with_name("snapshot.json"), "official": official.with_name("snapshot.json"),
                 "synthetic": HERE / "examples/baseline-synthetic.json"}
    policies = {"resistor": HERE / "examples/resistor-eprj2-constraints.json",
                "official": HERE / "examples/official-eprj3-constraints.json",
                "synthetic": HERE / "examples/constraints.json"}
    originals = [source_fixture(name) for name in ("resistor-eprj2", "official-eprj3")]
    for path, hashes in originals:
        assert manifest(path) == hashes
    proof = {"ok": False, "cases": {}, "noWriteAudit": True, "actualT1": False}

    def derive(name, key, *, change=None, guards=None):
        data = read(policies[key])
        if change:
            data["allowedValueChanges"][0].update(change)
        if guards:
            data["board"].update(guards)
        path = folder / f"{name}-constraints.json"
        save(path, data)
        return path

    def request(name, key, text, *, policy=None, state="planned"):
        policy = policy or policies[key]
        payload, elapsed = invoke("request_plan.py", ("--request", text, "--snapshot", snapshots[key],
                                 "--constraints", policy), ROOT, {"planned": 0, "blocked": 1, "clarify": 2}[state])
        assert payload["status"] == state and payload["edaStarted"] is False
        if state == "planned":
            assert payload["modelAttempted"] is payload["modelReturned"] is True
        else:
            assert "plan" not in payload
        if name == "ambiguous":
            assert payload["modelAttempted"] is payload["modelReturned"] is False
        proof["cases"][name] = {"request": payload["evidence"], "planStatus": state, "modelMs": elapsed}
        return ROOT / payload["plan"] if state == "planned" else None

    def preview(name, key, plan, *, policy=None, state, old=None):
        policy = policy or policies[key]
        inputs = [snapshots[key], policy, plan]
        baseline = {"resistor": res, "official": official}.get(key)
        flags = ["--snapshot", inputs[0], "--constraints", inputs[1], "--plan", inputs[2]]
        if baseline:
            flags.extend(("--baseline", baseline))
            evidence = read(baseline)["sha256"]
            inputs.extend((baseline, *(baseline.parent / path for path in evidence)))
        start = {path: digest(path) for path in inputs}
        before = set(folder.iterdir())
        output, elapsed = invoke("preview.py", flags, folder, {"eligible": 0, "blocked": 1, "clarify": 2}[state], audit=True)
        assert output["status"] == state and not output["editorStarted"] and not output["drcRun"]
        assert not output["approvalGranted"] and output["pcbPhysicalConnectivity"] == "not_verified"
        assert start == {path: digest(path) for path in inputs} and before == set(folder.iterdir())
        if old is not None:
            values = output["valueCheck"]["observedBefore"]
            assert set(values) == {"schematic", "pcb", "schematicBom", "pcbBom"} and set(values.values()) == {old}
        path = folder / f"{name}-preview.json"
        save(path, output)
        proof["cases"].setdefault(name, {}).update(preview=rel(path), previewStatus=state, previewMs=elapsed)
        return output

    try:
        p = request("resistor", "resistor", "请将 R1 的阻值从 10k 改为 12k")
        positive = preview("resistor", "resistor", p, state="eligible", old="10k")
        assert [x["status"] for x in positive["protections"]] == ["baseline_observed"] * 3

        format3 = request("official", "official", "把 R7 的阻值由 16k 改为 12k")
        assert preview("official", "official", format3, state="eligible", old="16k")["baseline"]["format"] == "eprj3"
        wrong = derive("wrong-old", "official", change={"before": "10k"})
        plan = request("wrong-old", "official", "请把 R7 从 10k 改为 12k", policy=wrong)
        preview("wrong-old", "official", plan, policy=wrong, state="blocked", old="16k")

        synth = request("synthetic", "synthetic", "请将 R7 的阻值从 10k 改为 12k")
        output = preview("synthetic", "synthetic", synth, state="clarify", old="10k")
        assert all(item["status"] == "not_verified" for item in output["protections"])

        guards = derive("guard-gap", "resistor", guards={"catalogLocks": [{"ref": "R3", "lcsc": "C14663"}],
                        "pcbKeepouts": [{"id": "test", "layer": "TopLayer", "unit": "mm", "rect": [1, 1, 2, 2]}]})
        plan = request("guard-gap", "resistor", "把 R1 从 10k 改为 12k", policy=guards)
        output = preview("guard-gap", "resistor", plan, policy=guards, state="clarify", old="10k")
        assert [item["type"] for item in output["protections"] if item["status"] == "not_verified"] == ["catalog_lock", "pcb_keepout"]

        missing = derive("missing-ref", "resistor", change={"ref": "R99"})
        plan = request("missing-ref", "resistor", "把 R99 从 10k 改为 12k", policy=missing)
        assert "找不到位号 R99" in preview("missing-ref", "resistor", plan, policy=missing,
                                                          state="clarify")["reason"]
        request("out-of-policy", "resistor", "把 R1 从 10k 改为 15k", state="blocked")
        request("ambiguous", "resistor", "请将 R1 或 R2 从 10k 改为 12k", state="clarify")

        bad = read(p)
        bad["baselineSha256"] = "0" * 64
        path = folder / "wrong-hash-plan.json"
        save(path, bad)
        preview("wrong-hash", "resistor", path, state="clarify")

        bad = read(p)
        bad["constraintsSha256"] = "0" * 64
        path = folder / "wrong-constraints-plan.json"
        save(path, bad)
        preview("wrong-constraints", "resistor", path, state="clarify")

        bad = deepcopy(read(p))
        bad["changes"][0]["script"] = "not a permitted plan field"
        path = folder / "extra-field-plan.json"
        save(path, bad)
        preview("extra-field", "resistor", path, state="blocked")

        assert all(manifest(path) == hashes for path, hashes in originals)
        proof.update(ok=True, originalManifestsUnchanged=True)
    finally:
        save(folder / "acceptance.json", proof)
    print(f"Verified: {rel(folder / 'acceptance.json')}")


if __name__ == "__main__":
    main()
