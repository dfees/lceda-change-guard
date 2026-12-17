"""Explore one board's recorded copper changes. No persistent permissions."""
import tkinter as tk
from tkinter import ttk
from .copper_guard import VERIFIED, topology, zone
from .pcb_focus import projection
from .studio import Choices
from .theme import BG, INK, MUTED, RED, WHITE, font, label, px


class ZoneView:
    def __init__(self,parent,result,board):
        self.result,self.board = result,board
        self.report = result.get("copper",{}).get(board,{})
        self.current = None
        w = self.window = tk.Toplevel(parent,bg=BG)
        w.title("铜层与禁改区  ·  "+board)
        w.geometry(f"{min(px(810),w.winfo_screenwidth()-60)}x{min(px(620),w.winfo_screenheight()-70)}")
        w.minsize(px(490),px(420))
        w.bind("<Escape>",lambda _:w.destroy())
        top = tk.Frame(w,bg="#172941",padx=px(12),pady=px(9))
        top.pack(fill="x")
        label(top,"铜层与禁改区  /  "+board,16,WHITE,True).pack(anchor="w")
        body = tk.Frame(w,bg=BG)
        body.pack(fill="both",expand=True,padx=px(12),pady=px(8))
        label(body,"矩形范围 · 原生坐标 mil   /   只读复核，不修改工程规则",12,MUTED).pack(anchor="w")
        controls = tk.Frame(body,bg=BG)
        controls.pack(fill="x",pady=px(6))
        self.values = [tk.StringVar(w) for i in range(5)]
        self.values[0].set("1")
        for i,title in enumerate(("铜层","X 最小","Y 最小","X 最大","Y 最大")):
            controls.columnconfigure(i,weight=1)
            label(controls,title,12,INK).grid(row=0,column=i,sticky="w")
            if i:
                widget=ttk.Entry(controls,textvariable=self.values[i],width=5)
            else:
                self.layers = widget = Choices(controls, [("1", "顶层 1"), ("2", "底层 2")],
                                               self.values[0].get(), self.values[0].set)
            widget.grid(row=1,column=i,sticky="ew",padx=(0,px(5)))
            widget.bind("<Return>",self.evaluate)
        self.button=ttk.Button(controls,text="核对范围",command=self.evaluate)
        self.button.grid(row=1,column=5)
        self.state=label(body,"",14,INK,True)
        self.state.pack(anchor="w")
        label(body,"蓝色改前 · 橙色改后 · 虚线禁区    圆点标注单段走线端点",12,MUTED).pack(side="bottom",anchor="w")
        block=tk.Frame(body,bg=WHITE)
        block.pack(side="bottom",fill="x",pady=px(5))
        scroll=ttk.Scrollbar(block)
        scroll.pack(side="right",fill="y")
        self.notes=tk.Text(block,height=5,font=font(13),bg=WHITE,fg=INK,relief="flat",wrap="char",
                           yscrollcommand=scroll.set,padx=px(8),pady=px(6))
        scroll.configure(command=self.notes.yview)
        self.notes.pack(fill="x")
        legend = tk.Frame(body, bg="#1C344F", padx=px(12), pady=px(7))
        legend.pack(fill="x")
        self.before = label(legend, "", 13, "#80CCFF", True)
        self.before.pack(side="left")
        self.after = label(legend, "", 13, "#FFAE78", True)
        self.after.pack(side="left", padx=px(20))
        label(legend, "仅显示变化图元", 12, "#C6D9EE").pack(side="right")
        self.canvas=tk.Canvas(body,bg="#13263B",height=1,highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",self.draw)
        for value in self.values:
            value.trace_add("write",self.reset)
        self.reset()

    def reset(self,*_):
        self.current=None
        self.show()

    def evaluate(self,*_):
        self.current=zone(self.result,self.board,*(v.get() for v in self.values))
        self.show()

    def show(self):
        lines=topology(self.report)
        message="范围待核对 · 不代表整板通过"
        color=MUTED
        if self.report.get("status")!=VERIFIED:
            message="铜层未验证 · 无法判定区域"
            self.button.configure(state="disabled")
        elif self.current:
            result=self.current
            if result["status"]=="blocked":
                color=RED
                message=f"拦截 · {len(result['hits'])} 条图元记录触及禁改区"
                for hit in result["hits"]:
                    when="改前" if hit["side"]=="before" else "改后"
                    kind={"track":"走线","via":"过孔","pad":"焊盘"}[hit["kind"]]
                    lines.append(f"{when}  {kind}  {hit['id']}")
            elif result["status"]=="clear":
                message="本区所查铜几何未变 · 不代表整板通过"
            else:
                message="未验证 · "+result["reason"]
        self.state.configure(text=message,fg=color)
        self.notes.configure(state="normal")
        self.notes.delete("1.0","end")
        self.notes.insert("end","\n".join(lines))
        self.notes.configure(state="disabled")
        self.draw()

    def draw(self,*_):
        c=self.canvas
        c.delete("all")
        layer=int(self.values[0].get() or 0)
        shapes=[]
        for row in self.report.get("geometryChanges",[]):
            for key,color in (("before","#65BDFF"),("after","#FF9654")):
                shape=row[key]
                if shape and layer in shape["layers"]:
                    shapes.append((shape,key,color))
        verified = self.report.get("status") == VERIFIED
        for widget, side, caption in ((self.before, "before", "改前"), (self.after, "after", "改后")):
            count = sum(key == side for _, key, _ in shapes)
            widget.configure(text=caption + (f"   {count} 个图元" if verified else "   未验证"))
        points=[]
        for shape,_,_ in shapes:
            r=shape["radius"]
            for x,y in shape["points"]:
                points.extend([(x-r,y-r),(x+r,y+r)])
        bounds=(self.current or {}).get("bounds")
        if bounds:
            points.extend([bounds[:2],bounds[2:]])
        w,h=c.winfo_width(),c.winfo_height()
        if not points:
            text="所选层未见几何变化" if self.report.get("status")==VERIFIED else "无可核实几何"
            c.create_text(w/2,h/2,text=text,fill=WHITE,font=font(14))
            return
        view=projection(points,[],w,h,False)
        scale=view((1,0))[0]-view((0,0))[0]
        for shape,key,color in shapes:
            a,b=view(shape["points"][0])
            r=max(1,shape["radius"]*scale)
            if shape["kind"]=="track":
                c.create_line(a,b,*view(shape["points"][1]),width=2*r,capstyle="round",fill=color,tags=key)
            elif shape["kind"]=="pad":
                c.create_rectangle(a,b,*view(shape["points"][2]),outline=color,width=2,tags=key)
            else:
                c.create_oval(a-r,b-r,a+r,b+r,outline=color,width=2,tags=key)
        if verified and not bounds and len(shapes) == 1 and shapes[0][0]["kind"] == "track":
            shape, _, color = shapes[0]
            for x, y in shape["points"]:
                a, b = view((x, y))
                radius = px(4)
                c.create_oval(a-radius, b-radius, a+radius, b+radius, fill="#13263B", outline=WHITE)
                caption = f"({x:g}, {y:g}) mil"
                space = max(px(12), shape["radius"]*scale + px(6))
                left = a < w/2
                if max(w-a, a) > space + px(145) and h > px(95):
                    c.create_text(a + (space if left else -space), b, text=caption,
                                  anchor="w" if left else "e", fill=color, font=font(12))
        if bounds:
            c.create_rectangle(*view(bounds[:2]),*view(bounds[2:]),outline="#FFD569",width=2,dash=(6,4),tags="zone")
