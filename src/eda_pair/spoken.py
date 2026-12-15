"""Offline intent suggestions only. All literal operands are read from the user's text."""
from pathlib import Path
import os
import re
import subprocess
from tempfile import TemporaryDirectory

from eda_agent.model import MODEL, MODEL_SHA, RUNNER, RUNNER_SHA, NO_WINDOW, sha256
from .environment import BASE, ROOT, refuse_link
from .native import Incomplete, require
from .checklist import amount, REF


def classify(sentence):
    from .providers import local
    return local().classify(sentence)


def complete_local(prompt):
    answer = generate(prompt, 'root ::= "改值" | "保护"', 8)
    require(answer in ("改值","保护"), "模型输出不合规。")
    return answer


def generate(prompt, grammar, budget):
    if not BASE:
        raise Incomplete("请先配置本机离线环境。")
    exe, model = BASE / RUNNER, BASE / MODEL
    for path in (exe, model):
        refuse_link(path)
        require(path.resolve(strict=True) == path, "模型目录异常。")
    require(sha256(exe) == RUNNER_SHA and sha256(model) == MODEL_SHA, "模型或运行器校验失败。")
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("LLAMA_", "GGML_", "HF_"))}
    folder = ROOT / ".local"
    folder.mkdir(exist_ok=True)
    refuse_link(folder)
    with TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp) / "input.txt"
        path.write_text(prompt,encoding="utf-8")
        args = [str(exe),"--offline","-m",str(model),"-f",str(path),
                "--grammar",grammar,"--no-display-prompt","--no-conversation",
                "--simple-io","--color","off","--seed","42","--temp","0","-c","2048",
                "-n",str(budget),"-ngl","0","-t","4","--no-context-shift","--no-warmup"]
        p = subprocess.run(args,cwd=exe.parent,env=env,stdin=subprocess.DEVNULL,
                           capture_output=True,timeout=90,creationflags=NO_WINDOW,check=True)
    answer = p.stdout.decode("utf8").strip().removesuffix(" [end of text]").strip()
    return answer


def literal(line):
    """Match complete clauses, never discard an unparsed tail."""
    body = re.sub(r"^(?:麻烦(?:你)?|请|帮我|给我)?\s*(?:把|将)?\s*", "", line)
    m = re.fullmatch(r"(电阻|电容)?\s*([RC]\d+[A-Z]*)\s*(?:从\s*(.+?)\s*)?"
                     r"(?:换成|改成|改为|调成|调到|调整为|改到|改一下|修改为)\s*(.+)", body)
    if m:
        noun, ref, old, new = m.groups()
        require(not noun or (noun=="电阻") == ref.startswith("R"), "器件类型与位号不一致。")
        amount(ref, new)
        if old is not None:
            require(amount(ref, old) != amount(ref, new), "新旧值相同。")
        return "改值", ref, ref + (" 从 "+old if old else "") + " 改为 " + new
    if re.fullmatch(r"(?:其他|其余|剩下)(?:的|器件)?(?:都)?(?:保持原样|别动|不变|不要改)", body):
        return "保护", "", "其他不变"
    m = re.fullmatch(r"(.+?)\s*(?:都)?(?:别动|别改|不要改|不要动|保持不变|不要碰|保持原样)",body)
    if not m:
        m = re.fullmatch(r"(?:禁止修改|保护|别改|别动|不要改|不要动)\s*(.+)",body)
    require(m, "请写明具体改值或保护对象。")
    obj = m[1].strip()
    if obj in ("电源网络","所有电源网络"):
        return "保护", "", "保护电源网络"
    if re.fullmatch(r"SWD\s*(?:接口)?",obj):
        return "保护", "", "保护 SWD 接口"
    part = re.fullmatch(r"(?:器件|元件)?\s*("+REF+r")", obj)
    if part:
        return "保护", part[1], "保护器件 " + part[1]
    pin = re.fullmatch(r"(?:引脚)?\s*("+REF+r"\.[A-Za-z0-9_-]+)",obj)
    if pin:
        return "保护", "", "保护引脚 " + pin[1]
    net = re.fullmatch(r"网络\s*([A-Za-z0-9_+./#-]+)|([A-Za-z0-9_+./#-]+)\s*(?:这条网|这根线|网络)",obj)
    if net:
        return "保护", "", "保护网络 " + (net[1] or net[2])
    raise Incomplete("请写出具体网名、位号或引脚，例如“网络 GND 别动”。")


def split(text):
    require(isinstance(text,str) and len(text)<=800, "口语整理最多 800 字。")
    clauses = [v.strip() for v in re.split(r"[\n,，;；。]",text) if v.strip()]
    require(1 <= len(clauses) <= 8, "请提供 1 到 8 条要求。")
    return clauses


def suggest(text, *, provider=None):
    try:
        clauses = split(text)
        rows, seen = [], {}
        for i, raw in enumerate(clauses,1):
            try:
                require(raw.isprintable() and len(raw)<=150, "请缩短这一条。")
                board, sep, body = raw.partition("::")
                if not sep:
                    body, board = board, ""
                require(not sep or board.strip() and "::" not in body, "请注明完整板名。")
                kind, ref, proposed = literal(body.strip())
                if ref:
                    token = (board.strip(),ref)
                    require(token not in seen, f"与第 {seen.get(token)} 条重复或冲突，请保留一个明确要求。")
                    seen[token] = i
                rows.append(dict(original=raw, literal=kind, proposal=(board+sep+proposed), body=body))
            except Incomplete as exc:
                return dict(status="clarify", index=i, question=str(exc), clause=raw)
        for i, row in enumerate(rows,1):
            row["model"] = (classify if provider is None else provider.classify)(row.pop("body"))
            if row["model"] != row["literal"]:
                return dict(status="disagree",index=i,reason="模型判断与原句不一致。请改写或使用限定格式预览。")
        return dict(status="draft",rows=rows,text="\n".join(r["proposal"] for r in rows))
    except Incomplete as exc:
        return dict(status="not_verified",reason=str(exc))
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
        if provider is not None:
            return dict(status="not_verified",reason="模型不可用或回复不合规。")
        return dict(status="not_verified",reason="本机 Qwen 不可用或超时，请核对离线依赖或使用限定格式预览。")
