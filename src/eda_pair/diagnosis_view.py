"""Local triage with navigation to existing read-only evidence and recheck tools."""
import tkinter as tk
from tkinter import ttk

from .brief import VERDICT
from .crosscheck import check
from .locator import lookup
from .native import require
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


class DiagnosisView:
    def __init__(self, view, data):
        self.pane, self.data = view.pane, data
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
        target = label(w, data["target"], 14, INK, True, wraplength=px(510), justify="left")
        target.pack(fill="x", padx=px(18), pady=px(10))
        footer = tk.Frame(w, bg=WHITE, padx=px(14), pady=px(10))
        footer.pack(side="bottom", fill="x")
        self.locate = ttk.Button(footer, text="原图定位", command=self.jump, state="disabled")
        self.locate.pack(side="left")
        self.pcb = ttk.Button(footer, text="PCB 对照", command=self.pane.pcb_button.invoke)
        self.pcb.pack(side="left", padx=px(8))
        self.recheck = ttk.Button(footer, text="修复复验", style="Action.TButton",
                                  command=self.open_recheck)
        self.recheck.pack(side="right")
        if self.pane.repair.instate(["disabled"]):
            self.recheck.configure(state="disabled")
        label(w, "基于两版记录推演，未验证实际故障或整板导通。修复复验只比较已有记录。",
              12, MUTED).pack(side="bottom", anchor="w", padx=px(18), pady=px(8))

        body = tk.Frame(w, bg=BG)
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
            target.configure(wraplength=max(200, event.width-px(16)))

        body.bind("<Configure>", layout)
        self.queue.selection_set(0)
        self.queue.focus_set()
        self.show()

    def show(self, event=None):
        pos = self.queue.curselection()
        if not pos:
            return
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
