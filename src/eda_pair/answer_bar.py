"""Local sentence preview, separate from the checks it requests."""
import tkinter as tk
from tkinter import ttk

from . import context, intent, dialog
from .native import Incomplete
from .theme import BG, BLUE, MUTED, RED, font, label, px


class AnswerBar:
    def __init__(self, panel):
        self.panel = panel
        self.frame = tk.Frame(panel.window, bg=BG, padx=px(16))
        self.text = tk.StringVar(master=self.frame)
        self.entry = ttk.Entry(self.frame, textvariable=self.text, font=font(14))
        self.entry.grid(row=0, column=0, sticky="ew")
        self.frame.columnconfigure(0, weight=1)
        self.go = ttk.Button(self.frame, text="理解回答", command=self.submit, style="Action.TButton")
        self.go.grid(row=0, column=1, padx=(px(6), 0))
        self.hint = label(self.frame, "", 12, MUTED, justify="left", wraplength=px(475))
        self.hint.grid(row=1, column=0, columnspan=2, sticky="ew", pady=px(3))
        self.frame.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(200, e.width-px(38))))
        self.entry.bind("<Return>", lambda _: self.submit())
        self.text.trace_add("write", self.edited)
        self.choices = tk.Frame(self.frame, bg=BG)
        self.choices.grid(row=2, column=0, columnspan=2, sticky="w")
        self.buttons = {}
        self.serial = 0
        self.draft = None

    def edited(self, *_):
        for child in self.choices.winfo_children():
            child.destroy()
        self.buttons.clear()
        self.serial += 1
        self.draft = None
        self.go.configure(text="理解回答")
        self.hint.configure(text="用中文回答当前追问，逗号分隔。仅本机理解，复核不会更改许可。", fg=MUTED)

    def hide(self):
        self.frame.pack_forget()
        self.text.set("")

    def show(self):
        self.edited()
        if self.panel.history["topics"]:
            self.frame.pack(side="bottom", fill="x", before=self.panel.body)
        else:
            self.frame.pack_forget()

    def submit(self):
        panel = self.panel
        pane = panel.pane
        if pane.app.busy or not panel.history or not pane.last:
            return
        if self.draft:
            answers = dict(panel.history["answers"])
            for topic, code in self.draft.items():
                answers.pop(topic, None)
                answers[topic] = code
            panel.run_agent(answers)
            return
        report, text = panel.history, self.text.get()
        version, serial = pane.version, self.serial
        try:
            text, choices, index = context.resolve(text, panel.timeline.rounds)
        except Incomplete as exc:
            self.hint.configure(text=str(exc), fg=RED)
            return
        if choices:
            self.edited()
            self.hint.configure(text=f"第 {index} 项指哪个对象？请选择后核对整句，尚未应用。", fg=BLUE)
            for key, sentence in choices.items():
                button = ttk.Button(self.choices, text=dialog.SUBJECT[key],
                                    command=lambda t=sentence: self.fill(t))
                button.pack(side="left", padx=px(3))
                self.buttons[key] = button
            return
        self.go.configure(state="disabled")
        self.hint.configure(text="正在逐项核对回答，当前判定尚未改变…", fg=BLUE)

        def done(result, error):
            if version != pane.version or not panel.window.winfo_exists():
                return
            self.go.configure(state="normal")
            if serial != self.serial or panel.history is not report:
                pane.app.status.set("回答已变化，旧解析已丢弃")
                return
            if error or not result:
                reason = str(error) if isinstance(error, Incomplete) else "无法核实回答，请重试。"
                self.hint.configure(text=reason, fg=RED)
                pane.app.status.set("需澄清，未应用本句")
                return
            self.draft = result
            self.go.configure(text="按此复核")
            self.hint.configure(text="待复核    " + context.changes(result, report, panel.data), fg=BLUE)
            pane.app.status.set("请核对理解结果，尚未应用")

        pane.app.start(lambda: intent.parse(text, report, panel.data, panel.view.bundle["boards"]),
                       done, "本机模型正在理解回答…")

    def fill(self, text):
        self.text.set(text)
        self.entry.focus_set()
        self.submit()
