"""Separate agent preview. No write operation or approval can be initiated here."""
import tkinter as tk
from tkinter import ttk, filedialog
from . import pipeline, relay, router
from .theme import BG, INK, BLUE, MUTED, RED, WHITE, label, font, px


class AgentView:
    def __init__(self,parent,pane,text):
        self.pane=pane
        w=self.window=tk.Toplevel(parent,bg=BG,padx=px(14),pady=px(12))
        w.title("Change Guard · 智能规划")
        w.geometry(f"{min(px(850),w.winfo_screenwidth()-60)}x{min(px(655),w.winfo_screenheight()-90)}")
        w.minsize(px(505),px(420))
        w.bind("<Escape>",lambda _:w.destroy())
        label(w,"智能规划   /   只读复核",18,INK,True).pack(anchor="w")
        label(w,"本机 Qwen 接收文字。导入模式只复核固定测试题，不在此发送工程。",12,MUTED,
              wraplength=px(450),justify="left").pack(anchor="w",pady=px(6))
        self.entry=tk.Text(w,height=4,font=font(14),wrap="word")
        self.entry.pack(fill="x")
        self.entry.insert("1.0",text)
        self.entry.edit_modified(False)
        bar=tk.Frame(w,bg=BG)
        bar.pack(fill="x",pady=px(7))
        self.generate=ttk.Button(bar,text="本机规划",command=self.plan)
        self.generate.pack(side="left")
        self.case=ttk.Combobox(bar,state="readonly",values=list(relay.CASES),width=7)
        self.case.current(0)
        self.case.pack(side="left",padx=px(5))
        self.load=ttk.Button(bar,text="导入回包",command=self.pick)
        self.load.pack(side="left")
        self.execute=ttk.Button(bar,text="只读执行",command=self.run)
        self.execute.pack(side="right")
        self.status=label(w,"",13,BLUE,True,wraplength=px(450))
        self.status.pack(anchor="w",pady=px(5))
        scroll=ttk.Scrollbar(w)
        scroll.pack(side="right",fill="y")
        self.output=tk.Text(w,bg=WHITE,fg=INK,wrap="char",font=font(14),padx=px(8),pady=px(8),
                            yscrollcommand=scroll.set)
        self.output.pack(fill="both",expand=True)
        scroll.configure(command=self.output.yview)
        self.version=0
        self.reset()
        self.entry.bind("<<Modified>>",self.edit)
        self.case.bind("<<ComboboxSelected>>",self.reset)

    def display(self,title,body="",color=BLUE):
        self.status.configure(text=title,fg=color)
        self.output.configure(state="normal")
        self.output.delete("1.0","end")
        self.output.insert("end",body)
        self.output.configure(state="disabled")

    def reset(self,*_):
        self.version+=1
        self.draft=None
        self.execute.configure(state="disabled")
        self.display("等待规划","例如：把R7从10k改为12k，R2不要动，检查铜层连通\n\n"
                     "也可单独要求检查PCB变化、分析改版影响、检查原理图DRC。\n导入回包会用所选题号替换本窗口输入。")

    def edit(self,*_):
        if self.entry.edit_modified():
            self.entry.edit_modified(False)
            self.reset()

    def text(self):
        return self.entry.get("1.0","end-1c")

    def pick(self):
        if self.pane.app.busy:
            return
        path=filedialog.askopenfilename(parent=self.window,title="选择回传结果",filetypes=[("JSON","*.json")])
        if not path:
            return
        self.reset()
        try:
            text,draft=pipeline.imported(relay.read(path),self.case.get())
        except Exception:
            self.display("回包未验证，请核对题号、协议和文件。",color=RED)
            return
        self.entry.delete("1.0","end")
        self.entry.insert("1.0",text)
        self.entry.edit_modified(False)
        self.show(draft)

    def show(self,draft):
        if not draft or draft["status"]!="draft":
            self.display("未形成计划",(draft or {}).get("reason","模型不可用。"),RED)
            return
        self.draft=draft
        self.execute.configure(state="normal")
        self.preview=(draft["platform"]+" / "+draft["model"]+
                      (" · 导入，自报来源未认证" if draft["origin"]=="imported" else " · 本机实时推理"))
        lines=[r["source"]+"   →   "+(r["proposal"] or r["task"][0]) for r in draft["rows"]]
        self.display("草案 · 未执行",self.preview+"\n\n"+"\n".join(lines)+"\n\n调度顺序  "+
                     " → ".join(router.schedule(self.text(),draft)[0]))

    def plan(self):
        app=self.pane.app
        if app.busy:
            return
        self.edit()
        self.reset()
        v,text=self.version,self.text()
        self.display("正在规划…")
        def done(data,error):
            app.status.set("整段规划结束 · 未执行验收")
            if self.window.winfo_exists() and v==self.version and self.text()==text:
                self.show(data)
        app.start(lambda:pipeline.offline(text),done,"本机整段规划中…")

    def run(self):
        app=self.pane.app
        self.edit()
        if app.busy or not self.draft or not self.pane.last:
            return
        v,text,draft=self.version,self.text(),self.draft
        args=(self.pane.last["run"],*self.pane.inputs()[:2],text,draft,self.pane.last["permission"])
        self.execute.configure(state="disabled")
        self.display("核对本机证据…")
        def done(data,error):
            app.status.set("智能复核结束 · 未写入")
            if self.window.winfo_exists() and v==self.version and self.text()==text:
                if not data:
                    self.display("未验证",color=RED)
                    return
                lines=list(router.describe(data))
                self.display(lines[0],self.preview+"\n"+"\n".join(lines[1:]),
                             BLUE if data["status"]=="completed" else RED)
        app.start(lambda:pipeline.evaluate(*args),done,"正在复核已绑定的本地记录…")
