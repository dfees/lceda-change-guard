"""Local triage with navigation to existing read-only evidence and recheck tools."""
import tkinter as tk
from tkinter import ttk

from . import dialog, investigate, report_view
from .answer_bar import AnswerBar
from .timeline import Timeline, LIMIT, STATUS
from .brief import VERDICT
from .crosscheck import check
from .locator import lookup
from .native import require, Incomplete
from .theme import BG, BLUE, INK, MUTED, WHITE, font, label, px


def start(view):
    pane = view.pane
    if pane.app.busy or not pane.last:
        return
    if view.diagnosis and view.diagnosis.window.winfo_exists():
        view.diagnosis.window.lift()
        return
    version = pane.version
    view.explain.configure(state="disabled", text="核对中…")

    def load():
        bundle = check(*view.args, explain=True)
        require(bundle["binding"] == view.bundle["binding"], "取证已变化")
        return bundle["diagnosis"]

    def done(data, error):
        if version != pane.version or not view.window.winfo_exists():
            pane.app.status.set("已关闭或切换输入，排查结果已丢弃")
            return
        if error or not data:
            pane.invalidate()
            pane.message.configure(text="排查证据无法复核，旧结论已撤下。请重新采集。")
            pane.app.status.set("排查未验证")
            return
        view.explain.configure(state="normal", text="根因排查")
        view.diagnosis = DiagnosisView(view, data)
        pane.app.status.set("已核对本机记录，未重跑 DRC 或写入工程")

    pane.app.start(load, done, "正在重核网络变化并试算走线影响…")


def answer_evidence(data, report):
    """Summarize only visible, bound findings; keep unrelated estimates separate."""
    if report["status"] != "review":
        return []
    answers = report["answers"]
    lines = []
    fields = [x for x in data["items"] if x["kind"] == "field"]
    if "fields" in answers:
        for item in fields[:3]:
            ref = item["rows"][0]["ref"]
            prefix = item["board"] + " / " + ref
            values = [r for r in item["rows"] if r["area"] == "component" and r["field"] == "value"]
            bom = [r for r in item["rows"] if r["area"] == "bom" and r["field"].casefold() == "value"]
            if len(values) != 1:
                lines.append(prefix + " · 许可外字段，详见排查项。")
                continue
            row = values[0]
            delta = f"{row['before']} → {row['after']}"
            if len(bom) == 1:
                other = bom[0]
                state = ("BOM 改值一致" if (row["before"], row["after"]) == (other["before"], other["after"])
                         else f"BOM 另记 {other['before']} → {other['after']}，请核实")
            else:
                state = "未取得唯一 BOM 改值对照"
            note = {"keep": "与保持原值冲突", "planned": "有意修改仍超出许可",
                    "unsure": "待核实，仍超出许可"}[answers["fields"]]
            lines.append(f"{prefix} · {row.get('page') or '页码未知'}    {delta}    {state}    {note}")
            lines.append(item["impact"])
        if len(fields) > 3:
            lines.append(f"另有 {len(fields)-3} 项，详见排查列表。")
    if "links" in answers:
        for item in [x for x in data["items"] if x["kind"] == "connection"][:3]:
            lines.append(item["board"] + " · " + " / ".join(item["facts"][:3]))
    return lines


class DiagnosisView:
    def __init__(self, view, data):
        self.pane, self.data = view.pane, data
        self.view = view
        self.history = None
        self.index = None
        w = self.window = tk.Toplevel(view.window, bg=BG)
        w.title("立创智检  ·  根因排查与修复建议")
        w.geometry(f"{min(px(990), w.winfo_screenwidth()-60)}x{min(px(710), w.winfo_screenheight()-84)}")
        w.minsize(px(560), px(455))
        w.bind("<Escape>", lambda _: w.destroy())
        bar = tk.Frame(w, bg="#122540", padx=px(18), pady=px(12))
        bar.pack(fill="x")
        label(bar, "根因排查   /   修复建议", 18, WHITE, True).pack(side="left")
        decision = VERDICT[self.pane.last["decision"]]
        label(bar, f"原理图{decision}    ·    只读推演", 13, "#C6DCFF", True).pack(side="right")
        self.timeline = Timeline(view.bundle["binding"])
        head = tk.Frame(w, bg=BG)
        head.pack(fill="x", padx=px(16))
        self.log = ttk.Button(head, text="历次复核", command=self.show_rounds, state="disabled")
        self.log.pack(side="right")
        self.ask_view = None
        self.ask_button = ttk.Button(head, text="工程问答", command=self.ask)
        self.ask_button.pack(side="right", padx=px(4))
        self.center = None
        self.report_button = ttk.Button(head, text="报告中心", command=lambda: report_view.start(self))
        self.report_button.pack(side="right")
        target = label(head, data["target"], 14, INK, True, wraplength=px(510), justify="left")
        target.pack(fill="x", side="left", expand=True, pady=px(10))
        footer = tk.Frame(w, bg=WHITE, padx=px(14), pady=px(10))
        footer.pack(side="bottom", fill="x")
        self.locate = ttk.Button(footer, text="原图定位", command=self.jump, state="disabled")
        self.locate.pack(side="left")
        self.pcb = ttk.Button(footer, text="PCB 对照", command=self.pane.pcb_button.invoke)
        self.pcb.pack(side="left", padx=px(8))
        self.agent = ttk.Button(footer, text="自主诊断", command=self.run_agent)
        self.agent.pack(side="left")
        self.recheck = ttk.Button(footer, text="修复复验", style="Action.TButton",
                                  command=self.open_recheck)
        self.recheck.pack(side="right")
        if self.pane.repair.instate(["disabled"]):
            self.recheck.configure(state="disabled")
        label(w, "基于两版记录推演，未验证实际故障或整板导通。修复复验只比较已有记录。",
              12, MUTED).pack(side="bottom", anchor="w", padx=px(18), pady=px(8))

        self.answer = AnswerBar(self)
        body = self.body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True, padx=px(14))
        body.rowconfigure(1, weight=1)
        body.columnconfigure(1, weight=1)
        nav = tk.Frame(body, bg=WHITE)
        label(nav, f"排查顺序    /    {len(data['items'])} 项", 14, INK, True).pack(
            anchor="w", padx=px(12), pady=px(9))
        scroll = ttk.Scrollbar(nav)
        scroll.pack(side="right", fill="y")
        self.queue = tk.Listbox(nav, width=29, height=2, font=font(14), fg=INK, bg=WHITE,
                                bd=0, activestyle="dotbox", exportselection=False,
                                selectbackground="#DEEBFF", selectforeground="#163D7C",
                                highlightthickness=1, highlightbackground=WHITE,
                                highlightcolor=BLUE, yscrollcommand=scroll.set)
        self.queue.pack(fill="both", expand=True)
        scroll.configure(command=self.queue.yview)
        for i, item in enumerate(data["items"]):
            self.queue.insert("end", f" {i+1:02}   {item['title']}")
        self.queue.bind("<<ListboxSelect>>", self.show)
        self.queue.bind("<Return>", lambda _: self.locate.invoke())
        right = tk.Frame(body, bg=WHITE)
        right.grid(row=1, column=1, sticky="nsew")
        side = ttk.Scrollbar(right)
        side.pack(side="right", fill="y")
        self.text = tk.Text(right, wrap="char", font=font(14), bd=0, padx=px(16), pady=px(10),
                            fg=INK, bg=WHITE, spacing3=px(4), yscrollcommand=side.set,
                            height=1, width=1, highlightthickness=0, takefocus=True)
        self.text.pack(fill="both", expand=True)
        side.configure(command=self.text.yview)
        self.text.tag_configure("title", foreground=INK, font=font(17, True), spacing3=px(7))
        self.text.tag_configure("label", foreground=BLUE, font=font(13, True), spacing1=px(8))
        self.text.tag_configure("impact", foreground="#96551B")
        self.text.tag_configure("model", foreground="#164B90", background="#ECF4FF")
        self.text.bind("<Tab>", lambda e: (self.queue.focus_set(), "break")[1])

        def layout(event):
            narrow = event.width < px(800)
            nav.grid(row=0 if narrow else 1, column=0, columnspan=2 if narrow else 1, sticky="nsew",
                     padx=(0, 0 if narrow else px(10)), pady=(0, px(8) if narrow else 0))
            target.configure(wraplength=max(200, event.width-px(350)))

        body.bind("<Configure>", layout)
        self.queue.selection_set(0)
        self.queue.focus_set()
        self.show()

    def show(self, event=None):
        pos = self.queue.curselection()
        if not pos:
            return
        if self.history and not self.pane.repair.instate(["disabled"]):
            self.recheck.configure(state="normal")
        item = self.data["items"][pos[0]]
        text = self.text
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("end", item["board"] + "   /   " + item["title"] + "\n", "title")
        text.insert("end", "01    可核对的记录\n", "label")
        for fact in item["facts"]:
            text.insert("end", fact + "\n")
        if "experiment" in item:
            text.insert("end", "铜层推演    " + item["experiment"] + "\n", "model")
        for key, title in (("impact", "02    可能影响"), ("action", "03    建议先查"), ("verify", "04    修订后复验")):
            text.insert("end", title + "\n", "label")
            text.insert("end", item[key] + "\n", key)
        text.configure(state="disabled")
        text.yview_moveto(0)
        self.index = None
        self.item = item
        sheets = self.pane.last.get("_sheets")
        if sheets:
            for row in item["rows"]:
                if row in self.pane.visible and any(lookup(sheets, row, r) for r in ("after", "before")):
                    self.index = self.pane.visible.index(row)
                    break
        self.locate.configure(state="normal" if self.index is not None else "disabled")

    def open_recheck(self):
        if self.pane.app.busy or not self.pane.last:
            return
        self.pane.repair.invoke()
        review = self.pane.repair_view
        if review and review.window.winfo_exists():
            for row in self.item["rows"]:
                for i, issue in enumerate(review.items):
                    if issue["row"] == row:
                        review.rows.current(i)
                        review.suggest()
                        return

    def jump(self):
        if self.index is not None and not self.pane.app.busy and self.pane.last:
            self.pane.select_row(self.index)
            self.pane.open_sheet()

    def respond(self, topic, code):
        previous = self.history
        if not previous or topic not in previous["topics"]:
            return
        answers = dict(previous["answers"])
        answers.pop(topic, None)
        answers[topic] = code
        self.run_agent(answers)

    def run_agent(self, answers=None):
        pane = self.pane
        if pane.app.busy or not pane.last:
            return
        version = pane.version
        if self.center and self.center.window.winfo_exists():
            self.center.window.destroy()
        if answers is None and self.history:
            answers = dict(self.history["answers"])
        self.answer.hide()
        self.log.configure(state="disabled")
        self.agent.configure(state="disabled", text="诊断中…")
        self.history = None
        self.queue.selection_clear(0, "end")
        self.queue.configure(state="disabled")
        self.index = None
        self.locate.configure(state="disabled")
        self.recheck.configure(state="disabled")
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "本机 Qwen 正在安排只读检查…\n", "title")
        self.text.insert("end", "仅使用异常类别与检查状态。不会向模型提供工程内容。")
        self.text.configure(state="disabled")
        args, binding = self.view.args, self.view.bundle["binding"]

        def finish(result, error):
            if version != pane.version or not self.window.winfo_exists():
                pane.app.status.set("已关闭或更换输入，诊断结果已丢弃")
                return
            if result and not error:
                try:
                    self.timeline.record(result)
                except (ValueError, TypeError, KeyError, Incomplete):
                    error = True
            if error or not result:
                pane.invalidate()
                pane.message.configure(text="诊断无法复核，旧结论已撤下。请核对两版文件并重新采集。")
                pane.app.status.set("诊断未验证")
                return
            self.history = result
            self.log.configure(state="normal", text=f"历次复核 · {self.timeline.total}")
            self.queue.configure(state="normal")
            self.agent.configure(state="normal", text="自主诊断")
            self.draw_report()
            pane.app.status.set("只读复核结束，未重跑 DRC，未修改许可或工程")

        pane.app.start(lambda: investigate.investigate(args, binding, answers), finish, "本机 Qwen 正在安排复核…")

    def draw_report(self):
        data = self.history
        self.answer.show()
        text = self.text
        text.configure(state="normal")
        text.delete("1.0", "end")
        state = STATUS[data["status"]]
        text.insert("end", f"第 {self.timeline.total} 轮    /    " + state + "\n", "title")
        text.insert("end", VERDICT[data["decision"]] + "    ·    历史取证，未重跑 DRC，整板未验证\n", "model")
        text.insert("end", f"本机 {data['model']}   ·   请求 {data['calls']} 次   ·   {data['elapsedMs']/1000:.1f} 秒\n")
        if self.timeline.total > 1:
            for line in self.timeline.changes(len(self.timeline.rounds)-1):
                text.insert("end", line + "\n", "impact")
        highlights = answer_evidence(self.data, data)
        if highlights:
            text.insert("end", "回答涉及的证据    /    只读复核\n", "label")
            for line in highlights:
                text.insert("end", line + "\n")
        for i, row in enumerate(data["steps"], 1):
            source = {"model": "模型选择", "answer": "回答优先", "required": "规则必查"}[row["route"]]
            key = investigate.LABELS[row["tool"]]
            if row["tool"] == "影响" and highlights:
                key = "全局器件推演"
            verdict = investigate.STATE[row["state"]]
            text.insert("end", f"{i:02}    {key}   /   {verdict}    ·    {source}\n", "label")
            text.insert("end", row["detail"] + "\n")
        self.responses = {}
        if data["topics"]:
            left = len(data["topics"]) - len(data["answers"])
            text.insert("end", f"尚未回答 {left} 项    ·    可修改回答，原许可不变\n", "label")
            for topic in data["topics"]:
                text.insert("end", dialog.TOPICS[topic][0] + "\n")
                for code, (name, _) in dialog.options(topic).items():
                    button = ttk.Button(text, text=name, width=12,
                                        command=lambda t=topic, c=code: self.respond(t, c))
                    if data["answers"].get(topic) == code:
                        button.configure(state="disabled", text="✓ " + name)
                    self.responses[topic, code] = button
                    text.window_create("end", window=button, padx=px(2), pady=px(2))
                text.insert("end", "\n")
                if topic in data["answers"]:
                    text.insert("end", dialog.describe(topic, data["answers"][topic]) + "\n", "impact")
        if data["topics"]:
            for item in self.data["items"]:
                if item["kind"] in ("field", "target"):
                    text.insert("end", item["board"] + " · " + item["title"] + "\n", "impact")
        elif data["questions"]:
            text.insert("end", "需你核实    /    返回主界面补充或更换输入\n", "label")
            for q in data["questions"]:
                text.insert("end", "•  " + q + "\n", "impact")
        text.insert("end", "\n选择排查项查看对应证据与定位。诊断不改变许可判定。")
        text.configure(state="disabled")
        text.yview_moveto(0)

    def show_rounds(self):
        if self.pane.app.busy or not self.history:
            return
        self.answer.hide()
        self.queue.selection_clear(0, "end")
        self.index = None
        self.locate.configure(state="disabled")
        self.recheck.configure(state="disabled")
        text = self.text
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("end", "历次复核    /    仅当前窗口\n", "title")
        text.insert("end", f"同一份历史取证 · {self.timeline.binding[:12]}    未重跑 DRC，未写入\n", "model")
        self.back = ttk.Button(text, text="回到本轮", command=self.draw_report)
        text.window_create("end", window=self.back, pady=px(6))
        self.reset = ttk.Button(text, text="清空回答并复核", command=lambda: self.run_agent({}))
        text.window_create("end", window=self.reset, padx=px(6))
        text.insert("end", f"\n保留最近 {LIMIT} 轮。旧轮次只供对照，不能代替本轮结论。\n")
        records = self.timeline.rounds
        for i in reversed(range(len(records))):
            r = records[i]
            number = self.timeline.total - len(records) + i + 1
            role = "本轮" if i == len(records)-1 else "历史"
            text.insert("end", f"{role}  {number:02}    {STATUS[r['status']]}    ·    {VERDICT[r['decision']]}\n", "label")
            for line in self.timeline.changes(i):
                text.insert("end", line + "\n", "impact")
            if r["answers"]:
                labels = [dialog.SUBJECT[k] + " · " + dialog.options(k)[v][0] for k, v in r["answers"].items()]
                text.insert("end", "已答  " + "、".join(labels) + "\n", "model")
            for row in r["steps"]:
                text.insert("end", investigate.LABELS[row["tool"]] + " · " + row["detail"] + "\n")
            if r.get("modelError"):
                text.insert("end", "模型未完成，本轮检查不完整。\n", "impact")
        text.configure(state="disabled")
        text.yview_moveto(0)

    def ask(self):
        from .ask_view import AskView
        if self.pane.app.busy or not self.pane.last:
            return
        if not self.ask_view or not self.ask_view.window.winfo_exists():
            self.ask_view = AskView(self)
        view = self.ask_view
        view.window.deiconify()
        view.window.lift()
        selected = self.queue.curselection()
        view.current = selected[0] if selected else None
        view.quick("有什么影响" if selected else "为什么拦截")
