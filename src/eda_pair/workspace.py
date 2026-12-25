"""Read-only workspace built over the existing evidence and policy services."""
import tkinter as tk
from tkinter import ttk

from . import requirements
from .dossier import build
from .local_report import export
from .native import require
from .repair import advice
from .sheet_view import rank
from .theme import BG, BLUE, INK, WHITE, MUTED, font, px, label


def revised(rows, index, clause):
    value = clause.strip()
    require(0 <= index < len(rows) and value and not any(c in value for c in ",，;；。\n\r"),
            "每张卡只填一条完整要求。")
    return "\n".join(value if j == index else r["source"] for j,r in enumerate(rows))


def combine(data, bundle):
    report = bundle["report"]
    require(data.get("token") and data.get("items") and data["run"] == report["run"]
            and data["primary"] == report["decision"] and data["drc"] == report["drc"]
            and data["writeback"] is False and report["writeback"] is False,
            "需求与电路记录不一致。")
    return dict(bundle, requirements=data)


def cards_text(item):
    title = item["board"] + "   /   " + item["kind"] + "  " + item["key"]
    if "new" in item:
        title += "    " + item["old"] + " → " + item["new"]
    return title


def repairs(report):
    return [(row, advice(row,report["permission"])) for row in report["changes"]
            if row["classification"] == "outside"]


class Desk:
    def __init__(self, view):
        self.view = view
        w = view.window
        self.progress = ttk.Progressbar(w, mode="indeterminate")
        self.progress.pack(fill="x",pady=px(4))
        self.tabs = ttk.Notebook(w)
        self.tabs.pack(fill="both", expand=True)
        self.request, self.cards, self.review = [tk.Frame(self.tabs,bg=BG) for _ in range(3)]
        for page,title in ((self.request,"  1  需求与验收  "),(self.cards,"  2  编辑清单  "),(self.review,"  3  风险与原图  ")):
            self.tabs.add(page,text=title)
        self.editor = tk.StringVar(w)
        label(self.cards,"选择一条要求，修改完整句子后重新预览。多板请保留板名。",13,INK,
              wraplength=px(450),justify="left").pack(anchor="w",pady=px(9))
        row = tk.Frame(self.cards,bg=BG)
        row.pack(side="bottom",fill="x",pady=px(6))
        self.apply = ttk.Button(row,text="更新并重新预览",command=self.update)
        self.apply.pack(side="right")
        self.entry = ttk.Entry(row,textvariable=self.editor,font=font(14))
        self.entry.pack(side="left",expand=True,fill="x")
        self.entry.bind("<Return>",lambda _:self.update())
        self.hint = label(self.cards,"",13,BLUE,wraplength=px(465),justify="left")
        self.hint.pack(side="bottom",anchor="w")
        self.list = ttk.Treeview(self.cards,show="tree",selectmode="browse",height=6)
        self.list.column("#0",width=240)
        self.list.tag_configure("alt",background="#EFF5FF")
        scroll = ttk.Scrollbar(self.cards,command=self.list.yview)
        scroll.pack(side="right",fill="y")
        self.list.configure(yscrollcommand=scroll.set)
        self.list.pack(fill="both",expand=True)
        self.list.bind("<<TreeviewSelect>>",self.select)
        self.list.bind("<Double-1>",lambda _:self.entry.focus_set())
        self.editor.trace_add("write",self.dirty)
        bar = tk.Frame(self.review,bg=BG)
        bar.pack(fill="x",pady=px(6))
        self.load = ttk.Button(bar,text="加载风险",command=lambda:self.fetch(False))
        self.load.pack(side="left")
        self.full = ttk.Button(bar,text="导出综合报告",command=lambda:self.fetch(True))
        self.full.pack(side="right")
        self.pick = ttk.Combobox(bar,state="readonly",width=10)
        self.pick.pack(fill="x",expand=True,padx=px(6))
        self.pick.bind("<<ComboboxSelected>>",self.focus)
        area = tk.Frame(self.review,bg=WHITE)
        area.pack(fill="x")
        scroll = ttk.Scrollbar(area)
        scroll.pack(side="right",fill="y")
        self.note = tk.Text(area,yscrollcommand=scroll.set,height=5,font=font(13),wrap="char",fg=INK,bg=WHITE,relief="flat",
                            padx=px(10),pady=px(5))
        scroll.configure(command=self.note.yview)
        self.note.pack(fill="x")
        self.review.bind("<Configure>",self.resize)
        self.host = tk.Frame(self.review,bg=BG)
        self.host.pack(fill="both",expand=True)
        self.setting = False
        self.viewer = None
        self.tabs.bind("<<NotebookTabChanged>>",self.changed)

    def resize(self,event):
        if event.widget == self.review:
            height = 3 if event.height < px(445) else 5
            if int(self.note["height"]) != height:
                self.note.configure(height=height)

    def message(self,text):
        self.note.configure(state="normal")
        self.note.delete("1.0","end")
        self.note.insert("end",text)
        self.note.configure(state="disabled")

    def changed(self,*_):
        if self.tabs.select()==str(self.review) and not self.bundle and self.load.instate(["!disabled"]):
            self.fetch(False)

    def clear_review(self):
        self.bundle = self.file = None
        self.pick.set("")
        self.pick.configure(values=[])
        if self.viewer:
            self.viewer.window.destroy()
            self.viewer = None
        self.message("完成多项验收后可加载风险和原图。")
        for b in (self.full,self.load):
            b.configure(state="disabled")

    def reset(self):
        self.progress.stop()
        self.rows = []
        self.list.delete(*self.list.get_children())
        self.editor.set("")
        self.hint.configure(text="先在第一页预览要求。")
        self.apply.configure(state="disabled")
        self.clear_review()
        self.tabs.select(self.request)

    def populate(self,data):
        self.rows = data.get("items") or data.get("plan") or []
        for i,item in enumerate(self.rows):
            state = requirements.LABEL.get(item.get("status"),"预览")
            self.list.insert("","end",iid=str(i),text=f" {i+1:02d}   {state}    {cards_text(item)}",
                             tags=("alt",) if i%2 else ())
        if self.rows:
            self.list.selection_set("0")
            self.select()
        if data.get("items") and self.view.pane.last.get("changes"):
            for b in (self.full,self.load):
                b.configure(state="normal")
            self.message("按原单项许可展示风险和修复建议，多项需求结论独立列示。")

    def select(self,*_):
        sel = self.list.selection()
        if not sel or not self.rows:
            return
        item = self.rows[int(sel[0])]
        self.setting = True
        self.editor.set(item["source"])
        self.setting = False
        self.apply.configure(state="normal")
        self.hint.configure(text=cards_text(item)+"  "+"、".join(item.get("nets",[])))

    def dirty(self,*_):
        if self.setting or not self.rows:
            return
        v = self.view
        v.generation += 1
        v.close_follow()
        v.plan = v.result = None
        for button in (v.save,v.accept):
            button.configure(state="disabled")
        v.output.configure(state="normal")
        v.output.delete("1.0","end")
        v.output.configure(state="disabled")
        v.state.configure(text="编辑中 · 需重新预览",fg=MUTED)
        self.hint.configure(text="原结论已失效。更新后请重新验收。")
        for i,item in enumerate(self.rows):
            self.list.item(str(i),text=cards_text(item))
        self.clear_review()

    def update(self):
        sel = self.list.selection()
        v = self.view
        if not sel or not self.rows or v.pane.app.busy:
            return
        try:
            text = revised(self.rows,int(sel[0]),self.editor.get())
        except ValueError:
            self.hint.configure(text="只允许一条完整要求。")
            return
        v.input.delete("1.0","end")
        v.input.insert("1.0",text)
        v.audit("preview")

    def fetch(self,save):
        v = self.view
        app = v.pane.app
        if app.busy or not v.result or not v.plan:
            return
        tag,rule = v.pane.last["run"],v.pane.last["permission"]
        files = v.pane.inputs()[:2]
        text = v.input.get("1.0","end-1c")
        token,prior,serial = v.plan,v.result,v.generation
        self.clear_review()
        self.message("正在复核输入、原图、需求和变更记录…")
        self.progress.start(18)
        def work():
            bundle = build(tag,*files,rule)
            fresh = requirements.run(tag,*files,text,token,rule)
            require(prior==fresh,"记录已变化。")
            return combine(fresh,bundle)
        def done(data,error):
            app.status.set("工作台复核结束 · 未写回")
            if not v.window.winfo_exists():
                return
            self.progress.stop()
            if serial!=v.generation or text!=v.input.get("1.0","end-1c"):
                return
            if error or not data:
                v.clear()
                v.state.configure(text="记录未验证，请重新预览。")
                return
            self.bundle=data
            for b in (self.full,self.load):
                b.configure(state="normal")
            self.pick.configure(values=[f"{r['level']}  {r['board']} / {r['ref']}" for r in data["risks"]])
            self.pick.current(0)
            self.focus()
            if save:
                try:
                    self.file = export(data)
                    self.message("已保存 reports/"+self.file["name"]+"\n"+self.note.get("1.0","end-1c"))
                except Exception:
                    self.message("无法导出，请核对本机 reports 目录。")
        app.start(work,done,"正在复核工作台证据…")

    def focus(self,*_):
        if not self.bundle or self.pick.current()<0:
            return
        from .sheet_view import SheetView
        i = self.pick.current()
        data = self.bundle
        risk,group = data["risks"][i],data["objects"][i]
        report = data["report"]
        rows = sorted([report["changes"][k] for k in group["rows"]],key=rank)
        lines=[risk["priority"]+" · "+risk["module"]+"　"+"".join(risk["reasons"]),
               "排查　"+risk["action"]]
        for row in rows:
            if row["classification"]=="outside":
                tip="单项许可建议　"+advice(row,report["permission"])
                if tip not in lines:
                    lines.append(tip)
        if data.get("pcbComparison"):
            from .pcb_review import describe
            lines.extend(describe(data["pcbComparison"]))
        if self.viewer:
            self.viewer.window.destroy()
            self.viewer=None
        if data["sheets"]:
            self.viewer=SheetView(self.host,rows,data["sheets"],lambda _:None,embedded=True)
            self.viewer.go(0)
            if self.viewer.current:
                self.viewer.zoom(.7)
        else:
            lines.insert(0,"未取得可显示的图页。")
        self.message("\n".join(lines))
