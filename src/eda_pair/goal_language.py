"""Parse complete local requests. No free text reaches the calculation tools."""
from decimal import Decimal
import re
from .design_goal import MODES, number
from .native import require

N = r"[0-9]{1,10}(?:\.[0-9]{1,9})?"
UNITS = {"ms": ("parallel", "1"), "毫秒": ("parallel", "1"), "us": ("parallel", ".001"),
         "µs": ("parallel", ".001"), "微秒": ("parallel", ".001"), "s": ("parallel", "1000"),
         "Hz": ("lowpass", "1"), "kHz": ("lowpass", "1000"), "V": ("voltage", "1"),
         "mV": ("voltage", ".001")}
KINDS = {"放电时间": "parallel", "放电时间常数": "parallel", "时间常数": "parallel",
         "截止频率": "lowpass", "低通截止频率": "lowpass", "分压输出": "divider",
         "分压电压": "divider", "反馈输出": "feedback", "反馈输出电压": "feedback"}
STRATEGY = {"single": "仅选中件", "prefer": "优先单件", "joint": "两件均改变"}


def literal(value):
    text = format(value.normalize(), "f")
    number(text)
    return text


def parse(text, ref):
    require(len(text) <= 400 and (ref is None or re.fullmatch(r"[RC]\d+[A-Z]*", ref)), "请选择电阻或电容，要求限 400 字。")
    parts = re.split("[，,；;。]", text.strip().removesuffix("。"))
    fields = {}
    for part in parts:
        line = re.sub(r"[ \t]+", "", part.strip())
        require(not re.search(r"\d[ \t]+\d", part.strip()), "数字中间请勿留空。")
        target = re.fullmatch(r"(?:请|帮我)?(?:把|将)?(?:这个)?(?:RC电路的)?(" + "|".join(KINDS) +
                              r")(?:调整到|调整为|调到|改为|为|控制在|设为)?(" + N +
                              r")([a-zA-Zµ毫微秒]+)(?:左右)?(?:±(" + N + r")%)?", line)
        option = re.fullmatch(r"(允许误差|目标误差|电阻容差|电容容差|输入波动|参考波动)(?:为)?±?(" + N + r")%", line)
        voltage = re.fullmatch(r"(输入电压|参考电压)(?:为)?(" + N + r")V", line)
        partner = re.fullmatch(r"(?:另一位号|搭配|配合)([RC]\d+[A-Z]*)", line)
        if target:
            noun, value, unit, error = target.groups()
            mode = KINDS[noun]
            expect = mode if mode in ("parallel", "lowpass") else "voltage"
            require(unit in UNITS and UNITS[unit][0] == expect, "请核对目标单位 ms、Hz 或 V。")
            key, val = "target", (mode, Decimal(value)*Decimal(UNITS[unit][1]))
            if error is not None:
                require("error" not in fields, "目标误差重复。")
                fields["error"] = error
        elif option:
            key, val = option.groups()
            if key in ("目标误差", "允许误差"):
                key = "error"
            require(Decimal(val) < 100, "百分数必须小于 100。")
        elif voltage:
            key, val = voltage.groups()
            require(Decimal(val) > 0, "电压必须为正。")
        elif ref is None and (power := re.fullmatch(r"(初始电压|支路功耗上限|功耗上限)(?:为)?("+N+")(mW|V)", line)):
            field, val, unit = power.groups()
            key = "initial" if field == "初始电压" else "limit"
            require(unit == ("V" if key == "initial" else "mW") and Decimal(val) > 0,
                    "初始电压用 V，功耗上限用 mW，均须大于零。")
        elif ref is None and line in ("优先复用BOM", "优先复用现有BOM"):
            key, val = "reuse", True
        elif partner:
            key, val = "partner", partner[1]
            require(val != ref, "第二位号不能与选中件相同。")
        elif re.fullmatch(r"(?:尽量只?|优先|只)(?:修改|改)(?:一个元件|一件)", line):
            key, val = "strategy", "single" if line.startswith("只") else "prefer"
        elif line in ("双件优化", "同时修改两个元件"):
            key, val = "strategy", "joint"
        else:
            require(False, "有未识别条款。请按示例写明目标、单位、误差和可选条件。")
        require(key not in fields, "存在重复或冲突的条件。")
        fields[key] = val
    require("target" in fields and "error" in fields, "请明确目标和允许误差，例如放电时间常数 0.72ms±3%。")
    mode, value = fields.pop("target")
    delta = Decimal(fields.pop("error")) / 100
    require(value > 0 and delta < 1, "目标须为正，误差须小于 100%。")
    reuse = fields.pop("reuse", False)
    strategy = fields.pop("strategy", "single")
    partner = fields.pop("partner", "")
    if ref is None:
        require(not partner, "自动识别不指定搭配件，请移除位号或改用设计目标。")
    else:
        require(partner or (mode == "parallel" and strategy != "joint"), "请补充另一位号，例如搭配 R2。")
    volts = ""
    variation = "电容容差"
    if mode in ("divider", "feedback"):
        prefix = "输入" if mode == "divider" else "参考"
        volts = fields.pop(prefix+"电压", "")
        require(volts, "请补充"+prefix+"电压。")
        variation = prefix+"波动"
    r, other = fields.pop("电阻容差", ""), fields.pop(variation, "")
    require(bool(r) == bool(other), "请同时填写电阻容差和"+variation+"，固定项写 0%。")
    power_options = {}
    if "initial" in fields or "limit" in fields:
        require("limit" in fields and mode in ("parallel", "divider"), "功耗上限仅支持并联放电和空载分压。")
        require(("initial" in fields) == (mode == "parallel"), "放电需指定初始电压，分压仅使用输入电压。")
        power_options["limit"] = fields.pop("limit")
        if "initial" in fields:
            power_options["initial"] = fields.pop("initial")
    require(not fields, "存在与模型不匹配的参数。")
    values = (partner, volts, literal(value*(1-delta)), literal(value*(1+delta)), r, other)
    return dict(mode=mode, strategy=strategy, values=values, variation=variation, **power_options, **({"reuse": True} if reuse else {}))


def describe(plan, board, ref):
    title, unit, hint = MODES[plan["mode"]]
    partner, volts, lo, hi, r, other = plan["values"]
    yield f"{board} / {ref}　{title}　{STRATEGY[plan['strategy']]}"
    yield f"目标范围 {lo} 至 {hi} {unit}（含边界）"
    if partner:
        yield "另一位号 " + partner
    if volts:
        yield ("输入" if plan["mode"] == "divider" else "参考") + "电压 " + volts + " V"
    yield f"电阻 ±{r}%　{plan['variation']} ±{other}%" if r else "仅标称 · 未提供元件容差"
    yield ("本机 Qwen 核对类别 · " + plan["model"]) if "model" in plan else "本机规则解析"
    if plan["strategy"] == "prefer":
        yield ("单件无解时再试双件：" + ref + "、" + partner if partner
               else "只搜索选中件。未指定第二位号时不扩大范围。")
    yield hint
    yield "执行时重核两版接线。只读试算，不修改工程或授权。"
