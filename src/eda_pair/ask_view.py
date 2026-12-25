"""Window-local evidence Q&A."""
import tkinter as tk
from tkinter import ttk
from . import questions
from .theme import BG, BLUE, INK, WHITE, MUTED, label, font, px


class AskView:
    def __init__(self, panel):
        self.panel = panel
        self.current = None
        w = self.window = tk.Toplevel(panel.window, bg=BG)
        w.title("立创智检 · 工程问答")
        w.geometry(f"{min(px(780), w.winfo_screenwidth()-55)}x{min(px(640), w.winfo_screenheight()-80)}")
        w.minsize(px(500), px(390))
        w.bind("<Escape>", lambda _: w.destroy())
        head = tk.Frame(w, bg="#122540", padx=px(16), pady=px(12))
        head.pack(fill="x")
        label(head, "工程问答    /    只读", 16, WHITE, True).pack(side="left")
        label(head, "历史证据 · 未重跑 DRC", 12, "#C6DCFF").pack(side="right")
        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=px(12), pady=px(10))
        self.query = tk.StringVar(master=w)
        self.entry = ttk.Entry(bar, textvariable=self.query, font=font(14))
        self.entry.pack(side="left", expand=True, fill="x")
        self.entry.bind("<Return>", lambda _: self.submit())
        self.go = ttk.Button(bar, text="提问", style="Action.TButton", command=self.submit)
        self.go.pack(side="right", padx=(px(6), 0))
        row = tk.Frame(w, bg=BG)
        row.pack(fill="x", padx=px(12))
        for text in ("为什么拦截", "有什么影响", "怎么复核"):
            ttk.Button(row, text=text, command=lambda t=text: self.quick(t)).pack(side="left", padx=2)
        self.locate = ttk.Button(row, text="查看排查项", state="disabled", command=self.jump)
        self.locate.pack(side="right")
        tools = tk.Frame(w, bg=BG)
        tools.pack(fill="x", padx=px(12), pady=(px(5), 0))
        from .route_map import start
        self.map = None
        self.graph_button = ttk.Button(tools, text="关系图", style="Action.TButton",
                                       state="disabled", command=lambda: start(self))
        self.graph_button.pack(side="right")
        self.tools = {}
        for text in ("模块识别", "传播路径", "测点建议"):
            self.tools[text] = ttk.Button(tools, text=text, command=lambda t=text: self.quick(t))
            self.tools[text].pack(side="left", padx=2)
        label(w, "仅解释本机记录。条件推演不能代替实测，整板未验证。", 12, MUTED).pack(
            side="bottom", anchor="w", padx=px(14), pady=px(6))
        box = tk.Frame(w, bg=WHITE)
        box.pack(fill="both", expand=True, padx=px(12), pady=px(8))
        scroll = ttk.Scrollbar(box)
        scroll.pack(side="right", fill="y")
        self.output = tk.Text(box, wrap="char", font=font(14), fg=INK, bg=WHITE, bd=0,
                              padx=px(14), pady=px(8), spacing3=px(5), yscrollcommand=scroll.set)
        self.output.pack(fill="both", expand=True)
        scroll.configure(command=self.output.yview)
        self.output.tag_configure("heading", foreground=BLUE, font=font(14, True), spacing1=px(6))
        self.serial = 0
        self.query.trace_add("write", self.change)
        self.entry.focus_set()

    def draw(self, rows):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        for title, body in rows:
            self.output.insert("end", title + "\n", "heading")
            self.output.insert("end", body + "\n")
        self.output.configure(state="disabled")
        self.output.yview_moveto(0)

    def change(self, *_):
        if self.map and self.map.window.winfo_exists():
            self.map.window.destroy()
        self.map = None
        self.graph_button.configure(state="disabled")
        self.serial += 1
        self.locate.configure(state="disabled")
        self.draw([("待提问", "可问“为什么这个电容不能改”“如果保留这项修改可能有什么后果”。")])

    def quick(self, text):
        self.query.set(text)
        self.submit()

    def submit(self):
        pane = self.panel.pane
        if pane.app.busy or not pane.last:
            return
        query = questions.parse(self.query.get())
        if not query:
            self.draw([("请换种问法", "支持查询许可、风险、网络、模块、传播路径和测点。一次问一项。")])
            return
        serial, version, index = self.serial, pane.version, self.current
        view = self.panel.view
        self.change()
        serial = self.serial
        self.go.configure(state="disabled")
        self.draw([("核对中", "正在复查两版工程与取证记录…")])

        def done(answer, error):
            if version != pane.version or not self.window.winfo_exists():
                return
            self.go.configure(state="normal")
            if error:
                pane.invalidate()
                pane.message.configure(text="问答证据无法复核，请重新采集。")
                pane.app.status.set("问答未验证")
                return
            if serial != self.serial:
                pane.app.status.set("问题已修改，旧回答已丢弃")
                return
            self.current, rows = answer
            self.draw(rows)
            if self.current is not None:
                self.locate.configure(state="normal")
                if self.panel.data["items"][self.current]["kind"] in ("field", "connection"):
                    self.graph_button.configure(state="normal")
            pane.app.status.set("工程问答 · 仅核对本机记录")

        pane.app.start(lambda: questions.ask(view.args, view.bundle["binding"], query, index),
                       done, "本机核对中…")

    def jump(self):
        if self.current is not None and not self.panel.pane.app.busy:
            self.change()
            q = self.panel.queue
            q.selection_clear(0, "end")
            q.selection_set(self.current)
            q.see(self.current)
            self.panel.show()
            self.panel.window.lift()
            self.window.withdraw()
