"""Local read-only chart of the same winners used in the report."""
import tkinter as tk
from tkinter import ttk
from fractions import Fraction

from .decisions import rows
from .theme import BG, BLUE, INK, LINE, MUTED, WHITE, font, px


def metrics(data):
    result = data["recommendations"]
    candidates = result["decisions"]
    for field in ("margin", "mW"):
        if not candidates or not all(field in c for c in candidates.values()):
            continue
        peak = max(Fraction(c[field]) for c in candidates.values())
        for key, candidate in candidates.items():
            yield field, key, float(Fraction(candidate[field])/peak) if peak else 0.0


def chart(parent, data):
    result = data["recommendations"]
    bars = {(field, key): part for field, key, part in metrics(data)}
    window = tk.Toplevel(parent, bg=BG)
    window.title("多方案对比 · 只读试算")
    window.geometry(f"{min(px(810), window.winfo_screenwidth()-60)}x{min(px(655), window.winfo_screenheight()-90)}")
    window.minsize(px(460), px(340))
    window.bind("<Escape>", lambda _: window.destroy())
    scroll = ttk.Scrollbar(window)
    scroll.pack(side="right", fill="y")
    canvas = tk.Canvas(window, bg=BG, highlightthickness=0, takefocus=True, yscrollcommand=scroll.set)
    canvas.pack(fill="both", expand=True)
    scroll.configure(command=canvas.yview)
    canvas.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
    for key, step in (("Down",1), ("Up",-1), ("Next",1), ("Prior",-1)):
        canvas.bind("<"+key+">", lambda e, n=step: canvas.yview_scroll(n, "pages" if e.keysym in ("Next","Prior") else "units"))
    canvas.focus_set()

    def draw(event):
        canvas.delete("all")
        width = event.width
        x = px(28)
        y = px(15)

        def line(text, size=13, color=INK, bold=False):
            nonlocal y
            tag = canvas.create_text(x, y, text=text, font=font(size, bold), fill=color,
                                     anchor="nw", width=max(1, width-2*x))
            y = canvas.bbox(tag)[3] + px(5)

        unit = data["unit"]
        scope = "容差全范围" if "worst" in data else "仅标称，未评估容差"
        line(f"{data['title']}   /   {result['count']} 组可行替代方案", 19, INK, True)
        line(f"{data['board']}  ·  目标 {' 至 '.join(data['limits'])} {unit}  ·  {scope}")
        line("各指标从零到所示最大值，跨行同尺度。复用仅供选料参考，未查价格。", 13, MUTED)
        if result.get("locked"):
            line("禁止改动 · " + "、".join(result["locked"]), 14, INK, True)
        if result.get("power"):
            line(result["power"]["summary"], 13, MUTED)
        if data.get("worst", data)["matched"] and (not result.get("power") or result["power"]["within"]):
            line("当前参数已满足目标，建议保留。", 14, BLUE, True)
        for position, (key, title, item, reason) in enumerate(rows(result), 1):
            y += px(7)
            top = y
            y += px(12)
            if item:
                change = "，".join(k+" → "+v for k,v in item["changes"].items())
                line(f"{position}   {title}     {change}", 16, BLUE, True)
                line(f"{reason}   ·   标称 {item['nominal']} {unit}", 13)
                if "worst" in data:
                    line(f"容差范围 {item['minimum']} 至 {item['maximum']} {unit}", 13, MUTED)
                for field, name, suffix, color in (("margin","裕量 ↑",unit,BLUE), ("mW","功耗 ↓","mW","#9E550D")):
                    fraction = bars.get((field, key))
                    if fraction is None:
                        continue
                    length = max(1, width-2*x-px(225))
                    canvas.create_rectangle(x, y+px(5), x+length, y+px(13), fill=LINE, outline="")
                    if fraction:
                        canvas.create_rectangle(x, y+px(5), x+length*fraction, y+px(13), fill=color, outline="")
                    canvas.create_text(x+length+px(10), y, anchor="nw", font=font(13), fill=INK,
                                       text=f"{name}   {item[field]} {suffix}")
                    y += px(24)
            else:
                line(f"{position}   {title}   ·   {reason}", 14, MUTED)
            y += px(8)
            box = canvas.create_rectangle(px(12), top, width-px(12), y, fill=WHITE, outline=LINE)
            canvas.tag_lower(box)
        y += px(12)
        line("历史取证 · 仅作理想模型试算，未写入工程，未重跑 DRC。Esc 返回。", 13, MUTED)
        canvas.configure(scrollregion=(0, 0, width, y+px(12)))

    canvas.bind("<Configure>", draw)
    return window
