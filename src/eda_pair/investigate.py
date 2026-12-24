"""Evidence-driven local tool selection. No project text enters the model."""
import json
from time import monotonic

from . import dialog, board_view, brief, crosscheck, effects, providers, recheck, spoken
from .native import require, fingerprint

LABELS = {"DRC": "原理图 DRC", "PCB": "PCB 差异", "影响": "器件影响", "连通": "连接追踪"}
STATE = {"clear": "所查项无异常", "changed": "有差异", "alert": "有违规",
         "unknown": "未验证", "estimate": "条件推演", "none": "无适用推演"}


def choose(features, steps, options):
    history = "，".join(x["tool"] + STATE[x["state"]] for x in steps)
    words = "、".join(options)
    prompt = ("选择最值得优先执行的一项只读检查。网络异常先查PCB，值变化先查影响，"
              "PCB有差异后查连通。只能返回候选工具名。\n异常：" + features +
              "\n已查：" + (history or "无") + "\n候选：" + words + "\n工具：")
    grammar = "root ::= " + " | ".join(json.dumps(x, ensure_ascii=False) for x in options)
    return spoken.generate(prompt, grammar, 12)


def step(key, state, detail):
    return dict(tool=key, state=state, detail=detail)


def inspect(key, args, bundle, s):
    report = bundle["report"]
    if key == "DRC":
        pair = s["before"], s["after"]
        status = "unknown" if "unknown" in pair else "alert" if "violation" in pair else "clear"
        return step(key, status, "改前%s，改后%s" % tuple(brief.DRC[x] for x in pair))
    if key == "PCB":
        pcb, _ = board_view.load_pair(*args)
        require(pcb["captureHashes"] == [x["nativeEvidenceSha256"] for x in report["binding"]],
                "版图证据已变化")
        state = {"changed": "changed", "unchanged": "clear", "not_verified": "unknown"}[pcb["status"]]
        return step(key, state, f"可比 {len(pcb['checked'])} 板，差异 {len(pcb['rows'])} 项，缺证 {len(pcb['gaps'])} 板")
    if key == "连通":
        state = ("unknown" if not s["boards"] or s["boards"] != s["compared"] or s["unknown"]
                 else "changed" if s["split"] or s["merge"] or s["different"] else "clear")
        traces = [x["board"] + " · " + x["experiment"] for x in bundle["diagnosis"]["items"]
                  if x.get("experiment")]
        return step(key, state, f"网表与双层铜同步分裂 {s['split']} 对，合并 {s['merge']} 对，"
                    f"两侧变化不同 {s['different']} 对，未比对 {s['boards']-s['compared']} 板"
                    + "".join("\n" + line for line in traces[:3]))
    require(key == "影响", "未知工具")
    restored, models = recheck.restore(*args)
    require(restored["binding"] == report["binding"], "器件证据已变化")
    notes = effects.analyze(restored, models)
    if not notes:
        return step(key, "none", "当前规则不适用，无法判断电路功能。")
    return step(key, "estimate", "\n".join(
        f"{x['board']} · {'、'.join(x['refs'])}  {x['interpretation']}" for x in notes[:3])
        + (f"\n另有 {len(notes)-3} 项，详见影响分析。" if len(notes) > 3 else ""))


def investigate(args, binding, answers=None):
    answers = {} if answers is None else answers
    dialog.validate(answers)
    started = monotonic()
    current = crosscheck.check(*args, explain=True)
    require(current["binding"] == binding, "两版记录已更新")
    report, data = current["report"], current["diagnosis"]
    s = brief.summary(current)
    kinds = {item["kind"] for item in data["items"]}
    steps, questions = [], []
    model = providers.local()
    out = dict(steps=steps, questions=questions, decision=s["decision"], target=data["target"],
               model=model.model, revision=model.revision, binding=binding, origin="native_replay",
               writeback=False, nativeRerun=False, wholeBoard="not_verified", calls=0)
    if report.get("ambiguousTarget") or report.get("reviewGaps"):
        s["decision"] = out["decision"] = "not_verified"
    if s["decision"] == "not_verified":
        questions.append("请确认许可对应哪块板、哪个位号及原值，并补齐两版原理图与 BOM 后重新采集。")
    if s["boards"] != s["compared"] or not s["boards"] or s["unknown"]:
        questions.append("能否补采两版 PCB 与唯一焊盘映射？仅支持可比的双层几何。")
    if "target" in kinds:
        questions.append("目标值未达到，选中的改后文件是否是已保存的修订版？")
    for item in data["items"]:
        if item["kind"] == "field":
            questions.append(f"{item['board']} · {item['title']}，是否取错版本？请核对原许可或提供修订副本。")
    pending = ["DRC", "PCB"]
    features = []
    if "connection" in kinds:
        pending.append("连通")
        features.append("连接变化")
    if any(x["field"] == "value" for x in report["changes"]):
        features.append("值变化")
        pending.append("影响")
    if s["outside"]:
        features.append("许可外变化")
    if s["decision"] == "not_verified":
        pending.clear()
    focus = None
    if answers:
        latest = next(reversed(answers))
        focus = dialog.TOPICS[latest][1]
        features.extend(dialog.options(k)[v][0] for k, v in answers.items())
        if latest == "links" and focus not in pending and pending:
            pending.append(focus)
        if focus not in pending:
            focus = None
    while pending:
        auto = len(pending) > 1 and not focus
        if focus:
            key = focus
        elif auto:
            out["calls"] += 1
            try:
                key = choose("、".join(features) or "常规复核", steps, pending)
                if type(key) is not str or key not in pending:
                    raise ValueError
            except Exception:
                questions.append("本机模型不可用或返回无效。请检查离线模型和运行器，随后重新诊断。")
                out["modelError"] = True
                break
        else:
            key = pending[0]
        pending.remove(key)
        result = inspect(key, args, current, s)
        steps.append(dict(result, route="answer" if focus else "model" if auto else "required"))
        focus = None
        if key == "PCB" and not any(x["tool"] == "连通" for x in steps) and "连通" not in pending and (result["state"] != "clear" or
                             s["different"] or s["unknown"] or s["boards"] != s["compared"]):
            pending.append("连通")
        if key == "DRC" and result["state"] != "clear":
            questions.append("能否提供两版完整原理图检查记录，并核对违规是否已存在？")
        if key == "PCB" and result["state"] == "changed":
            questions.append("本次只授权原理图，PCB 差异是否在预期内？请在 PCB 对照中逐项核实。")
        if key == "PCB" and result["state"] == "unknown":
            questions.append("请核对 PCB 文档身份及两版器件清单，重新采集版图。")
        if key == "连通" and result["state"] == "changed":
            questions.append("是否需要保持原端点连接？请核对根因排查中的端口和走线，当前许可不会自动扩大。")
    if s["decision"] == "blocked" and not questions:
        questions.append("请按差异表核实许可范围，并提供修订副本复验。")
    end = crosscheck.check(*args)
    require(end["binding"] == binding and fingerprint(end["report"]) == fingerprint(report), "证据已变化")
    missing = pending or s["decision"] == "not_verified" or any(x["state"] == "unknown" for x in steps)
    out.update(status="not_verified" if missing else "review" if questions or any(
        x["state"] in ("changed", "alert") for x in steps) else "checked",
        elapsedMs=round((monotonic()-started)*1000))
    topics = dialog.offered(data, steps) if not missing else []
    if not missing:
        require(set(answers) <= set(topics), "问题与记录不符")
    out.update(topics=topics, answers=dict(answers))
    return out
