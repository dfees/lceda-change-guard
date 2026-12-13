"""Schematic-only comparison; the child CLI owns all capture and policy work."""
import json
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, ttk

from .theme import (BG, BLUE, GRAY, INK, MINT, MUTED, PALE, RED, ROSE, TEAL, TEXT,
                    WHITE, badge, box, font, icon, label, px, tint)

from .environment import ROOT
from .policy import EMPTY_CATALOG, permission, Incomplete
from .native import EVIDENCE, c, evidence, fingerprint

FIELDS = ("before", "after", "ref", "old", "new")
VERDICTS = {"allowed":"通过", "blocked":"拦截", "not_verified":"未验证"}
CLASS = {"permitted":"符合许可", "derived":"同值派生显示", "outside":"越界"}
AREAS = {"component":"器件", "netlist":"网表", "bom":"原理图 BOM"}


def invoke(values):
    cmd = [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts/compare_schematic.py")]
    cmd.extend(f"--{key}={value}" for key, value in zip(FIELDS, values))
    proc = subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    report = json.loads(proc.stdout.decode("utf-8"))
    decision = report["decision"]
    if report["scope"] != "schematic_only" or report["wholeBoard"] != "not_verified" or report["writeback"] is not False:
        raise ValueError("unexpected scope")
    if proc.returncode != {"allowed":0, "blocked":1, "not_verified":2}[decision]:
        raise ValueError("inconsistent status")
    if decision != "not_verified":
        if report["permission"] != permission(*values[2:]) or report["origin"] != "native_current":
            raise ValueError("unexpected request")
        if len(report["binding"]) != 2 or len(report["drc"]) != 2:
            raise ValueError("incomplete evidence")
        tag = report["run"]
        if len(tag) != 12 or any(x not in "0123456789abcdef" for x in tag):
            raise ValueError("invalid run")
        if (report.get("pcb") != "out_of_scope" or evidence.readlocal(EVIDENCE/tag/"result.json") != report
                or len({b["sessionSha256"] for b in report["binding"]}) != 2):
            raise ValueError("missing native run")
        if decision == "allowed" and not (report["targetMatched"] is True and report["remainingSourceEquivalent"] is True
                and report["outsideRefs"] == [] and report["changes"] and all(
                    row["classification"] in ("permitted", "derived") for row in report["changes"])):
            raise ValueError("inconsistent decision")
        if decision == "allowed" and report["remainingSourceIdentical"] is not True:
            if report["sourceEncodingDifferences"] != sorted(EMPTY_CATALOG | {"pageRevision"}):
                raise ValueError("unexplained source difference")
        for role, source, binding, checks in zip(("before","after"), values, report["binding"], report["drc"]):
            folder = EVIDENCE / tag / role / "capture"
            if c.sha256(folder/"capture.json") != binding["nativeEvidenceSha256"]:
                raise ValueError("missing capture")
            native = evidence.verify_native(folder/"project.json", evidence.readlocal(folder/"project.json"), folder/"drc.json")
            if checks != [{"page":r["target"]["name"], "status":r["status"], "ruleCount":r.get("ruleGroupCount")} for r in native]:
                raise ValueError("DRC mismatch")
            if (binding["selectedPathSha256"] != fingerprint(str(Path(source).absolute()))
                    or not all(binding[key] is True for key in ("pathAndSessionMatched", "sessionClosed", "inputUnchanged"))
                    or not checks or any(row["status"] not in ("pass", "violation") for row in checks)):
                raise ValueError("evidence binding failed")
    return report


def phase(checks):
    if not checks:
        return "未验证"
    if all(row["status"] == "pass" for row in checks):
        return "通过"
    return "有违规" if any(row["status"] == "violation" for row in checks) else "未验证"


def display(value):
    if isinstance(value, (dict, list)):
        return "结构化数据 · 见本地证据"
    if value is None:
        return "—"
    return str(value).replace("\n", " ")[:90]


class PairPane:
    def __init__(self, app, tab):
        self.app = app
        self.vars = {key:tk.StringVar() for key in FIELDS}
        self.version = 0
        self.last = None
        self.tab = tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(3, weight=1)
        self.heading = head = tk.Frame(tab, bg=BG)
        head.grid(row=0, column=0, sticky="ew", pady=(px(18), px(14)))
        label(head, "原理图版本比较", 24, INK, True).pack(side="left")
        self.scope = app.scope
        label(head, "仅原理图   /   不写回工程", 13, MUTED).pack(side="right")

        self.setup = setup = tk.Frame(tab, bg=BG)
        setup.grid(row=1, column=0, sticky="ew")
        gap = px(8)
        inner = px(14)
        files = box(setup)
        files.columnconfigure(1, weight=1)
        title = tk.Frame(files, bg=WHITE)
        title.grid(row=0, column=0, columnspan=3, sticky="ew", padx=inner, pady=(px(12), px(5)))
        label(title, "01", 14, BLUE, True, "Segoe UI").pack(side="left", padx=(0,gap))
        label(title, "选择工程", 16, INK, True).pack(side="left")
        label(title, "完整 .eprj3 版本", 12, MUTED).pack(side="right")
        self.entries = {}
        self.pickers = {}
        for i, (key, caption) in enumerate((("before","改前"), ("after","改后")), 1):
            label(files, caption, 14, TEXT, True).grid(row=i, column=0, padx=(inner,px(10)))
            entry = ttk.Entry(files, textvariable=self.vars[key], font=font(14), width=10)
            entry.grid(row=i, column=1, sticky="ew", pady=px(6))
            self.entries[key] = entry
            pick = ttk.Button(files, text="选择工程…", width=10, command=lambda name=key:self.pick(name))
            pick.grid(row=i, column=2, padx=(gap,inner))
            self.pickers[key] = pick
        label(files, "同一设计的两个独立目录，保留配套图页。", 12, MUTED).grid(
            row=3, column=0, columnspan=3, sticky="w", padx=inner, pady=(px(4),px(9)))

        form = box(setup)
        form.columnconfigure(0, weight=1)
        bar = tk.Frame(form, bg=WHITE)
        bar.grid(row=0, column=0, sticky="ew", padx=inner, pady=(px(12), gap))
        label(bar, "02", 14, BLUE, True, "Segoe UI").pack(side="left", padx=(0,gap))
        label(bar, "变更许可", 16, INK, True).pack(side="left")
        label(bar, "仅允许一项改值", 12, MUTED).pack(side="right")
        fields = tk.Frame(form, bg=WHITE)
        fields.grid(row=1, column=0, sticky="ew", padx=inner)
        for i, (key, caption) in enumerate((("ref","位号"), ("old","旧值"), ("new","新值"))):
            fields.columnconfigure(i, weight=1, uniform="entry")
            pad = (0,px(10)) if i < 2 else (0,0)
            label(fields, caption, 13, MUTED).grid(row=0, column=i, sticky="w", padx=pad)
            entry = ttk.Entry(fields, textvariable=self.vars[key], font=font(15), width=5)
            entry.grid(row=1, column=i, sticky="ew", padx=pad, pady=(px(4), 0))
            self.entries[key] = entry
        action = tk.Frame(form, bg=WHITE)
        action.grid(row=2, column=0, sticky="ew", padx=inner, pady=(px(12),px(10)))
        action.columnconfigure(0, weight=1)
        self.plan = label(action, "", 13, BLUE, True, justify="left", wraplength=px(220))
        self.plan.grid(row=0, column=0, sticky="ew", padx=(0,gap))
        self.compare = ttk.Button(action, text="开始只读比较", style="Action.TButton", command=self.submit)
        self.compare.grid(row=0, column=1)
        self.compare.bind("<Return>", lambda e: (self.compare.invoke(), "break")[1])
        action.bind("<Configure>", lambda e: self.plan.configure(
            wraplength=max(px(126), e.width-self.compare.winfo_reqwidth()-gap-px(4))))

        stats = tk.Frame(tab, bg=BG)
        stats.grid(row=2, column=0, sticky="ew", pady=px(14))
        stats.columnconfigure(0, weight=3, uniform="stats")
        stats.columnconfigure(1, weight=2, uniform="stats")
        decision = box(stats)
        decision.master.grid(row=0, column=0, sticky="nsew", padx=(0, gap))
        decision.columnconfigure(0, weight=1)
        line = tk.Frame(decision, bg=WHITE)
        line.grid(row=0, column=0, sticky="ew", padx=inner, pady=(gap,px(4)))
        label(line, "变更许可判定", 15, INK, True).pack(side="left")
        self.verdict = badge(line, "未验证")
        self.verdict.master.master.pack(side="left", padx=px(10))
        self.message = label(decision, "", 13, TEXT, justify="left", wraplength=px(240))
        self.message.grid(row=1, column=0, sticky="ew", padx=inner, pady=(0, px(10)))
        decision.bind("<Configure>", lambda e: self.message.configure(wraplength=max(px(130),e.width-2*inner-4)))
        checks = box(stats)
        checks.master.grid(row=0, column=1, sticky="nsew", padx=(gap, 0))
        label(checks, "原生 DRC", 15, INK, True).pack(anchor="w", padx=inner, pady=(px(11),px(7)))
        self.drc = label(checks, "", 14, MUTED, True, justify="left")
        self.drc.pack(anchor="w", padx=inner, pady=(0,px(10)))

        results = box(tab)
        results.master.grid(row=3, column=0, sticky="nsew", pady=(0,px(14)))
        results.rowconfigure(2, weight=1)
        results.columnconfigure(0, weight=1)
        table_head = tk.Frame(results, bg=WHITE)
        table_head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=inner, pady=(px(11),px(12)))
        label(table_head, "差异明细", 16, INK, True).pack(side="left")
        self.count = label(table_head, "", 13, MUTED, True)
        self.count.pack(side="right")
        self.progress = ttk.Progressbar(results, mode="indeterminate")
        self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", padx=inner)
        self.progress.grid_remove()
        columns = ("ref", "field", "before", "after", "verdict")
        self.table = ttk.Treeview(results, show="headings", columns=columns, height=3,
                                  selectmode="browse", takefocus=True)
        for key, caption, width in zip(columns, ("位号 / 对象", "证据字段", "改前", "改后", "判定"),
                                        (88, 140, 80, 80, 104)):
            self.table.heading(key, text=caption, anchor="w")
            self.table.column(key, width=px(width), minwidth=px(width), anchor="w")
        for name, color, fill in (("outside",RED,ROSE), ("derived",MUTED,BG), ("permitted",TEAL,MINT)):
            self.table.tag_configure(name, foreground=color, background=fill)
        self.table.grid(row=2, column=0, sticky="nsew", padx=(inner,inner), pady=(0,px(10)))
        ybar = ttk.Scrollbar(results, command=self.table.yview, takefocus=False)
        ybar.grid(row=2, column=1, sticky="ns", padx=(0,px(3)))
        scroll = ttk.Scrollbar(results, orient="horizontal", command=self.table.xview, takefocus=False)
        scroll.grid(row=3, column=0, padx=(inner,0), pady=(0,px(6)), sticky="ew")
        def overflow(widget, first, last):
            widget.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                widget.grid_remove()
            elif not widget.winfo_manager():
                widget.grid()

        self.table.configure(yscrollcommand=lambda a,b:overflow(ybar,a,b),
                             xscrollcommand=lambda a,b:overflow(scroll,a,b))
        self.empty = tk.Frame(self.table, bg=WHITE)
        icon(self.empty, "split", "#91A7C6", WHITE, px(32)).pack()
        self.empty_text = label(self.empty, "", 13, MUTED)
        self.empty_text.pack(pady=(px(4),0))
        self.narrow = None

        def layout(event):
            narrow = event.width < px(890)
            if narrow == self.narrow:
                return
            self.narrow = narrow
            tab.configure(padx=px(14 if narrow else 28))
            setup.columnconfigure(0, weight=1, uniform="cards")
            setup.columnconfigure(1, weight=0 if narrow else 1, uniform="" if narrow else "cards")
            files.master.grid(row=0, column=0, sticky="nsew", padx=(0, 0 if narrow else gap))
            form.master.grid(row=int(narrow), column=int(not narrow), sticky="nsew",
                             padx=(0 if narrow else gap,0), pady=(px(12) if narrow else 0,0))

        tab.bind("<Configure>", layout, add="+")
        for var in self.vars.values():
            var.trace_add("write", self.invalidate)
        self.invalidate()

    def placeholder(self, text):
        self.empty_text.configure(text=text)
        self.empty.place(relx=.5, rely=.5, y=px(15), anchor="center")

    def pick(self, key):
        selected = filedialog.askopenfilename(parent=self.app.window, title="选择完整工程中的 .eprj3",
                    filetypes=[("嘉立创 EDA 专业版", "*.eprj3")])
        if selected:
            self.vars[key].set(selected)
            self.entries[key].xview_moveto(1)

    def inputs(self):
        return tuple(self.vars[key].get().strip() for key in FIELDS)

    def invalidate(self, *_):
        self.version += 1
        self.last = None
        self.table.delete(*self.table.get_children())
        if hasattr(self.app, "fit"):
            self.app.window.after_idle(self.app.fit)
        tint(self.verdict, "未验证", MUTED, GRAY)
        self.count.configure(text="尚无本次结果", fg=MUTED)
        self.placeholder("运行比较后，在此查看器件、网表与 BOM 差异")
        self.drc.configure(text="改前未运行   ·   改后未运行", fg=MUTED)
        self.message.configure(text="请选择同一工程的两个完整版本，填写单条许可。")
        self.app.status.set("等待比较" if not self.app.busy else "输入已变更，旧任务结果将丢弃")
        problem = getattr(self.app, "environment_error", None)
        if problem:
            self.message.configure(text=problem)
            self.app.status.set("未验证 · 缺少离线依赖")
        before, after, ref, old, new = self.inputs()
        try:
            rule = permission(ref, old, new)
            self.plan.configure(text=f"只允许 {rule['ref']}　{old} → {new}\n其余器件与网络保持原样", fg=BLUE)
        except Incomplete as err:
            self.plan.configure(text=str(err) if ref and old and new else "填写位号和两个值，预览许可", fg=MUTED)
            return
        if before and after and not problem:
            if Path(before) == Path(after):
                self.message.configure(text="改前和改后指向同一文件。请选择两个不同的完整工程。")
            else:
                self.message.configure(text="准备就绪。比较将在两个独立副本中运行。")

    def submit(self):
        if self.app.busy or self.app.environment_error:
            return
        self.invalidate()
        values = self.inputs()
        version = self.version
        try:
            permission(*values[2:])
            if not all(values[:2]) or Path(values[0]) == Path(values[1]):
                raise Incomplete("请分别选择两个不同的完整工程。")
        except Incomplete as err:
            self.message.configure(text=str(err))
            self.app.status.set("未验证")
            return
        self.progress.grid()
        self.progress.start(18)
        self.message.configure(text="正在逐个打开隔离副本，读取器件、网表、BOM 并运行原理图 DRC…")
        tint(self.verdict, "比较中", BLUE, PALE)
        self.placeholder("正在读取两份隔离副本…")
        self.drc.configure(text="等待本次检查")

        def done(report, error):
            self.progress.stop()
            self.progress.grid_remove()
            if self.version != version:
                self.app.status.set("旧任务结果已丢弃，请重新比较")
                return
            if error or not report:
                self.invalidate()
                self.message.configure(text="无法核验子进程结果，请检查输入与本机 EDA 环境。")
                self.app.status.set("未验证")
                return
            try:
                self.show(report)
            except (TypeError, KeyError, ValueError, tk.TclError):
                self.invalidate()
                self.message.configure(text="结果不完整，无法验证。")
                self.app.status.set("未验证")

        self.app.start(lambda: invoke(values), done, "本次原生采集进行中 · 不写回工程")

    def show(self, report):
        self.last = report
        decision = report["decision"]
        verdict = VERDICTS[decision]
        color = {"allowed":TEAL, "blocked":RED, "not_verified":MUTED}[decision]
        tint(self.verdict, verdict, color, {"allowed":MINT, "blocked":ROSE, "not_verified":GRAY}[decision])
        checks = report.get("drc")
        if checks:
            old, new = map(phase, checks)
            color = RED if "有违规" in (old,new) else TEAL if old == new == "通过" else MUTED
            self.drc.configure(text=f"改前{old}   ·   改后{new}", fg=color)
        else:
            self.drc.configure(text="未验证", fg=MUTED)
        self.message.configure(text=report["reason"])
        changes = sorted(report.get("changes", []), key=lambda row: row["classification"] != "outside")
        if changes:
            self.empty.place_forget()
            outside = sum(row["classification"] == "outside" for row in changes)
            self.count.configure(text=f"{len(changes)} 条字段差异    ·    {outside} 条越界", fg=RED if outside else MUTED)
        else:
            self.count.configure(text="无可列出的字段差异", fg=MUTED)
            self.placeholder("请查看上方核验说明")
        for row in changes:
            group = row["classification"]
            field = {"Value":"数值", "value":"数值", "Comment":"注释",
                     "connections":"连接", "footprint":"封装"}.get(row["field"], row["field"])
            self.table.insert("", "end", values=(row["ref"], f"{AREAS[row['area']]} · {field}",
                              display(row["before"]), display(row["after"]), CLASS[group]), tags=(group,))
        self.app.window.after_idle(self.app.fit)
        self.app.viewport.yview_moveto(1)
        self.app.status.set(f"仅原理图 · {verdict}    |    本地记录 {report['run']}")
