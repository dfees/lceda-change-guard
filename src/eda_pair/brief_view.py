"""Local identifiers stay on screen. Export contains only fixed labels and counts."""
import os
import tkinter as tk
from tkinter import ttk

from . import brief
from .crosscheck import check
from .native import c, fingerprint, require
from .locator import lookup
from eda_snapshot.client import ReadError
from .theme import BG, BLUE, INK, MUTED, RED, TEAL, WHITE, box, label, px, font


def open_brief(pane):
    if pane.app.busy or not pane.last:
        return
    if pane.brief and pane.brief.window.winfo_exists():
        pane.brief.window.lift()
        return
    version = pane.version
    report = pane.last
    args = (report["run"], *pane.inputs()[:2], report["permission"])

    def load():
        result = check(*args)
        expected = dict(report, origin="native_replay")
        for record in (expected, result["report"]):
            record.pop("_sheets", None)
        require(fingerprint(expected) == fingerprint(result["report"]), "记录已变化")
        return result

    def done(data, error):
        if version != pane.version:
            pane.app.status.set("已切换输入，旧联查已丢弃")
        elif error or not data:
            pane.invalidate()
            pane.message.configure(text="未能复核原件或记录，旧判定已撤下。请重新采集。")
            pane.app.status.set("联查未验证")
        else:
            pane.brief = BriefView(pane, args, data)
            pane.app.status.set("联查使用已采集记录 · 未重跑 DRC 或写入工程")

    pane.app.start(load, done, "正在按板卡核对两版网表与铜层连接…")


class BriefView:
    def __init__(self, pane, args, bundle):
        self.pane, self.args, self.bundle = pane, args, bundle
        self.target = None
        self.diagnosis = None
        w = self.window = tk.Toplevel(pane.app.window, bg=BG)
        w.title("立创智检  ·  联查摘要")
        w.geometry(f"{min(px(914), w.winfo_screenwidth()-48)}x{min(px(686), w.winfo_screenheight()-70)}")
        w.minsize(px(560), px(455))
        w.bind("<Escape>", lambda _: w.destroy())
        s = brief.summary(bundle)
        top = tk.Frame(w, bg="#122540", padx=px(20), pady=px(14))
        top.pack(fill="x")
        label(top, "改版联查    /    网表 × 双层铜", 18, WHITE, True).pack(side="left")
        from .diagnosis_view import start
        self.explain = ttk.Button(top, text="根因排查", style="Action.TButton", width=8,
                                  command=lambda: start(self))
        self.explain.pack(side="right", padx=(px(12), 0))
        label(top, "历史复核   ·   未重跑 DRC", 12, "#C2D7FF").pack(side="right")
        footer = tk.Frame(w, bg=WHITE, padx=px(14), pady=px(10))
        footer.pack(side="bottom", fill="x")
        self.save = ttk.Button(footer, text="导出脱敏页", style="Action.TButton", command=self.export)
        self.save.pack(side="right")
        self.folder = ttk.Button(footer, text="报告目录", command=self.reveal, state="disabled")
        self.folder.pack(side="right", padx=px(6))
        self.note = label(footer, "只导出判定和计数，不带工程标识。", 12,
                          MUTED, wraplength=px(274), justify="left")
        self.note.pack(side="left")
        body = tk.Frame(w, bg=BG, padx=px(15), pady=px(10))
        body.pack(fill="both", expand=True)
        facts = tk.Frame(body, bg=BG)
        facts.pack(fill="x")
        color = {"allowed": TEAL, "blocked": RED, "not_verified": MUTED}[s["decision"]]
        drc = brief.DRC[s["before"]] + " → " + brief.DRC[s["after"]]
        cards = [("原理图变更", brief.VERDICT[s["decision"]], color),
                 ("原理图 DRC", drc, INK),
                 ("越界字段 / 差异", f"{s['outside']} / {s['fields']}", INK)]
        for col, (title, text, fg) in enumerate(cards):
            facts.columnconfigure(col, weight=1, uniform="facts")
            panel = box(facts)
            panel.master.grid(row=0, column=col, sticky="nsew", padx=px(3))
            label(panel, title, 12, MUTED).pack(anchor="w", padx=px(9), pady=(px(4), 0))
            label(panel, text, 15, fg, True).pack(anchor="w", padx=px(9), pady=(px(2), px(5)))
        label(body, brief.advice(s), 13, INK, True).pack(anchor="w", pady=px(6))
        caption = f"联查覆盖  {s['compared']} / {s['boards']} 板"
        if s["compared"]:
            caption += f"      同步分裂 {s['split']} 对    同步合并 {s['merge']} 对    变化不同 {s['different']} 对"
        label(body, caption, 14, BLUE if s["compared"] == s["boards"] else MUTED, True).pack(anchor="w")
        hint = label(body, brief.finding(s), 13, MUTED, justify="left", wraplength=px(500))
        hint.pack(fill="x", pady=px(5))
        body.bind("<Configure>", lambda e: hint.configure(wraplength=max(200, e.width-px(38))))
        label(body, "一条走线可影响多对引脚。只比变化方向，未验证整板或实物导通。", 12,
              MUTED).pack(side="bottom", anchor="w", pady=(px(6), 0))
        frame = tk.Frame(body, bg=WHITE)
        frame.pack(fill="both", expand=True)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        cols = ("板卡", "引脚对", "网表", "双层铜", "关系")
        self.table = tree = ttk.Treeview(frame, columns=cols, show="headings", height=1)
        tree.grid(row=0, column=0, sticky="nsew")
        for key, width in zip(cols, (90, 160, 75, 80, 90)):
            tree.heading(key, text=key, anchor="w")
            tree.column(key, width=px(width), minwidth=px(width))
        y = ttk.Scrollbar(frame, command=tree.yview)
        x = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        tree.tag_configure("different", foreground=RED, background="#FFF0EF")
        tree.tag_configure("unknown", foreground=MUTED)
        tree.tag_configure("matched", foreground=INK)
        self.rows = []
        self.links = []
        for g in bundle["boards"]:
            if not g["copper"] or not g["rows"]:
                msg = g.get("gap", "未见连接增减")
                self.links.append(None)
                self.rows.append((g["board"], msg, "—", "—", "未验证" if not g["copper"] else "已对照"))
            for r in g["rows"]:
                self.links.append((g["board"], r["pair"]))
                self.rows.append((g["board"], " ↔ ".join(r["pair"]), brief.CHANGE[r["schematic"]],
                                  brief.CHANGE[r["copper"]], brief.RELATION[r["relation"]]))
        bottom = tk.Frame(body, bg=BG)
        bottom.pack(side="bottom", fill="x", pady=px(4), before=frame)
        self.jump = ttk.Button(bottom, text="定位改动脚", state="disabled", command=self.locate)
        self.jump.pack(side="right")
        self.selected = label(bottom, "选择一行查看端点。", 12, INK, wraplength=px(375), justify="left")
        self.selected.pack(side="left", fill="x", expand=True)
        tree.bind("<<TreeviewSelect>>", self.select)
        self.populate(0)
        if self.rows:
            tree.selection_set("0")

    def populate(self, offset):
        end = min(offset+150, len(self.rows))
        for i in range(offset, end):
            row = self.rows[i]
            tag = {"变化不同": "different", "未验证": "unknown"}.get(row[-1], "matched")
            self.table.insert("", "end", iid=str(i), values=row, tags=(tag,))
        if end < len(self.rows):
            self.window.after(10, self.populate, end)

    def select(self, event):
        chosen = self.table.selection()
        self.jump.configure(state="disabled", text="定位改动脚")
        self.target = None
        if not chosen:
            return
        i = int(chosen[0])
        self.selected.configure(text="   /   ".join(self.rows[i]))
        sheets = self.pane.last.get("_sheets") if self.pane.last else None
        if not sheets or not self.links[i]:
            return
        board, pair = self.links[i]
        for j, row in enumerate(self.pane.visible):
            if (row.get("board") == board and row.get("area") == "netlist" and row.get("pin")
                    and row["ref"] + "." + str(row["pin"]) in pair
                    and any(lookup(sheets, row, role) for role in ("after", "before"))):
                self.target = j
                self.jump.configure(state="normal", text="定位改动脚")
                return
        self.jump.configure(text="无可定位改动脚")

    def locate(self):
        if not self.pane.app.busy and self.pane.last and self.target is not None:
            self.pane.select_row(self.target)
            self.pane.open_sheet()

    def export(self):
        if self.pane.app.busy:
            return
        self.save.configure(state="disabled")
        self.folder.configure(state="disabled")
        self.note.configure(text="正在重新核对原件和证据…")
        version = self.pane.version

        def done(text, error):
            if version != self.pane.version or not self.window.winfo_exists():
                self.pane.app.status.set("窗口或输入已变更，未生成文件")
                return
            if error or not text:
                self.pane.invalidate()
                self.pane.message.configure(text="证据已失效或无法复核，未导出。请重新采集。")
                self.pane.app.status.set("联查未验证")
                return
            try:
                self.path = brief.save(text)
            except (OSError, ValueError, RuntimeError, ReadError):
                self.note.configure(text="无法保存，请核对本机报告目录和权限。")
                self.pane.app.status.set("保存失败")
                self.save.configure(state="normal")
                return
            self.note.configure(text="已保存  " + self.path.name)
            self.folder.configure(state="normal")
            self.save.configure(state="normal")
            self.pane.app.status.set("脱敏页已在本机保存，未发送")

        self.pane.app.start(lambda: brief.revalidate(self.args, self.bundle["binding"]),
                            done, "正在复核导出证据…")

    def reveal(self):
        try:
            c.refuse_link(self.path.parent)
            require(self.path.parent.resolve(strict=True) == self.path.parent, "路径变化")
            os.startfile(str(self.path.parent))
        except (OSError, ValueError, RuntimeError, ReadError):
            self.note.configure(text="目录不可用，请核对本机报告目录。")
