"""Local read-only, component-centric comparison pane."""
import tkinter as tk
from tkinter import ttk
from .theme import BG, BLUE, INK, MUTED, RED, WHITE, font, px, label
from .dossier import build, placement, map_points, pin_text, for_object
from .local_report import export
from .trace_view import TraceView
from .fault_review import BOUNDARY, caption, diagram, select_route
from .module_risk import LEVELS


class CircuitView:
    def __init__(self,pane,bundle):
        self.pane=pane
        self.bundle=bundle
        self.saved=None
        self.network=None
        w=self.window=tk.Toplevel(pane.app.window)
        w.transient(pane.app.window)
        w.title("电路复核  ·  仅供本机查看")
        w.configure(bg=BG,padx=px(16),pady=px(12))
        w.geometry(f"{min(px(920),w.winfo_screenwidth()-70)}x{min(px(735),w.winfo_screenheight()-95)}")
        w.minsize(px(530),px(445))
        w.bind("<Escape>",lambda event:w.destroy())
        bar=tk.Frame(w,bg=BG)
        bar.pack(fill="x")
        label(bar,"电路复核",20,INK,True).pack(side="left")
        self.save=ttk.Button(bar,text="生成图文报告",command=self.generate)
        self.save.pack(side="right")
        self.sch=ttk.Button(bar,text="原图定位",command=self.jump)
        self.sch.pack(side="right",padx=px(8))
        self.trace=ttk.Button(bar,text="网络追踪",command=self.open_trace)
        self.trace.pack(side="right")
        if not pane.last.get("_sheets"):
            self.sch.configure(state="disabled")
        self.finder = None
        self.auto = ttk.Button(bar, text="自动找支路", command=self.open_finder)
        self.auto.pack(side="right", padx=px(5))
        self.hint=label(w,"点击等级切换对象。优先级仅供排查，未确认故障。报告含本机工程数据。",12,MUTED,justify="left")
        self.hint.pack(fill="x",pady=px(6))
        row=tk.Frame(w,bg=BG)
        row.pack(fill="x")
        self.pick=ttk.Combobox(row,state="readonly",font=font(14),width=10,values=[
            (r["level"] if r["level"]!="NA" else "待核")+"  ·  "+r["ref"]+"   /   "+r["board"]+"   /   "+r["module"]
            for r in bundle["risks"]])
        self.pick.pack(side="left",expand=True,fill="x")
        self.pick.bind("<<ComboboxSelected>>",self.refresh)
        self.role=tk.StringVar(w,value="after")
        for role,title in [("before","改前"),("after","改后")]:
            ttk.Radiobutton(row,variable=self.role,text=title,value=role,command=self.refresh).pack(side="left",padx=px(5))
        strip=tk.Frame(w,bg=BG)
        strip.pack(fill="x",pady=(px(7),0))
        self.select_level={}
        for code,title in LEVELS.items():
            n=sum(r["level"]==code for r in bundle["risks"])
            caption=(code+" " if code!="NA" else "")+title+" "+str(n)
            btn=ttk.Button(strip,text=caption,command=lambda level=code:self.next_level(level))
            if not n:
                btn.configure(state="disabled")
            btn.pack(side="left",padx=(0,px(4)))
            self.select_level[code]=btn
        self.goal = None
        self.goal_button = ttk.Button(strip, text="设计目标", command=self.open_goal)
        self.goal_button.pack(side="right")
        self.map=tk.Canvas(w,bg=WHITE,highlightthickness=0,height=px(162))
        self.map.pack(fill="x",pady=(px(9),0))
        self.map.bind("<Configure>",self.resize)
        area=tk.Frame(w,bg=WHITE)
        area.pack(fill="both",expand=True,pady=px(8))
        scroll=ttk.Scrollbar(area)
        scroll.pack(side="right",fill="y")
        self.body=tk.Text(area,font=font(14),bg=WHITE,fg=INK,height=5,wrap="word",bd=0,padx=px(14),
                          pady=px(10),spacing3=px(4),yscrollcommand=scroll.set)
        self.body.pack(fill="both",expand=True)
        scroll.configure(command=self.body.yview)
        for k,color in [("bad",RED),("title",BLUE),("tag",INK)]:
            self.body.tag_configure(k,foreground=color,font=font(14,True))
        label(w,"PCB 仅对照器件中心和焊盘网名　·　铜线导通及整板未验证",12,MUTED).pack(anchor="w")
        self.window.bind("<Alt-i>",lambda event:self.follow(0))
        self.pick.current(0)
        self.refresh()

    def open_finder(self):
        from .finder_view import Finder
        if self.finder and self.finder.window.winfo_exists():
            self.finder.window.lift()
            return
        self.finder = Finder(self)

    def open_goal(self):
        from .goal_view import GoalView
        if self.goal and self.goal.window.winfo_exists():
            self.goal.window.lift()
            return
        self.goal = GoalView(self)

    def next_level(self,code):
        indexes=[i for i,r in enumerate(self.bundle["risks"]) if r["level"]==code]
        if indexes:
            self.pick.current(next((i for i in indexes if i>self.pick.current()),indexes[0]))
            self.refresh()

    def group(self):
        return self.bundle["objects"][self.pick.current()]

    def resize(self,event):
        self.hint.configure(wraplength=max(200,event.width))
        self.draw()

    def draw(self):
        canvas=self.map
        canvas.delete("all")
        width,height=canvas.winfo_width(),canvas.winfo_height()
        if width<20:
            return
        points,item=placement(self.bundle,self.group(),self.role.get())
        canvas.create_text(px(12),px(12),anchor="nw",fill=MUTED,font=font(12),text="PCB   /   器件分布 · 俯视投影")
        if item["status"]!="located":
            canvas.create_text(width/2,height/2,text=item["reason"],font=font(15),fill=MUTED)
            return
        coords,(x,y)=map_points(points,item["point"],width,height,px(31))
        for a,b in coords:
            canvas.create_oval(a-2,b-2,a+2,b+2,fill="#8499B5",outline="")
        color=RED if self.group()["outside"] else BLUE
        canvas.create_oval(x-10,y-10,x+10,y+10,outline=color,width=3,tags="focus")
        canvas.create_text(x+(18 if x<width/2 else -18),y,anchor="w" if x<width/2 else "e",
                           fill=color,font=font(15,True),text=self.group()["ref"])
        canvas.create_text(width-px(12),height-px(9),anchor="se",font=font(12),fill=MUTED,
                           text="原始坐标  (%g, %g)"%tuple(item["point"]))

    def refresh(self,*_):
        if self.goal and self.goal.window.winfo_exists():
            self.goal.window.destroy()
        self.draw()
        g=self.group()
        out=self.body
        out.configure(state="normal")
        out.delete("1.0","end")
        def line(text,tag=""):
            out.insert("end",text+"\n",tag)
        r=self.bundle["risks"][self.pick.current()]
        title=r["level"]+"  "+r["priority"] if r["level"]!="NA" else r["priority"]
        line(title+"    /    "+r["module"]+"    ·    模块推断","bad" if r["level"]=="P1" else "title")
        line("分级　"+"".join(r["reasons"]))
        line("先查　"+r["action"],"tag")
        item=self.bundle["impacts"][self.pick.current()]
        line("故障影响推演  /  实际故障未验证","title")
        for fact in item["facts"]:
            line("依据　"+fact)
        line("条件推断　"+(item["symptom"] or "证据不足，不推断具体故障。"),"tag")
        for i,step in enumerate(item["checks"],1):
            line(f"{i}. {step}")
        line(BOUNDARY)
        if item["routes"]:
            line("点击路径定位 · Alt+I 首条 · 虚线表示跨电阻","title")
        for i,route in enumerate(item["routes"]):
            line(caption(route))
            tag="route"+str(i)
            out.tag_configure(tag,foreground=BLUE,underline=True)
            out.tag_bind(tag,"<Button-1>",lambda event,k=i:self.follow(k))
            line(diagram(route),tag)
        for limit in item["limits"]:
            line(limit)
        if r["basis"]:
            line("依据　"+"、".join(r["basis"]))
        for fact in r["facts"]:
            line("  ·  "+fact)
        for text in g["hints"]:
            line(text,"bad" if g["outside"] else "tag")
        line("电路影响  /  改前与改后对照","title")
        notes=for_object(self.bundle,g)
        if not notes:
            line("当前没有足够证据给出专项电路推断。")
        for n in notes:
            line("观察　"+n["fact"])
            line("推断　"+n["interpretation"])
            line("建议　"+n["check"],"tag")
        _,mark=placement(self.bundle,g,self.role.get())
        line(("改前" if self.role.get()=="before" else "改后")+"  /  原理图网名与 PCB 焊盘网名","title")
        for p in mark.get("pins",[]):
            line(pin_text(p),"bad" if p["status"]=="different_label" else "")
        if mark.get("padStatus")!="names_only":
            line(mark.get("reason","引脚或焊盘证据不全，未验证。"))
        out.configure(state="disabled")
        out.yview_moveto(0)

    def follow(self,index):
        routes=self.bundle["impacts"][self.pick.current()]["routes"]
        if not 0 <= index < len(routes):
            return
        self.open_trace()
        if not select_route(self.network,routes[index]):
            self.network.window.destroy()
            self.hint.configure(text="路径与原记录不符，已停止定位。")

    def open_trace(self):
        if self.network and self.network.window.winfo_exists():
            self.network.window.destroy()
        self.network=TraceView(self.window,self.bundle,self.pick.current(),self.role.get())

    def jump(self):
        g=self.group()
        rows=self.pane.visible
        candidates=[i for i,r in enumerate(rows) if (r.get("board"),r["ref"])==(g["board"],g["ref"])]
        if candidates:
            i=min(candidates,key=lambda i:rows[i]["field"] not in ("网络","value"))
            self.pane.select_row(i)
            self.pane.open_sheet()
            if self.pane.viewer:
                self.pane.viewer.go(i,self.role.get())

    def generate(self):
        app=self.pane.app
        if app.busy:
            return
        self.save.configure(state="disabled")
        self.saved=None
        self.hint.configure(text="正在重新核对文件与历史记录…",fg=BLUE)
        src=self.pane.inputs()[:2]
        r=self.bundle["report"]
        def worker():
            fresh=build(r["run"],*src,r["permission"])
            if any(fresh[k]!=self.bundle[k] for k in ("sourceHash","pcb","traces","risks","impacts")):
                raise ValueError("证据已变化")
            return export(fresh)
        def done(data,err):
            app.status.set("报告已保存到本机" if not err else "报告生成失败 · 请重新核对")
            if not self.window.winfo_exists():
                return
            self.save.configure(state="normal")
            if err:
                self.pane.invalidate()
                self.pane.message.configure(text="报告生成失败，请核对原件、取证记录和报告目录。")
                return
            self.saved=data
            self.hint.configure(text="仅本机  ·  candidate / reports / "+data["name"],fg=BLUE)
        app.start(worker,done,"正在复核并生成本机图文报告…")
