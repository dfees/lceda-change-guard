"""Schematic-only comparison; the child CLI owns all capture and policy work."""
import json
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, simpledialog, ttk
from .check_view import CheckView
from .studio import DifferenceStrip
from .brief_view import open_brief
from .repair_view import RepairView
from .circuit_view import CircuitView
from .dossier import build
from .recheck import restore

from .theme import (BG, BLUE, GRAY, INK, MINT, MUTED, PALE, RED, ROSE, TEAL, TEXT,
                    WHITE, badge, box, font, icon, label, px, tint)

from .environment import ROOT
from .inspector import overview
from .priorities import priorities
from .locator import locate, lookup
from .sheet_view import SheetView
from .policy import EMPTY_CATALOG, permission, Incomplete
from .native import EVIDENCE, c, evidence, fingerprint

FIELDS = ("before", "after", "ref", "old", "new", "board")
VERDICTS = {"allowed":"通过", "blocked":"拦截", "not_verified":"未验证"}
CLASS = {"observed":"已观测", "permitted":"符合许可", "derived":"同值派生显示", "outside":"越界"}
AREAS = {"component":"器件", "netlist":"网表", "bom":"原理图 BOM"}


def invoke(values, placement=False):
    cmd = [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts/compare_schematic.py")]
    cmd.extend(f"--{key}={value}" for key, value in zip(FIELDS, values))
    if placement:
        cmd.append("--locate-pcb")
    proc = subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    report = json.loads(proc.stdout.decode("utf-8"))
    decision = report["decision"]
    if report["scope"] != "schematic_only" or report["wholeBoard"] != "not_verified" or report["writeback"] is not False:
        raise ValueError("unexpected scope")
    if proc.returncode != {"allowed":0, "blocked":1, "not_verified":2}[decision]:
        raise ValueError("inconsistent status")
    if decision != "not_verified" or report.get("origin") == "native_current":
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
            if not report.get("strictProof") and report["sourceEncodingDifferences"] != sorted(EMPTY_CATALOG | {"pageRevision"}):
                raise ValueError("unexplained source difference")
        verified = []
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
            verified.append(evidence.readlocal(folder/"project.json"))
        if decision == "allowed" and report.get("strictProof"):
            from .native import local_project, native_files
            from .review import review
            paths = [local_project(p) for p in values[:2]]
            files = [native_files(p) for p in paths]
            if [fingerprint(f) for f in files] != [b["manifestSha256"] for b in report["binding"]]:
                raise ValueError("inputs changed")
            expected = review(*verified, paths, files, report["permission"])
            if expected["decision"] != "allowed" or any(
                    fingerprint(report.get(k)) != fingerprint(v) for k,v in expected.items()):
                raise ValueError("could not reproduce permission proof")
    if report.get("changes") and report.get("origin") == "native_current":
        try:
            report["_sheets"] = locate(report, EVIDENCE)
        except (OSError, RuntimeError, TypeError, ValueError, IndexError, KeyError, AttributeError):
            # A missing drawing must not erase the decision or produce an estimated position.
            report["_sheets"] = {}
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
    if value == "":
        return "（空）"
    return str(value).replace("\n", " ")[:90]


class PairPane:
    def __init__(self, app, tab):
        self.app = app
        self.vars = {key:tk.StringVar() for key in FIELDS}
        self.repair_view = None
        self.version = 0
        self.last = None
        self.detail = self.viewer = None
        self.visible = []
        self.supplement = None
        self.map_view = None
        self.circuit = None
        self.tab = tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(3, weight=1)
        self.heading = head = tk.Frame(tab, bg=BG)
        head.grid(row=0, column=0, sticky="ew", pady=(px(18), px(14)))
        titlebar = tk.Frame(head, bg=BG)
        titlebar.pack(side="top", fill="x")
        label(titlebar, "原理图版本比较", 22, INK, True).pack(side="left")
        self.tools = head = tk.Frame(titlebar, bg=BG)
        head.pack(side="right")
        self.assist = ttk.Button(head, text="智能规划", command=self.open_agent, state="disabled")
        self.assist.pack(side="right", padx=(px(8), 0))
        self.scope = app.scope
        self.reuse = ttk.Button(head, text="复用取证…", command=self.replay)
        self.reuse.pack(side="right")
        self.checklist = ttk.Button(head, text="验收工作台", command=self.open_checklist, state="disabled")
        self.checklist.pack(side="right", padx=px(8))

        self.pcb_button = ttk.Button(head,text="PCB 对照",command=self.open_pcb,state="disabled")
        self.pcb_button.pack(side="right")
        for tool in (self.assist, self.reuse, self.checklist, self.pcb_button):
            tool.configure(style="Toolbar.TButton")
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
        self.placement = tk.BooleanVar(files,value=False)
        self.pcb_switch = ttk.Checkbutton(files, variable=self.placement,
            style="Scope.TCheckbutton", takefocus=True, cursor="hand2",
            text="同时读取 PCB 器件、焊盘和铜层几何")
        self.pcb_switch.grid(row=3,column=0,columnspan=3,sticky="w",padx=inner,pady=(px(4),px(9)))

        form = box(setup)
        form.columnconfigure(0, weight=1)
        bar = tk.Frame(form, bg=WHITE)
        bar.grid(row=0, column=0, sticky="ew", padx=inner, pady=(px(12), gap))
        label(bar, "02", 14, BLUE, True, "Segoe UI").pack(side="left", padx=(0,gap))
        label(bar, "变更许可", 16, INK, True).pack(side="left")
        self.entries["board"] = ttk.Entry(bar, textvariable=self.vars["board"], font=font(13), width=17)
        self.entries["board"].pack(side="right")
        label(bar, "板名（多板填）", 12, MUTED).pack(side="right", padx=px(6))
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
        self.brief = None
        self.brief_button = ttk.Button(line, text="联查摘要", width=8, state="disabled",
                                       command=lambda: open_brief(self))
        self.brief_button.pack(side="right")
        self.verdict = badge(line, "未验证")
        self.verdict.master.master.pack(side="left", padx=px(10))
        self.message = label(decision, "", 13, TEXT, justify="left", wraplength=px(240))
        self.message.grid(row=1, column=0, sticky="ew", padx=inner, pady=(0, px(10)))
        decision.bind("<Configure>", lambda e: self.message.configure(wraplength=max(px(130),e.width-2*inner-4)))
        checks = box(stats)
        checks.master.grid(row=0, column=1, sticky="nsew", padx=(gap, 0))
        checks_title = tk.Frame(checks, bg=WHITE)
        checks_title.pack(fill="x", padx=inner, pady=(px(9),px(4)))
        self.drc_title = label(checks_title, "原生 DRC", 15, INK, True)
        self.drc_title.pack(side="left")
        self.origin = badge(checks_title, "未运行")
        self.origin.master.master.pack(side="right")
        self.drc = label(checks, "", 14, MUTED, True, justify="left")
        self.drc.pack(anchor="w", padx=inner, pady=(0,px(10)))
        checks.bind("<Configure>", lambda e: self.drc.configure(wraplength=max(px(120), e.width-2*inner-4)))

        results = box(tab)
        results.master.grid(row=3, column=0, sticky="nsew", pady=(0,px(14)))
        results.rowconfigure(2, weight=1)
        results.columnconfigure(0, weight=1)
        table_head = tk.Frame(results, bg=WHITE)
        table_head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=inner, pady=(px(11),px(12)))
        label(table_head, "差异明细", 16, INK, True).pack(side="left")
        row_actions = tk.Frame(table_head, bg=WHITE)
        row_actions.pack(side="left", padx=px(8))
        self.inspect = ttk.Button(row_actions, text="影响与依据", command=self.open_detail, state="disabled", takefocus=True)
        self.inspect.pack(side="left", padx=(0, px(8)))
        self.locate = ttk.Button(row_actions, text="原图定位", command=self.open_sheet, state="disabled", takefocus=True)
        self.locate.pack(side="left")
        self.analyze = ttk.Button(row_actions, text="电路复核",command=self.open_circuit,state="disabled")
        self.analyze.pack(side="left",padx=px(8))
        self.repair = ttk.Button(row_actions, text="修复复验",command=self.open_repair,state="disabled")
        self.repair.pack(side="left")
        self.count = label(table_head, "", 13, MUTED, True)
        self.count.pack(side="right")
        self.progress = ttk.Progressbar(results, mode="indeterminate")
        self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", padx=inner)
        self.progress.grid_remove()
        columns = ("board", "ref", "field", "before", "after", "verdict")
        self.table = ttk.Treeview(results, show="headings", columns=columns, height=3,
                                  selectmode="browse", takefocus=True)
        for key, caption, width in zip(columns, ("板卡 / 图页", "位号 / 脚", "证据字段", "改前", "改后", "判定"),
                                        (175, 95, 155, 110, 110, 88)):
            self.table.heading(key, text=caption, anchor="w")
            self.table.column(key, width=px(width), minwidth=px(width), anchor="w")
        for name, color, fill in (("outside",RED,ROSE), ("derived",MUTED,BG), ("permitted",TEAL,MINT)):
            self.table.tag_configure(name, foreground=color, background=fill)
        self.table.tag_configure("observed", foreground=TEXT, background=WHITE)
        self.table.bind("<Return>", self.open_sheet)
        self.table.bind("<Double-1>", self.open_sheet)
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
        self.focus_strip = DifferenceStrip(results, self.table, self.select_row)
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
            self.drc_title.configure(text="DRC" if narrow else "原生 DRC")
            for container in (head, row_actions):
                container.pack_forget()
                if narrow:
                    container.pack(side="bottom", anchor="w", pady=(px(7), 0),
                                   before=container.master.winfo_children()[0])
                else:
                    container.pack(side="right" if container is head else "left", padx=px(6))
            tab.configure(padx=px(14 if narrow else 28))
            setup.columnconfigure(0, weight=1, uniform="cards")
            setup.columnconfigure(1, weight=0 if narrow else 1, uniform="" if narrow else "cards")
            files.master.grid(row=0, column=0, sticky="nsew", padx=(0, 0 if narrow else gap))
            form.master.grid(row=int(narrow), column=int(not narrow), sticky="nsew",
                             padx=(0 if narrow else gap,0), pady=(px(12) if narrow else 0,0))

        tab.bind("<Configure>", layout, add="+")
        for var in self.vars.values():
            var.trace_add("write", self.invalidate)
        self.placement.trace_add("write", self.invalidate)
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

    def select_row(self, index):
        node = self.table.get_children()[index]
        self.table.selection_set(node)
        self.table.focus(node)
        self.table.see(node)

    def open_sheet(self, event=None):
        if not self.last or not self.visible:
            return
        sheets = self.last.get("_sheets")
        if not sheets:
            self.open_detail()
            return
        if event is not None and getattr(event,"num",None)==1:
            node = self.table.identify_row(event.y)
            if not node:
                return
            self.table.selection_set(node)
        selection = self.table.selection()
        index = self.table.index(selection[0]) if selection else 0
        self.select_row(index)
        if self.viewer is None or not self.viewer.window.winfo_exists():
            self.viewer = SheetView(self.app.window, self.visible, sheets, self.select_row)
        self.viewer.go(index)
        self.viewer.window.lift()

    def open_detail(self, event=None):
        if not self.last:
            return
        if self.detail is not None and self.detail.winfo_exists():
            self.detail.destroy()
        w = self.detail = tk.Toplevel(self.app.window)
        w.title("影响与依据 · 仅原理图")
        w.transient(self.app.window)
        w.geometry(f"{min(px(750),w.winfo_screenwidth()-60)}x{min(px(540),w.winfo_screenheight()-90)}")
        w.bind("<Escape>", lambda event: w.destroy())
        bar = ttk.Scrollbar(w)
        bar.pack(side="right", fill="y")
        view = tk.Text(w, font=font(14), wrap="word", padx=px(20), pady=px(15), bg=WHITE, fg=INK,
                       spacing3=px(6), bd=0, yscrollcommand=bar.set)
        bar.configure(command=view.yview)
        view.pack(fill="both", expand=True)
        selection = self.table.selection()
        if selection:
            view.insert("end", "  ·  ".join(self.table.item(selection[0],"values")) + "\n\n")
        hints = priorities(self.last)
        if hints:
            view.insert("end", "优先复查    /    仅作提示，不更改许可判定\n")
            view.tag_configure("hint",foreground=BLUE,underline=True)
            can_locate = self.last.get("_sheets") and self.visible
            if can_locate:
                view.insert("end", "点击下列提示可定位原图。\n")
            def jump(row):
                self.select_row(self.visible.index(row))
                self.open_sheet()
            for i,(_,row,summary) in enumerate(hints):
                text = f"{row.get('board') or '—'}  ·  {row['ref']}    {summary}"
                if can_locate and row in self.visible:
                    key = f"jump{i}"
                    view.insert("end", text, ("hint",key))
                    view.tag_bind(key, "<Button-1>", lambda e,r=row:jump(r))
                    view.tag_bind(key, "<Enter>", lambda e:view.configure(cursor="hand2"))
                    view.tag_bind(key, "<Leave>", lambda e:view.configure(cursor=""))
                else:
                    view.insert("end", text)
                view.insert("end", "\n")
            view.insert("end", "\n")
        view.insert("end", overview(self.last))
        view.configure(state="disabled")
        view.focus_set()

    def open_repair(self):
        if self.app.busy or not self.last or self.last["decision"] != "blocked":
            return
        if self.repair_view and self.repair_view.window.winfo_exists():
            self.repair_view.window.lift()
            return
        self.repair_view = RepairView(self)

    def open_pcb(self):
        from .board_view import load_pair
        from .pcb_focus import PcbFocus
        if self.app.busy or not self.last:
            return
        if self.map_view and self.map_view.window.winfo_exists():
            self.map_view.window.lift()
            return
        version = self.version
        args = (self.last["run"],*self.inputs()[:2],self.last["permission"])

        def done(data,error):
            if version != self.version:
                self.app.status.set("输入已变更，丢弃旧定位。")
                return
            if error or not data:
                self.invalidate()
                self.message.configure(text="无法核对原输入和取证记录，请重新采集。")
                return
            self.map_view = PcbFocus(self.app.window,*data)
            self.app.status.set("PCB 记录复核 · 未重新运行 DRC · 未写入")

        self.app.start(lambda:load_pair(*args),done,"正在复核 PCB 记录…")

    def open_circuit(self):
        if self.app.busy or not self.last:
            return
        if self.circuit and self.circuit.window.winfo_exists():
            self.circuit.window.lift()
            return
        version = self.version
        tag,rule = self.last["run"],self.last["permission"]
        src = self.inputs()[:2]
        def done(bundle,error):
            if version != self.version:
                self.app.status.set("输入已变更，丢弃旧复核。")
                return
            if error or not bundle:
                self.invalidate()
                self.message.configure(text="原件或证据不全，无法生成电路复核。")
                return
            self.circuit=CircuitView(self,bundle)
            self.app.status.set("已复核历史记录 · 未重新运行 DRC")
        self.app.start(lambda: build(tag,*src,rule),done,"正在核对原理图和可用的 PCB 证据…")

    def open_agent(self):
        if self.app.busy or not self.last:
            return
        self.open_checklist()
        self.supplement.open_agent()

    def open_checklist(self):
        if self.app.busy or not self.last:
            return
        if not self.supplement or not self.supplement.window.winfo_exists():
            self.supplement = CheckView(self)
        self.supplement.window.lift()

    def replay(self):
        if self.app.busy:
            return
        tag = simpledialog.askstring("复用取证", "本机记录号（12 位）\n须使用原工程路径与相同许可。不会重跑 EDA。",
                                     initialvalue=(self.last or {}).get("run",""), parent=self.app.window)
        if tag is not None:
            self.submit(saved=tag.strip())

    def inputs(self):
        return tuple(self.vars[key].get().strip() for key in FIELDS)

    def invalidate(self, *_):
        if self.repair_view and self.repair_view.window.winfo_exists():
            self.repair_view.window.destroy()
        self.repair_view = None
        self.pcb_button.configure(state="disabled")
        if self.map_view and self.map_view.window.winfo_exists():
            self.map_view.window.destroy()
        self.map_view = None
        self.repair.configure(state="disabled")
        if self.circuit and self.circuit.window.winfo_exists():
            self.circuit.window.destroy()
        self.circuit = None
        self.analyze.configure(state="disabled")
        if self.supplement and self.supplement.window.winfo_exists():
            self.supplement.window.destroy()
        self.supplement = None
        self.checklist.configure(state="disabled")
        self.assist.configure(state="disabled")
        self.brief_button.configure(state="disabled")
        if self.brief and self.brief.window.winfo_exists():
            self.brief.window.destroy()
        self.brief = None
        if self.detail is not None and self.detail.winfo_exists():
            self.detail.destroy()
        if self.viewer is not None and self.viewer.window.winfo_exists():
            self.viewer.window.destroy()
        self.detail = self.viewer = None
        self.visible = []
        self.locate.configure(state="disabled")
        self.inspect.configure(state="disabled")
        self.version += 1
        self.last = None
        self.focus_strip.grid_remove()
        self.table.delete(*self.table.get_children())
        if hasattr(self.app, "fit"):
            self.app.window.after_idle(self.app.fit)
        tint(self.verdict, "未验证", MUTED, GRAY)
        tint(self.origin, "未运行", MUTED, GRAY)
        self.count.configure(text="尚无本次结果", fg=MUTED)
        self.placeholder("运行比较后，在此查看器件、网表与 BOM 差异")
        self.drc.configure(text="改前未运行   ·   改后未运行", fg=MUTED)
        self.message.configure(text="请选择同一工程的两个完整版本，填写单条许可。")
        self.app.status.set("等待比较" if not self.app.busy else "输入已变更，旧任务结果将丢弃")
        problem = getattr(self.app, "environment_error", None)
        if problem:
            self.message.configure(text=problem)
            self.app.status.set("未验证 · 缺少离线依赖")
        before, after, ref, old, new, board = self.inputs()
        try:
            rule = permission(ref, old, new, board)
            self.plan.configure(text=(f"{board} · " if board else "") + f"只允许 {rule['ref']}　{old} → {new}\n其余器件与网络保持原样", fg=BLUE)
        except Incomplete as err:
            self.plan.configure(text=str(err) if ref and old and new else "填写位号和两个值，预览许可", fg=MUTED)
            return
        if before and after and not problem:
            if Path(before) == Path(after):
                self.message.configure(text="改前和改后指向同一文件。请选择两个不同的完整工程。")
            else:
                self.message.configure(text="准备就绪。比较将在两个独立副本中运行。")

    def submit(self, *, saved=None):
        if self.app.busy or (saved is None and self.app.environment_error):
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
        tint(self.origin, "历史核对" if saved is not None else "采集中", BLUE, PALE)
        self.drc.configure(text="等待本次检查")

        def done(report, error):
            self.progress.stop()
            self.progress.grid_remove()
            if self.version != version:
                self.app.status.set("旧任务结果已丢弃，请重新比较")
                return
            if error or not report:
                self.invalidate()
                reason="无法核验子进程结果，请检查输入与本机 EDA 环境。"
                if saved is not None:
                    reason=str(error) if isinstance(error, Incomplete) else "历史记录缺失或校验失败。请重新采集。"
                self.message.configure(text=reason)
                self.app.status.set("未验证")
                return
            try:
                self.show(report)
            except (TypeError, KeyError, ValueError, tk.TclError):
                self.invalidate()
                self.message.configure(text="结果不完整，无法验证。")
                self.app.status.set("未验证")

        if saved is None:
            placement = self.placement.get()
            self.app.start(lambda: invoke(values, True) if placement else invoke(values), done, "本次原生采集进行中 · 不写回工程")
        else:
            self.message.configure(text="正在比对原件哈希并重新计算历史判定。")
            self.placeholder("正在校验本机取证记录…")
            self.drc.configure(text="未重跑 · 正在核对历史记录")
            self.app.start(lambda: restore(saved,*values[:2],permission(*values[2:]),drawing=True)[0],
                           done,"历史复核 · 未启动 EDA")

    def show(self, report):
        self.last = report
        historical = report.get("origin") == "native_replay"
        if report.get("origin") in ("native_current","native_replay") and report.get("permission"):
            self.checklist.configure(state="normal")
            self.assist.configure(state="normal")
            self.brief_button.configure(state="normal")
            self.pcb_button.configure(state="normal")
            if report["decision"]=="blocked" and not report.get("reviewGaps"):
                self.repair.configure(state="normal")
            if report.get("changes") and not report.get("reviewGaps"):
                self.analyze.configure(state="normal")
        self.inspect.configure(state="normal")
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
        if historical:
            tint(self.origin, "历史 · 未重跑", MUTED, GRAY)
        elif report.get("origin") == "native_current" and checks:
            tint(self.origin, "本次采集", BLUE, PALE)
        else:
            tint(self.origin, "未验证", MUTED, GRAY)
        self.message.configure(text=report["reason"])
        changes = sorted(report.get("changes", []), key=lambda row: row["classification"] != "outside")
        self.visible = changes
        self.locate.configure(state="normal" if changes and report.get("_sheets") else "disabled")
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
                     "connections":"连接", "footprint":"封装", "name":"名称"}.get(row["field"], row["field"])
            pos = " / ".join(x for x in (row.get("board"),row.get("page")) if x)
            ref = row["ref"] + (("." + str(row["pin"])) if row.get("pin") else "")
            if field == "Supplier Part":
                field = "商城料号"
            self.table.insert("", "end", values=(pos or "—", ref, f"{AREAS[row['area']]} · {field}",
                              display(row["before"]), display(row["after"]), CLASS[group]), tags=(group,))
        if changes:
            self.focus_strip.grid(row=1, column=0, columnspan=2, sticky="ew",
                                  padx=px(14), pady=(0, px(8)))
            self.focus_strip.refresh()
        self.app.window.after_idle(self.app.fit)
        self.app.viewport.yview_moveto(1 if self.narrow or self.app.viewport.winfo_height() < px(520) else 0)
        hint = "双击定位" if report.get("_sheets") else "无定位证据" if changes else "仅原理图"
        origin = "历史复核" if historical else hint
        self.app.status.set(f"{origin} · {verdict}    |    本地记录 {report['run']}")
