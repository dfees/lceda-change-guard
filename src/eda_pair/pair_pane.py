"""Schematic-only comparison; the child CLI owns all capture and policy work."""
import json
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, ttk

from .theme import BG, INK, LINE, MUTED, RED, TEAL, WHITE, box, font, label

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
        head = tk.Frame(tab, bg=BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 9))
        label(head, "仅原理图", 21, INK, True).pack(side="left")
        label(head, "PCB 不在本次范围  /  整板未验证", 14, RED, True).pack(side="right")
        section = box(tab)
        section.grid(row=1, column=0, sticky="ew")
        section.columnconfigure(1, weight=1)
        self.entries = {}
        for i, (key, title) in enumerate((("before","改前工程"), ("after","改后工程"))):
            label(section, title, 14, MUTED).grid(row=i, column=0, padx=(14, 10), pady=(9, 0))
            field = ttk.Entry(section, textvariable=self.vars[key], font=font(14))
            field.grid(row=i, column=1, sticky="ew", pady=(9, 0), ipady=3)
            self.entries[key] = field
            ttk.Button(section, text="选择工程…", command=lambda name=key:self.pick(name)).grid(
                row=i, column=2, padx=(8, 14), pady=(9, 0))
        form = tk.Frame(section, bg=WHITE)
        form.grid(row=2, column=0, columnspan=3, sticky="ew", padx=14, pady=(12, 8))
        for i, (key, title) in enumerate((("ref","位号"), ("old","旧值"), ("new","新值"))):
            label(form, title, 14, MUTED).grid(row=0, column=i*2, padx=(0, 7))
            entry = ttk.Entry(form, textvariable=self.vars[key], font=font(15), width=7)
            entry.grid(row=0, column=i*2+1, sticky="ew", ipady=4, padx=(0, 9))
            form.columnconfigure(i*2+1, weight=1)
            self.entries[key] = entry
        self.compare = ttk.Button(form, text="开始只读比较", style="Action.TButton", command=self.submit)
        self.compare.grid(row=0, column=6)
        self.compare.bind("<Return>", lambda event: self.submit())
        self.plan = label(section, "", 13, TEAL, True, justify="left")
        self.plan.grid(row=3, column=0, columnspan=3, padx=14, pady=(0, 11), sticky="ew")
        section.bind("<Configure>", lambda event: self.plan.configure(wraplength=max(200, event.width-34)))

        stats = tk.Frame(tab, bg=BG)
        stats.grid(row=2, column=0, sticky="ew", pady=10)
        stats.columnconfigure((0, 1), weight=1, uniform="cards")
        self.verdict = label(box(stats), "", 17, INK, True)
        self.drc = label(box(stats), "", 14, MUTED, True)
        for index, widget in enumerate((self.verdict, self.drc)):
            card = widget.master
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 5) if not index else (5, 0))
            label(card, ("原理图变更许可", "本次原理图 DRC")[index], 13, MUTED).pack(anchor="w", padx=12, pady=(8, 2))
            widget.pack(anchor="w", padx=12, pady=(0, 9))

        results = box(tab)
        results.grid(row=3, column=0, sticky="nsew")
        results.rowconfigure(1, weight=1)
        results.columnconfigure(0, weight=1)
        self.message = label(results, "", 14, INK, True, justify="left")
        self.message.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=9)
        results.bind("<Configure>", lambda event: self.message.configure(wraplength=max(220, event.width-30)))
        columns = ("ref", "field", "before", "after", "verdict")
        self.table = ttk.Treeview(results, show="headings", columns=columns, height=5, selectmode="browse")
        for key, title, width in zip(columns, ("位号 / 对象", "证据字段", "改前", "改后", "判定"), (90, 160, 92, 92, 106)):
            self.table.heading(key, text=title, anchor="w")
            self.table.column(key, width=width, minwidth=65, anchor="w")
        for name, color in (("outside",RED), ("derived",MUTED), ("permitted",TEAL)):
            self.table.tag_configure(name, foreground=color)
        self.table.grid(row=1, column=0, sticky="nsew")
        bar = ttk.Scrollbar(results, command=self.table.yview)
        bar.grid(row=1,column=1,sticky="ns")
        scroll = ttk.Scrollbar(results, orient="horizontal", command=self.table.xview)
        scroll.grid(row=2,column=0,sticky="ew")
        self.table.configure(yscrollcommand=bar.set, xscrollcommand=scroll.set)
        self.progress = ttk.Progressbar(tab, mode="indeterminate")
        self.progress.grid(row=4, column=0, sticky="ew", pady=(7, 0))
        self.progress.grid_remove()
        for var in self.vars.values():
            var.trace_add("write", self.invalidate)
        self.invalidate()

    def pick(self, key):
        selected = filedialog.askopenfilename(parent=self.app.window, title="选择完整工程中的 .eprj3",
                    filetypes=[("嘉立创 EDA 专业版", "*.eprj3")])
        if selected:
            self.vars[key].set(selected)

    def inputs(self):
        return tuple(self.vars[key].get().strip() for key in FIELDS)

    def invalidate(self, *_):
        self.version += 1
        self.last = None
        self.table.delete(*self.table.get_children())
        self.verdict.configure(text="未验证", fg=MUTED)
        self.drc.configure(text="改前未运行   ·   改后未运行", fg=MUTED)
        self.message.configure(text="请选择同一工程的两个完整版本，填写单条许可。")
        self.app.status.set("输入已变更，等待比较" if not self.app.busy else "输入已变更，旧任务完成后将丢弃结果")
        problem = getattr(self.app, "environment_error", None)
        if problem:
            self.message.configure(text=problem)
            self.app.status.set("未验证 · 缺少离线依赖")
        before, after, ref, old, new = self.inputs()
        try:
            rule = permission(ref, old, new)
            self.plan.configure(text=f"只允许 {rule['ref']}   {old} → {new}    ·    其余器件与网络保持原样", fg=TEAL)
        except Incomplete as err:
            self.plan.configure(text=str(err), fg=MUTED)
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
        self.verdict.configure(text="比较中")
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
        self.verdict.configure(text=verdict, fg=color)
        checks = report.get("drc")
        if checks:
            old, new = map(phase, checks)
            self.drc.configure(text=f"改前{old}   ·   改后{new}", fg=RED if "有违规" in (old, new) else TEAL)
        else:
            self.drc.configure(text="未验证", fg=MUTED)
        self.message.configure(text=report["reason"])
        changes = sorted(report.get("changes", []), key=lambda row: row["classification"] != "outside")
        for row in changes:
            group = row["classification"]
            self.table.insert("", "end", values=(row["ref"], f"{AREAS[row['area']]} · {row['field']}",
                              display(row["before"]), display(row["after"]), CLASS[group]), tags=(group,))
        self.app.status.set(f"仅原理图 · {verdict}    |    本地记录 {report['run']}")
