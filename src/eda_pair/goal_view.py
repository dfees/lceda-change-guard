"""Read-only target checks from a bound component, never an approval action."""
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from . import design_goal
from .native import Incomplete
from .studio import Choices
from .theme import BG, BLUE, INK, RED, WHITE, font, label, px


class GoalView:
    def __init__(self, circuit):
        self.pane = circuit.pane
        self.selected = circuit.bundle["report"]
        group = circuit.group()
        self.board, self.ref = group["board"], group["ref"]
        self.serial = 0
        w = self.window = tk.Toplevel(circuit.window, bg=BG, padx=px(14), pady=px(12))
        w.title("设计目标核验 · 只读")
        w.geometry(f"{min(px(830),w.winfo_screenwidth()-60)}x{min(px(660),w.winfo_screenheight()-80)}")
        w.minsize(px(530), px(450))
        w.bind("<Escape>", lambda _: w.destroy())
        bar = tk.Frame(w, bg=INK, padx=px(12), pady=px(10))
        bar.pack(fill="x")
        label(bar, "设计目标核验", 17, WHITE, True).pack(side="left")
        label(bar, self.board + "  /  " + self.ref, 14, WHITE, True).pack(side="right")
        self.request = None
        self.chinese = ttk.Button(bar, text="中文优化", command=self.open_request)
        self.chinese.pack(side="right", padx=px(6))
        self.mode = Choices(w, [(k, v[0]) for k, v in design_goal.MODES.items()], "parallel", self.switch)
        self.mode.pack(fill="x", pady=px(6))
        self.help = label(w, "", 13, INK, wraplength=px(480), justify="left")
        self.help.pack(anchor="w")
        grid = tk.Frame(w, bg=BG)
        grid.pack(fill="x", pady=px(8))
        self.vars, self.entries, self.labels = [], [], []
        for i, title in enumerate(("另一位号", "电压", "下限", "上限", "电阻 ±%", "电容 ±%")):
            var = tk.StringVar(w)
            var.trace_add("write", self.clear)
            self.vars.append(var)
            caption = label(grid, title, 13, INK)
            caption.grid(row=i//2, column=2*(i%2), sticky="w", padx=px(6))
            self.labels.append(caption)
            entry = ttk.Entry(grid, textvariable=var, width=10)
            entry.grid(row=i//2, column=2*(i%2)+1, sticky="ew", padx=px(6), pady=px(3))
            grid.columnconfigure(2*(i%2)+1, weight=1)
            self.entries.append(entry)
        label(w, "容差两项留空仅算标称值。填百分数，固定项填 0。", 12, INK).pack(anchor="w")
        actions = tk.Frame(w, bg=BG)
        actions.pack(fill="x", pady=px(6))
        self.test = ttk.Button(actions, text="核验目标", style="Action.TButton", command=self.run)
        self.test.pack(side="left")
        self.suggest = ttk.Button(actions, text="推荐选中件", command=lambda: self.run(recommend=True))
        self.suggest.pack(side="left", padx=px(4))
        self.joint = ttk.Button(actions, text="双件优化", command=lambda: self.run(recommend="joint"))
        self.joint.pack(side="left")
        self.save = ttk.Button(actions, text="导出本机详报", command=lambda: self.run(True))
        self.save.pack(side="right")
        self.output = ScrolledText(w, wrap="char", bg=WHITE, fg=INK, font=font(14), relief="flat",
                                   padx=px(12), pady=px(10), height=6)
        self.output.pack(fill="both", expand=True)
        w.bind("<Control-Return>", lambda _: self.run())
        self.switch("parallel")

    def open_request(self):
        from .goal_request import Request
        if self.pane.app.busy:
            return
        if self.request and self.request.window.winfo_exists():
            self.request.window.lift()
            return
        self.request = Request(self)

    def show(self, message, color=INK):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.tag_configure("title", foreground=color, font=font(16, True))
        self.output.insert("end", message)
        self.output.tag_add("title", "1.0", "1.end")
        self.output.configure(state="disabled")

    def clear(self, *_):
        self.serial += 1
        self.result = None
        self.save.configure(state="disabled")
        self.show("待核验 · 请输入改后目标范围\n\n" + design_goal.BOUNDARY)

    def switch(self, mode):
        _, unit, hint = design_goal.MODES[mode]
        self.help.configure(text=hint)
        for var in self.vars:
            var.set("")
        self.labels[0].configure(text="另一位号" if mode != "parallel" else "双件时填写")
        self.entries[1].configure(state="normal" if unit == "V" else "disabled")
        self.labels[5].configure(text={"feedback":"参考电压 ±%", "divider":"输入电压 ±%"}.get(mode, "电容 ±%"))
        self.labels[1].configure(text="参考电压 V" if mode == "feedback" else "输入电压 V")
        for i, title in enumerate(("下限", "上限"), 2):
            self.labels[i].configure(text=title + " " + unit)

    def run(self, saving=False, recommend=False):
        if self.pane.app.busy or (saving and not self.result):
            return
        serial, previous = self.serial, self.result
        if saving:
            recommend = self.last_search
            # Keep the original dispatch strategy for the evidence check.
        args = (self.selected["run"], *self.pane.inputs()[:2], self.selected["permission"])
        inputs = (self.board, self.ref, self.mode.selected, *(v.get() for v in self.vars))
        self.save.configure(state="disabled")
        self.result = None
        self.show("正在重核历史取证与支路…")

        def done(data, error):
            if not self.window.winfo_exists() or serial != self.serial:
                self.pane.app.status.set("目标或窗口已变化，丢弃旧结果")
                return
            if error or not data or (saving and previous != data):
                reason = str(error) if isinstance(error, Incomplete) else "原件或证据无法核实，请重新比较。"
                self.show("目标未验证\n\n" + reason)
                self.pane.app.status.set("目标未验证，未导出")
                return
            self.last_search = recommend
            self.result = data
            self.save.configure(state="normal")
            lines = list(design_goal.describe(data))
            if saving:
                from .repair import export_lines
                try:
                    name = export_lines(lines, goal=True)
                    lines.insert(1, "已保存 reports/" + name + " · 含工程信息，勿外发")
                except Exception:
                    lines.insert(1, "保存失败，请检查本机报告目录。")
            color = BLUE if data.get("worst", data)["matched"] else RED
            if recommend:
                color = BLUE if data["recommendations"]["count"] else INK
            self.show("\n\n".join(lines), color)
            self.pane.app.status.set("标称目标核验完成，未写回工程")

        self.pane.app.start(lambda: design_goal.check(args, self.selected, *inputs, recommend=recommend), done,
                            "正在重核设计目标…")
