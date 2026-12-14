"""Read-only, optional checklist on a bound comparison."""
import tkinter as tk
from tkinter import ttk
from .theme import BG, BLUE, INK, MUTED, RED, TEXT, WHITE, font, px, label
from .recheck import recheck

STATE={"matched":"符合","violated":"不符","not_verified":"未验证"}
MAIN={"blocked":"拦截","allowed":"通过","not_verified":"未验证"}


def lines(row):
    head=f"{row['board']}  /  {row['kind']} {row['key']}"
    if row.get("reason"):
        return [head,row["reason"]]
    result=[head,f"{row['before']} → {row['after'] or '无'}"]
    if "counts" in row:
        result[-1]+= "    同网端点 %d → %d" % tuple(row["counts"])
    for key,caption in (("fields","字段"),("removed","移出"),("added","加入"),("rebound","身份变化")):
        if row.get(key):
            result.append(caption+"  "+"、".join(row[key]))
    return result


class CheckView:
    def __init__(self,pane):
        self.pane=pane
        self.result=None
        self.generation=0
        w=self.window=tk.Toplevel(pane.app.window)
        w.transient(pane.app.window)
        w.title("保护清单  ·  只读复核")
        w.configure(bg=BG,padx=px(18),pady=px(14))
        w.geometry(f"{min(px(700),w.winfo_screenwidth()-60)}x{min(px(610),w.winfo_screenheight()-90)}")
        w.minsize(px(490),px(420))
        w.bind("<Escape>",lambda event:w.destroy())
        label(w,"保护清单    /    "+pane.last["run"],19,INK,True).pack(anchor="w")
        msg=label(w,"例：R1 从 1k 改为 2k；保护器件 C1；保护引脚 U1.2；保护网络 GND\n每行一条或分号分隔。多板每条加 完整板名:: 前缀。",13,TEXT,justify="left")
        msg.pack(anchor="w",pady=px(7))
        w.bind("<Configure>",lambda e:msg.configure(wraplength=max(200,e.width-px(44))) if e.widget==w else None)
        self.input=tk.Text(w,font=font(15),height=4,undo=True,wrap="word",padx=px(9),pady=px(7),
                           bd=1,relief="solid",bg=WHITE,fg=INK)
        self.input.pack(fill="x")
        row=tk.Frame(w,bg=BG)
        row.pack(fill="x",pady=px(10))
        self.submit=ttk.Button(row,text="核对清单",command=self.run,style="Action.TButton")
        self.submit.pack(side="right")
        self.state=label(row,"",14,BLUE,True)
        self.state.pack(side="left")
        label(w,"只核对列出的事实，不改变主判定。使用历史取证，未重跑 DRC。",12,MUTED,wraplength=px(413),justify="left").pack(side="bottom",anchor="w",pady=(px(7),0))
        scroll=ttk.Scrollbar(w)
        scroll.pack(side="right",fill="y")
        self.output=tk.Text(w,font=font(14),wrap="word",bg=WHITE,fg=INK,padx=px(12),pady=px(10),
                            bd=0,spacing3=px(4),yscrollcommand=scroll.set,state="disabled")
        self.output.pack(fill="both",expand=True)
        scroll.configure(command=self.output.yview)
        for tag,color in (("matched",BLUE),("violated",RED),("not_verified",MUTED)):
            self.output.tag_configure(tag,foreground=color,font=font(14,True))
        self.input.bind("<Control-Return>",lambda e:(self.run(),"break")[1])
        self.input.bind("<Tab>",lambda e:(self.submit.focus_set(),"break")[1])
        self.input.bind("<<Modified>>",self.edit)
        self.clear()
        self.input.focus_set()

    def clear(self):
        self.result=None
        self.state.configure(text="待核对",fg=MUTED)
        self.output.configure(state="normal")
        self.output.delete("1.0","end")
        self.output.configure(state="disabled")

    def edit(self,event):
        if self.input.edit_modified():
            self.input.edit_modified(False)
            self.generation+=1
            self.clear()

    def run(self):
        app=self.pane.app
        if app.busy or not self.pane.last:
            return
        self.edit(None)
        generation=self.generation
        text=self.input.get("1.0","end-1c")
        tag=self.pane.last["run"]
        rule=self.pane.last["permission"]
        before,after=self.pane.inputs()[:2]
        self.clear()
        self.state.configure(text="校验原件和本地证据…",fg=BLUE)
        self.submit.configure(state="disabled")

        def done(data,error):
            app.status.set("补充复核结束 · 未重新运行 DRC")
            if not self.window.winfo_exists():
                return
            self.submit.configure(state="normal")
            if generation!=self.generation or text!=self.input.get("1.0","end-1c"):
                return
            if error or not data or data["origin"]!="native_replay":
                self.pane.invalidate()
                self.pane.message.configure(text="原件或历史证据无法复核，请重新采集。")
                return
            self.result=data
            status=data["status"]
            self.state.configure(text="清单"+STATE[status]+"   ·   主判定"+MAIN[data["primary"]],
                                 fg=RED if "violated"==status or data["primary"]=="blocked" else INK)
            out=self.output
            out.configure(state="normal")
            if data.get("reason"):
                out.insert("end",data["reason"],"not_verified")
            for r in data["items"]:
                first,*tail=lines(r)
                out.insert("end",STATE[r["status"]]+"　"+first+"\n",r["status"])
                out.insert("end","    "+"\n    ".join(tail)+"\n\n")
            out.configure(state="disabled")
        app.start(lambda:recheck(tag,before,after,text,rule),done,"正在复核已取证的原理图…")
