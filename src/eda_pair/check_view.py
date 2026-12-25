"""Read-only, optional checklist on a bound comparison."""
import tkinter as tk
from tkinter import ttk
from .theme import BG, BLUE, INK, MUTED, RED, TEXT, WHITE, font, px, label
from .recheck import recheck
from . import requirements, spoken, prevention, prevention_view
from .workspace import Desk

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
        w.title("Change Guard  ·  改版验收工作台")
        w.configure(bg=BG,padx=px(18),pady=px(14))
        w.geometry(f"{min(px(930),w.winfo_screenwidth()-60)}x{min(px(740),w.winfo_screenheight()-90)}")
        w.minsize(px(540),px(480))
        w.bind("<Escape>",lambda event:w.destroy())
        head=tk.Frame(w,bg=INK,padx=px(14),pady=px(9))
        head.pack(fill="x")
        label(head,"改版验收工作台",18,WHITE,True).pack(side="left")
        label(head,"只读  /  "+pane.last["run"],12,WHITE).pack(side="right")
        self.agent=None
        self.intelligent=ttk.Button(head,text="智能规划",command=self.open_agent)
        self.intelligent.pack(side="right",padx=px(6))
        self.suggestions = self.hints = None
        self.followup = None
        self.follow = ttk.Button(head, text="清单复验", command=self.open_follow, state="disabled")
        self.follow.pack(side="right")
        self.desk=Desk(self)
        w=self.desk.request
        msg=label(w,"例：R1 从 1k 改为 2k；保护 BOM C1；保护引脚 U1.2；保护网络 GND\n中文预览支持逗号分隔、从基线补旧值。多板每条加 完整板名:: 前缀。",13,TEXT,justify="left")
        msg.pack(anchor="w",pady=px(7))
        w.bind("<Configure>",lambda e:msg.configure(wraplength=max(200,e.width-px(44))) if e.widget==w else None)
        self.input=tk.Text(w,font=font(15),height=3,undo=True,wrap="word",padx=px(9),pady=px(7),
                           bd=1,relief="solid",bg=WHITE,fg=INK)
        self.input.pack(fill="x")
        actions=tk.Frame(w,bg=BG)
        actions.pack(fill="x",pady=(px(7),0))
        self.talk=ttk.Button(actions,text="Qwen 整理",command=self.interpret)
        self.preview=ttk.Button(actions,text="预览要求",command=lambda:self.audit("preview"))
        self.accept=ttk.Button(actions,text="按预览验收",command=lambda:self.audit("verify"))
        self.save=ttk.Button(actions,text="导出报告",command=lambda:self.audit("save"))
        for button in (self.talk,self.preview,self.accept,self.save):
            button.pack(side="left",padx=2)
        row=tk.Frame(w,bg=BG)
        row.pack(fill="x",pady=px(10))
        self.submit=ttk.Button(row,text="仅核对旧格式",command=self.run,style="Action.TButton")
        self.submit.pack(side="right")
        self.reply=ttk.Button(row,text="补充本条",command=self.respond)
        self.reply.pack(side="right",padx=2)
        self.state=label(row,"",14,BLUE,True)
        self.state.pack(side="left")
        label(w,"多项验收也查清单外导出字段，旧格式仅查列出项。使用历史取证，未重跑 DRC。",12,MUTED,wraplength=px(413),justify="left").pack(side="bottom",anchor="w",pady=(px(7),0))
        self.banner = tk.Frame(w, bg=BG)
        self.suggest = ttk.Button(self.banner, text="下一轮保护建议", command=self.open_hints)
        self.suggest.pack(side="right")
        self.notice = label(self.banner, "", 12, BLUE, True, wraplength=px(300), justify="left")
        self.notice.pack(side="left")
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

    def open_agent(self):
        if self.pane.app.busy or not self.pane.last:
            return
        from .agent_view import AgentView
        if self.agent and self.agent.window.winfo_exists():
            self.agent.window.lift()
            return
        self.agent=AgentView(self.window,self.pane,self.input.get("1.0","end-1c"))

    def open_follow(self):
        from .repair_view import RepairView
        self.edit(None)
        if self.pane.app.busy or not self.result or not self.result.get("token"):
            return
        if self.followup and self.followup.window.winfo_exists():
            self.followup.window.lift()
            return
        self.followup = RepairView(self.pane, self)

    def open_hints(self):
        self.edit(None)
        if self.pane.app.busy or not self.hints or not self.result:
            return
        if self.suggestions and self.suggestions.window.winfo_exists():
            self.suggestions.window.lift()
            return
        self.suggestions = prevention_view.Suggestions(self, self.hint_args, self.hints)

    def close_follow(self):
        if self.suggestions and self.suggestions.window.winfo_exists():
            self.suggestions.window.destroy()
        self.suggestions = self.hints = None
        self.banner.pack_forget()
        if self.followup and self.followup.window.winfo_exists():
            self.followup.window.destroy()
        self.followup = None
        self.follow.configure(state="disabled")

    def clear(self):
        self.close_follow()
        self.desk.reset()
        self.dialog=None
        self.reply.configure(state="disabled",text="补充本条")
        self.plan=None
        self.accept.configure(state="disabled")
        self.save.configure(state="disabled")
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

    def interpret(self):
        app=self.pane.app
        if app.busy or not self.pane.last:
            return
        self.edit(None)
        generation=self.generation
        text=self.input.get("1.0","end-1c")
        self.clear()
        self.state.configure(text="本机 Qwen 整理中…")
        def done(data,error):
            if self.window.winfo_exists():
                self.desk.progress.stop()
            app.status.set("口语整理结束 · 未执行验收")
            if not self.window.winfo_exists() or generation!=self.generation or text!=self.input.get("1.0","end-1c"):
                return
            self.output.configure(state="normal")
            if error or not data:
                self.state.configure(text="模型未完成",fg=RED)
            elif data["status"]=="draft":
                self.dialog=data
                self.state.configure(text="待核对草稿",fg=BLUE)
                self.reply.configure(state="normal",text="采用并预览")
                self.output.insert("end","仅为建议。核对每条后再采用。\n\n")
                for row in data["rows"]:
                    self.output.insert("end",row["original"]+"\nQwen · "+row["model"]+"　→　"+row["proposal"]+"\n\n")
            elif data["status"]=="clarify":
                self.dialog=data
                self.state.configure(text="需要补充",fg=MUTED)
                self.reply.configure(state="normal")
                self.output.insert("end",f"第 {data['index']} 条 · {data['clause']}\n{data['question']}\n请补充完整一句，其他条目将保留。")
            else:
                self.state.configure(text="未生成草稿",fg=RED)
                self.output.insert("end",("第 %d 条　"%data["index"] if "index" in data else "")+data["reason"])
            self.output.configure(state="disabled")
        self.desk.progress.start(18)
        app.start(lambda:spoken.suggest(text),done,"正在本机整理要求 · 不读取工程内容…")

    def respond(self):
        from tkinter import simpledialog
        self.edit(None)
        data=self.dialog
        if not data or self.pane.app.busy:
            return
        draft=data["status"]=="draft"
        text=self.input.get("1.0","end-1c")
        if draft:
            answer=data["text"]
        else:
            parts=spoken.split(text)
            i=data["index"]-1
            reply=simpledialog.askstring("补充本条",data["question"],initialvalue=parts[i],parent=self.window)
            if not reply or not reply.strip() or self.dialog is not data:
                return
            parts[i]=reply.strip()
            answer="，".join(parts)
        self.input.delete("1.0","end")
        self.input.insert("1.0",answer)
        self.edit(None)
        if draft:
            self.audit("preview")
        else:
            self.interpret()

    def audit(self,mode):
        app=self.pane.app
        if app.busy or not self.pane.last:
            return
        self.edit(None)
        plan=self.plan
        previous=self.result
        if mode!="preview" and not plan:
            return
        text=self.input.get("1.0","end-1c")
        tag=self.pane.last["run"]
        rule=self.pane.last["permission"]
        before,after=self.pane.inputs()[:2]
        generation=self.generation
        self.clear()
        self.state.configure(text="核对历史证据…")
        args = (tag, before, after, text, None if mode == "preview" else plan, rule)
        def done(payload,error):
            data, hints = payload or (None, None)
            if self.window.winfo_exists():
                self.desk.progress.stop()
            if not self.window.winfo_exists() or generation!=self.generation or text!=self.input.get("1.0","end-1c"):
                return
            if error or not data or not data.get("primary"):
                self.state.configure(text="原取证失效，请重新采集。",fg=RED)
                return
            self.state.configure(text="需求"+requirements.LABEL[data["status"]]+" · 单项"+MAIN[data["primary"]],
                                 fg=RED if data["status"]=="violated" or data["primary"]=="blocked" else INK)
            self.desk.populate(data)
            body=list(requirements.describe(data))
            if data.get("token"):
                self.plan=data["token"]
                self.accept.configure(state="normal")
            if data.get("items"):
                self.result=data
                self.hints, self.hint_args = hints, args
                self.notice.configure(text=prevention_view.summary(hints))
                self.suggest.configure(state="normal" if hints else "disabled")
                self.banner.pack(fill="x", before=self.output, pady=px(4))
                self.follow.configure(state="normal")
                self.save.configure(state="normal")
                if mode=="save":
                    if previous!=data:
                        body.insert(0,"结果变化，未导出。")
                    else:
                        try:
                            body.insert(0,"已保存 reports/"+requirements.export(data))
                        except Exception:
                            body.insert(0,"无法保存报告，请检查 reports 目录。")
            self.output.configure(state="normal")
            if data.get("items") and self.pane.last.get("changes"):
                body.insert(1,"打开「风险与原图」定位并导出综合报告。")
            elif data.get("plan"):
                body.insert(0,"在「编辑清单」逐条调整，或直接按预览验收。")
            self.output.insert("end","\n\n".join(body))
            self.output.configure(state="disabled")
            app.status.set("已复核历史记录 · 未重新运行 DRC")
        self.desk.progress.start(18)
        app.start(lambda:prevention.evaluate(args),
                  done,"正在核对多项需求…")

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
            if self.window.winfo_exists():
                self.desk.progress.stop()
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
        self.desk.progress.start(18)
        app.start(lambda:recheck(tag,before,after,text,rule),done,"正在复核已取证的原理图…")
