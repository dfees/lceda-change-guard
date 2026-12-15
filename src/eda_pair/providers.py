"""Trusted Python adapters. No endpoint discovery, dynamic imports or project access."""
from dataclasses import dataclass
from typing import Callable
import hashlib
import json
import re
import time

from eda_agent.model import MODEL_SHA, RUNNER_SHA

LABELS = ("改值", "保护")
PREFIX = ("请按照示例将电路要求分为改值或者保护。\n"
          "指令：数据线不要碰\n类别：保护\n指令：将R1调到22k\n类别：改值\n"
          "指令：别改地线\n类别：保护\n指令：C1换成1uF\n类别：改值\n"
          "指令：其他的都不变\n类别：保护\n指令：")
CASES = (
    ("帮我把R33换成4k", "改值"), ("GND这条网别动", "保护"),
    ("把电容C5调到100nF", "改值"), ("SWD接口不要碰", "保护"),
    ("R42从1k改为2k", "改值"), ("其余都保持原样", "保护"),
    ("电源网络不要改", "保护"), ("请将C77改成22pF", "改值"),
)


def prompt(sentence):
    return PREFIX + sentence + "\n类别："


@dataclass(frozen=True)
class Provider:
    platform: str
    model: str
    revision: str
    complete: Callable[[str], str]

    def __post_init__(self):
        if not callable(self.complete) or not all(
            isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9._:+-]{1,128}", s)
            for s in (self.platform, self.model, self.revision)
        ):
            raise ValueError("请提供平台、模型和版本标识及受信任的调用函数。")

    def classify(self, sentence):
        try:
            label = self.complete(prompt(sentence))
        except Exception:
            raise RuntimeError("模型调用失败。") from None
        if type(label) is not str or label not in LABELS:
            raise ValueError("无法核实模型输出。")
        return label


def local():
    from .spoken import complete_local
    return Provider("llama.cpp", "Qwen2.5-0.5B-Instruct-Q4_K_M", MODEL_SHA, complete_local)


def inputs():
    rows = [dict(id=i, prompt=prompt(s)) for i, (s, _) in enumerate(CASES, 1)]
    raw = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return dict(suite="intent-v1", sha256=hashlib.sha256(raw.encode()).hexdigest(), inputs=rows)


def benchmark(provider):
    rows = []
    for i, (sentence, expected) in enumerate(CASES, 1):
        start = time.perf_counter()
        actual = None
        try:
            actual = provider.classify(sentence)
            status = "correct" if actual == expected else "wrong"
        except ValueError:
            status = "invalid"
        except RuntimeError:
            status = "error"
        rows.append(dict(id=i, expected=expected, actual=actual, status=status,
                         ms=round((time.perf_counter()-start)*1000, 2)))
    counts = {s: sum(r["status"] == s for r in rows) for s in ("correct","wrong","invalid","error")}
    return dict(suite="intent-v1", inputSha256=inputs()["sha256"], platform=provider.platform,
                model=provider.model, revision=provider.revision, counts=counts, rows=rows,
                accuracy=counts["correct"]/len(rows), elapsedMs=round(sum(r["ms"] for r in rows),2))
