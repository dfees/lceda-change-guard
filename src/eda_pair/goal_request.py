"""Preview explicit operands before dispatching a bounded search."""
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from . import goal_language as language
from .theme import BG, INK, WHITE, font, label, px


class Request:
    def __init__(self, view):
        self.view = view
        w = self.window = tk.Toplevel(view.window, bg=BG, padx=px(14), pady=px(12))
        w.title("中文优化 · 先核对计划")
        w.geometry(f"{min(px(720), w.winfo_screenwidth()-60)}x{min(px(530), w.winfo_screenheight()-90)}")
        w.bind("<Escape>", lambda _: w.destroy())
        label(w, f"中文优化  /  {view.board} · {view.ref}", 17, INK, True).pack(anchor="w")
        label(w, "例：放电时间常数 0.72ms±3%，尽量只修改一个元件\n可补充：电阻容差 1%，电容容差 5%，搭配 C1",
              13, INK, justify="left").pack(anchor="w", pady=px(8))
        self.text = tk.Text(w, height=3, wrap="char", font=font(14), bg=WHITE)
        self.text.pack(fill="x")
        row = tk.Frame(w, bg=BG)
        row.pack(fill="x", pady=px(8))
        self.preview = ttk.Button(row, text="解析要求", command=self.parse)
        self.preview.pack(side="left")
        self.apply = ttk.Button(row, text="按计划试算", style="Action.TButton", command=self.run)
        self.apply.pack(side="right")
        self.output = ScrolledText(w, font=font(14), wrap="char", relief="flat", padx=10, pady=10)
        self.output.pack(fill="both", expand=True)
        self.text.bind("<<Modified>>", self.edit)
        self.text.bind("<Tab>", lambda _: (self.preview.focus_set(), "break")[1])
        self.text.focus_set()
        self.reset()

    def show(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.configure(state="disabled")

    def reset(self):
        self.plan = None
        self.apply.configure(state="disabled")
        self.show("请填写优化要求，目标误差和元件容差分别计算。")

    def edit(self, *_):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            self.reset()

    def parse(self):
        self.edit()
        self.reset()
        try:
            self.plan = language.parse(self.text.get("1.0", "end-1c"), self.view.ref)
        except ValueError as exc:
            self.show("需补充 · " + str(exc))
            return
        self.show("\n\n".join(language.describe(self.plan, self.view.board, self.view.ref)))
        self.apply.configure(state="normal")

    def run(self):
        self.edit()
        if not self.plan or self.view.pane.app.busy:
            return
        view, plan = self.view, self.plan
        self.window.destroy()
        view.mode.choose(plan["mode"])
        for var, value in zip(view.vars, plan["values"]):
            var.set(value)
        view.run(recommend="joint" if plan["strategy"] == "joint" else True)
