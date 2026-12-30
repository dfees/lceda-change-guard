"""Local board-wide search with explicit disambiguation."""
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from . import discovery, design_goal, auto_parts
from .native import Incomplete
from .theme import BG, INK, WHITE, font, label, px


class Finder:
    def __init__(self, circuit):
        self.pane = circuit.pane
        self.report = circuit.bundle["report"]
        self.window = w = tk.Toplevel(circuit.window, bg=BG, padx=px(14), pady=px(12))
        w.title("自动找支路 · 两版原理图")
        w.geometry(f"{min(px(850), w.winfo_screenwidth()-60)}x{min(px(640), w.winfo_screenheight()-90)}")
        w.minsize(px(520), px(430))
        w.bind("<Escape>", lambda _: w.destroy())
        label(w, "从设计目标查找支路", 18, INK, True).pack(anchor="w")
        label(w, "例：放电时间常数 0.72ms±3%，电阻容差1%，电容容差1%　·　无需位号",
              13, INK, wraplength=px(490), justify="left").pack(anchor="w", pady=6)
        self.text = tk.StringVar(w)
        entry = ttk.Entry(w, textvariable=self.text, font=font(14))
        entry.pack(fill="x")
        entry.bind("<Return>", lambda _: self.search())
        entry.focus_set()
        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", pady=8)
        self.find = ttk.Button(bar, text="识别支路", command=self.search, style="Action.TButton")
        self.find.pack(side="left")
        self.optimize = ttk.Button(bar, text="自动择件", command=self.run)
        self.optimize.pack(side="left", padx=8)
        self.chart = None
        self.compare = ttk.Button(bar, text="方案对比", command=self.compare_choices)
        self.compare.pack(side="left", padx=(0, 8))
        self.save = ttk.Button(bar, text="保存试算", command=lambda: self.run(True))
        self.save.pack(side="left")
        self.status = label(w, "", 13, INK, True, wraplength=px(490), justify="left")
        self.status.pack(anchor="w")
        frame = tk.Frame(w, bg=BG)
        frame.pack(fill="x", pady=6)
        scroll = ttk.Scrollbar(frame)
        scroll.pack(side="right", fill="y")
        self.listbox = tk.Listbox(frame, height=4, exportselection=False, font=font(14),
                                  yscrollcommand=scroll.set, relief="flat", bg=WHITE)
        self.listbox.pack(fill="x", expand=True)
        scroll.configure(command=self.listbox.yview)
        self.listbox.bind("<<ListboxSelect>>", self.pick)
        follow_bar = tk.Frame(w, bg=BG)
        follow_bar.pack(fill="x", pady=(0, 6))
        self.prompt = tk.StringVar(w)
        self.agent = ttk.Button(follow_bar, text="本机规划", command=self.plan)
        self.agent.pack(side="right", padx=(6, 0))
        self.ask = ttk.Button(follow_bar, text="追问 / 重算", command=self.follow)
        self.ask.pack(side="right")
        prompt = ttk.Entry(follow_bar, textvariable=self.prompt, font=font(14))
        prompt.pack(fill="x", expand=True)
        prompt.bind("<Return>", lambda _: self.follow())
        self.out = ScrolledText(w, font=font(14), wrap="char", relief="flat", padx=12, pady=10)
        self.out.pack(fill="both", expand=True)
        self.text.trace_add("write", self.reset)
        self.reset()

    def show(self, text):
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.insert("end", text)
        self.out.configure(state="disabled")

    def close_chart(self):
        self.compare.configure(state="disabled")
        if self.chart is not None and self.chart.winfo_exists():
            self.chart.destroy()
        self.chart = None

    def compare_choices(self):
        if not self.solution or not self.solution["recommendations"]["decisions"]:
            return
        if self.chart is not None and self.chart.winfo_exists():
            self.chart.lift()
            return
        from .decision_view import chart
        self.chart = chart(self.window, self.solution)

    def forget(self):
        self.agent.configure(state="disabled")
        self.route = None
        self.turns = ()
        self.prompt.set("")
        self.ask.configure(state="disabled")

    def plan(self):
        if self.pane.app.busy or not self.solution:
            return
        from . import adaptive
        ticket, args = self.ticket, self.args()
        text, turns = self.prompt.get().strip(), self.turns
        result, choice, target = self.result, self.choice, self.text.get()
        self.close_chart()
        self.save.configure(state="disabled")
        self.show("本机 Qwen 正在选择只读工具；全部要求校验通过后才重算…")

        def done(route, error):
            self.pane.app.status.set("规划结束 · 未写入工程")
            if not self.window.winfo_exists() or ticket is not self.ticket:
                return
            if args != self.args():
                self.reset()
                return
            if error or not route or self.prompt.get().strip() != text:
                reason = str(error) if isinstance(error, Incomplete) else "输入已变化或规划失败。"
                self.show("未应用计划，保留上次条件。" + reason)
                return
            self.turns = turns + route["steps"]
            self.route = route
            self.prompt.set("")
            self.run()

        self.pane.app.start(lambda: adaptive.dispatch(text, args, self.report, target, result, choice, turns), done, "本机 Qwen 规划中…")

    def follow(self):
        if self.pane.app.busy or not self.solution:
            return
        from . import follow
        turn = self.prompt.get().strip()
        try:
            plan = self.result["plan"]
            for text in (*self.turns, turn):
                plan, _ = follow.refine(plan, self.choice["refs"], text)
        except Incomplete as exc:
            self.close_chart()
            self.save.configure(state="disabled")
            self.show("未应用追问，原条件保留。"+str(exc))
            return
        self.route = None
        self.turns += (turn,)
        self.prompt.set("")
        self.run()

    def reset(self, *_):
        self.forget()
        self.close_chart()
        self.ticket = object()
        self.result = self.choice = self.solution = None
        self.optimize.configure(state="disabled")
        self.save.configure(state="disabled")
        self.listbox.delete(0, "end")
        self.status.configure(text="扫描各板卡，不限定当前器件。仅列出两版可比的候选。")
        self.show("支持独立并联放电、空载一阶低通、电阻分压和条件反馈。\n\n"
                  "分压请补充输入电压，反馈请补充参考电压。默认只试单件，可加「尽量只改一个元件」或「双件优化」。需要同板参考时加「优先复用BOM」。放电可加「初始电压5V，功耗上限4mW」，分压只加功耗上限。\n\n仅重核历史取证，不写工程。")

    def args(self):
        return self.report["run"], *self.pane.inputs()[:2], self.report["permission"]

    def search(self):
        if self.pane.app.busy:
            return
        self.reset()
        ticket, args, text = self.ticket, self.args(), self.text.get()
        self.status.configure(text="正在重核两版接线与器件身份…")

        def done(data, error):
            self.pane.app.status.set("支路识别结束，未写回工程")
            if not self.window.winfo_exists() or ticket is not self.ticket:
                return
            if error or not data or not data["found"]:
                self.status.configure(text="未验证 · 未选择支路")
                self.show(str(error) if isinstance(error, Incomplete) else
                          "没有找到两版可核对的受支持支路。请检查接线、装配、BOM、模型或取证。")
                return
            self.result = data
            for item in data["found"]:
                self.listbox.insert("end", f"{item['board']}  /  {', '.join(item['refs'])}    {item['data']['path']}")
            count = len(data["found"])
            if count == 1:
                self.listbox.selection_set(0)
                self.pick()
            else:
                self.status.configure(text=f"发现 {count} 条候选，请选择要核验的板卡与支路。")
                self.show("未自动选择。请按板卡和端点核对。")

        self.pane.app.start(lambda: discovery.scan(args, self.report, text)[0], done,
                            "从历史记录识别可比支路…")

    def pick(self, *_):
        self.forget()
        self.close_chart()
        self.ticket = object()
        self.solution = self.choice = None
        self.save.configure(state="disabled")
        self.optimize.configure(state="disabled")
        selected = self.listbox.curselection()
        if not self.result or len(selected) != 1:
            self.status.configure(text="未选择支路")
            self.show("")
            return
        self.optimize.configure(state="normal")
        self.choice = self.result["found"][selected[0]]
        self.status.configure(text="当前候选 · " + self.choice["board"] + " / " + "、".join(self.choice["refs"]))
        strategy = auto_parts.LABEL[self.result["plan"]["strategy"]]
        if self.result["plan"].get("reuse"):
            strategy += " · 优先复用 BOM"
        if "power" in self.choice["data"]:
            strategy += "\n" + self.choice["data"]["power"]["summary"]
        self.show("择件范围为上述支路全部 R、C · " + strategy + " · 不授权替换\n\n"
                  + "\n\n".join(design_goal.describe(self.choice["data"])))

    def run(self, saving=False):
        if self.pane.app.busy or not self.choice or (saving and not self.solution):
            return
        ticket, args, text = self.ticket, self.args(), self.text.get()
        result, choice, prior = self.result, self.choice, self.solution
        self.close_chart()
        turns = self.turns
        self.agent.configure(state="disabled")
        self.ask.configure(state="disabled")
        self.solution = None
        self.save.configure(state="disabled")
        self.show("正在复核取证并比较各元件方案…")

        def done(data, error):
            self.pane.app.status.set("试算结束，未写回工程")
            if not self.window.winfo_exists() or ticket is not self.ticket:
                return
            if error or not data or (saving and data != prior) or args != self.args():
                self.reset()
                self.status.configure(text="未验证 · 试算已撤除")
                self.show(str(error) if isinstance(error, Incomplete) else "请重新识别支路。")
                return
            if self.route and "status" in self.route:
                from .adaptive import observe
                try:
                    valid = observe(data) == self.route["status"]
                except Incomplete:
                    valid = False
                if not valid:
                    self.reset()
                    self.status.configure(text="复算状态已变化 · 请重新识别")
                    return
            self.solution = data
            self.agent.configure(state="normal")
            self.ask.configure(state="normal")
            self.status.configure(text=f"已试算 · {len(turns)} 轮追问 · 可用本机规划「帮我分析一下，给出建议」或追问「解释第二个方案」")
            if data["recommendations"]["decisions"]:
                self.compare.configure(state="normal")
            self.save.configure(state="normal")
            if data["recommendations"].get("conflict"):
                self.status.configure(text="原条件无解 · 可追问「如何解围」或「生成评审报告」 · 不自动放宽")
            lines = list(design_goal.describe(data))
            if data["recommendations"].get("review") and not saving:
                lines.insert(0, "预览 · 点击保存试算可导出本机 HTML，含工程信息，请勿外发。")
            if self.route:
                lines.insert(0, "本机 Qwen 工具选择 · " + self.route["model"] + "\n规则核对 · " + " → ".join(self.route["steps"]))
            if saving:
                from .repair import export_lines
                try:
                    name = export_lines(lines, goal=True)
                    lines.insert(0, "已保存 reports/" + name + " · 含工程信息，勿外发")
                except Exception:
                    lines.insert(0, "保存失败，请检查本机报告目录。")
            self.show("\n\n".join(lines))

        self.pane.app.start(lambda: auto_parts.run(args, self.report, text, result, choice, turns),
                            done, "只读比较元件替代方案…")
