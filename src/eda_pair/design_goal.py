"""Conditional nominal goals for explicitly selected, evidence-matched networks."""
import re
from fractions import Fraction

from . import passive
from .closure import identity
from .effects import GROUND
from .native import Incomplete, require
from .recheck import restore
from .requirements import boards, side

MODES = {
    "parallel": ("并联放电", "ms", "选择任一支路，自动统计同两网间全部 R、C。假设外部断开，仅通过并联电阻放电。"),
    "lowpass": ("一阶低通", "Hz", "选择 R 或 C，填写另一只位号。假设理想电压源、输出无负载、电容接地。"),
    "divider": ("电阻分压", "V", "选择一只电阻，填写另一只位号和输入电压。按电源及地网名识别方向，假设输出无负载。"),
    "feedback": ("反馈分压", "V", "填写另一只电阻和参考电压。仅按 FB 节点等于参考电压的理想正输出模型估算，未验证芯片。"),
}
PI = Fraction("3.141592653589793238462643383279502884197")
BOUNDARY = "基于理想模型和手填假设，不预测良率。未计寄生、温漂和实际负载，未仿真、未实测，不改变许可或 DRC。"


def number(text):
    require(isinstance(text, str) and re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,9})?", text.strip()),
            "请输入非负十进制数，使用标明的单位。")
    return Fraction(text.strip())


def fmt(x):
    return f"{float(x):.12g}"


def terminals(snapshot, links, ref):
    require(passive.RES.fullmatch(ref) or passive.CAP.fullmatch(ref), "只支持电阻或电容位号。")
    pins = passive.pair(snapshot, links, ref)
    value = passive.value(snapshot, ref)
    require(pins and value and value.is_finite(), f"{ref} 缺少双端、装配或 BOM 同值证据。")
    return pins, Fraction(value)


def model(snapshot, mode, ref, partner, volts, index=None):
    links, nodes = index or passive.index(snapshot)
    _, x = terminals(snapshot, links, ref)
    nets = set(links[ref].values())
    if mode == "parallel":
        a, b = sorted(nets)
        refs = sorted(nodes[a] | nodes[b])
        require(len(refs) <= 64, "并联支路过多，未验证。")
        conductance = cap = Fraction(0)
        for k in refs:
            _, v = terminals(snapshot, links, k)
            require(set(links[k].values()) == nets, "存在外接支路，无法验证独立并联模型。")
            if k.startswith("R"):
                conductance += 1 / v
            else:
                cap += v
        require(conductance and cap, "需要同一对网络间的电阻和电容。")
        result = 1000 * cap / conductance
        path = f"{a} ↔ {b}　并联　τ = C总 / Σ(1/R)"
        note = f"等效电阻 {fmt(1/conductance)} Ω　总电容 {fmt(cap*1000000)} µF"
    else:
        require(ref != partner, "请指定两个不同位号。")
        _, y = terminals(snapshot, links, partner)
        refs = [ref, partner]
        common = nets & set(links[partner].values())
        require(len(common) == 1, "两器件必须仅共享一个节点。")
        node, = common
        require(not GROUND.fullmatch(node) and not passive.SUPPLY.fullmatch(node),
                "公共节点为电源或地，未验证。")
        ends = {k: passive.other(links, k, node) for k in refs}
        grounds = [k for k in refs if GROUND.fullmatch(ends[k])]
        require(len(grounds) == 1, "无法唯一确认接地支路。")
        low, = grounds
        high = partner if low == ref else ref
        upper, lower = (x, y) if high == ref else (y, x)
        source = ends[high]
        path = f"{source} — {high} — {node} — {low} — {ends[low]}"
        peers = nodes[node] - set(refs)
        require(high.startswith("R"), "上支路必须为电阻。")
        if mode == "lowpass":
            require(low.startswith("C") and not peers, "低通需要电容接地且无额外输出端点。")
            result = 1 / (2 * PI * upper * lower)
            note = f"fc = 1 / (2πRC)　τ = {fmt(upper*lower*1000)} ms"
        else:
            require(low.startswith("R") and volts > 0, "请核对两只电阻和正电压。")
            if mode == "divider":
                require(passive.SUPPLY.fullmatch(source) and not peers, "需可识别的供电网和无额外负载的分压节点。")
                result = volts * lower / (upper + lower)
                note = f"Vin = {fmt(volts)} V　Vout = Vin × R下 / (R上 + R下)"
            else:
                require(re.fullmatch(r"FB[0-9_]*", node, re.I) and re.fullmatch(r"VOUT[0-9_]*", source, re.I)
                        and len(peers) == 1 and len(snapshot[5][node]) == 3, "需唯一的 VOUT、FB 和反馈芯片端点。")
                ic, = peers
                require(re.fullmatch(r"(U|IC)\d+", ic) and not snapshot[1][ic].get("dnp")
                        and snapshot[1][ic].get("includeInBom") is True and ic in snapshot[2]
                        and all(snapshot[5][node][k] and all(snapshot[5][node][k]) for k in snapshot[5][node]),
                        "反馈芯片端点证据不足。")
                refs.append(ic)
                result = volts * (1 + upper / lower)
                note = f"Vref = {fmt(volts)} V　Vout = Vref × (1 + R上 / R下)"
    evidence = [passive.pair(snapshot, links, k) for k in refs if k.startswith(("R", "C"))]
    members = {n: snapshot[5][n] for k in refs[:2] for n in links[k].values()}
    values = "　".join(k + " " + snapshot[1][k]["value"] for k in refs if k.startswith(("R", "C")))
    return (path, evidence, members, tuple(snapshot[1][k].get("value") for k in refs if k.startswith(("U", "IC")))), result, values, note


def bounds(mode, nominal, volts, r, other):
    """Monotone extrema for independent symmetric relative errors."""
    def endpoint(sign):
        if mode == "parallel":
            return nominal * (1 + sign*r) * (1 + sign*other)
        if mode == "lowpass":
            return nominal / ((1 - sign*r) * (1 - sign*other))
        # Recover the exact nominal upper/lower resistance ratio.
        source = volts * (1 + sign*other)
        if mode == "divider":
            ratio = volts / nominal - 1
            return source / (1 + ratio * (1 - sign*r) / (1 + sign*r))
        ratio = nominal / volts - 1
        return source * (1 + ratio * (1 + sign*r) / (1 - sign*r))
    return endpoint(-1), endpoint(1)


def evaluate(pair, board, ref, mode, partner, voltage, lower, upper, resistance="", variation="", *, indexes=None):
    require(mode in MODES and pair[0][0] == pair[1][0], "板卡或图页身份不一致。")
    lo, hi = number(lower), number(upper)
    require(lo <= hi and hi > 0, "请核对目标上下限。")
    volts = number(voltage) if mode in ("divider", "feedback") else None
    a, b = [model(s, mode, ref, partner.strip().upper(), volts, idx) for s, idx in zip(pair, indexes or (None, None))]
    require(a[0] == b[0], "两版网络、端点或器件身份有变化，不能按相同支路推算。")
    title, unit, assumption = MODES[mode]
    data = dict(board=board, title=title, unit=unit, assumption=assumption, path=b[0][0],
                limits=[lower.strip(), upper.strip()], values=[a[2], b[2]], notes=[a[3], b[3]],
                before=fmt(a[1]), after=fmt(b[1]), matched=lo <= b[1] <= hi,
                prior=lo <= a[1] <= hi, percent=fmt((b[1]/a[1]-1)*100))


    if resistance.strip() or variation.strip():
        require(resistance.strip() and variation.strip(), "容差须两项都填。固定参数请明确填 0。")
        r, other = (number(v)/100 for v in (resistance, variation))
        require(max(r, other) < 1, "容差百分数须在 0 至 100 之间，不含 100。")
        old, new = [bounds(mode, v[1], volts, r, other) for v in (a, b)]
        label = {"divider": "输入电压", "feedback": "参考电压"}.get(mode, "电容")
        data["worst"] = dict(
            assumptions=f"电阻 ±{resistance.strip()}%，{label} ±{variation.strip()}%",
            before=list(map(fmt, old)), after=list(map(fmt, new)),
            matched=lo <= new[0] and new[1] <= hi,
            below=fmt(max(0, lo-new[0])), above=fmt(max(0, new[1]-hi)))
    return data


def check(args, selected, *inputs, recommend=False):
    report, models = restore(*args)
    require(identity(report) == identity(selected) and not report["reviewGaps"] and not report["ambiguousTarget"],
            "取证变化或不完整，请重新比较。")
    name = inputs[0]
    pair = [side(m, boards(m)[name]) for m in models]
    data = evaluate(pair, *inputs)
    if isinstance(recommend, dict):
        from .goal_router import optimize
        data["recommendations"] = optimize(pair[1], inputs[1:], recommend)
    elif recommend:
        from .recommend import search
        data["recommendations"] = search(pair[1], *inputs[1:], joint=recommend == "joint")
    data.update(run=report["run"], decision=report["decision"])
    return data


def describe(data):
    if "recommendations" in data:
        from .recommend import lines
        yield from lines(data)
    unit = data["unit"]
    worst = data.get("worst")
    nominal = "标称目标符合" if data["matched"] else "标称目标不符"
    if worst:
        yield nominal + ("　·　容差范围符合" if worst["matched"] else "　·　最坏情况超限")
        yield f"改后范围 {worst['after'][0]} 至 {worst['after'][1]} {unit}"
        if not worst["matched"]:
            yield f"低于下限最多 {worst['below']} {unit}　高于上限最多 {worst['above']} {unit}"
        yield f"改前范围 {worst['before'][0]} 至 {worst['before'][1]} {unit}"
        yield worst["assumptions"] + "　·　各参数独立取极值，同类元件使用同一容差上限，两版相同。"
    else:
        yield nominal + "　·　未评估容差"
    from .brief import VERDICT
    yield "原理图" + VERDICT[data["decision"]] + "　·　历史取证 " + data["run"] + "，未重跑 DRC"
    yield f"{data['board']} / {data['title']}　目标 {' 至 '.join(data['limits'])} {unit}（含边界）"
    yield f"改前 {data['before']} → 改后 {data['after']} {unit}　变化 {data['percent']}%"
    yield data["path"]
    for i, role in enumerate(("改前", "改后")):
        yield role + "　" + data["values"][i] + "\n" + data["notes"][i]
    yield data["assumption"]
    yield BOUNDARY
