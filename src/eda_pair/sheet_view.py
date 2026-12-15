"""Read-only, zoomable vector view of locally verified schematic geometry."""
import tkinter as tk
from tkinter import ttk
from .theme import BG, BLUE, INK, MUTED, RED, TEAL, TEXT, WHITE, font, px, label
from .locator import lookup
from .inspector import text


def object_key(row):
    return row.get("board"), row["ref"], str(row.get("pin",""))


def caption(row):
    suffix = "." + str(row["pin"]) if row.get("pin") else ""
    return row["ref"] + suffix


def rank(row):
    return (row["classification"] != "outside", row["field"] not in ("网络","value","Supplier Part"),
            row["area"] == "bom")


def navigation(rows):
    by_key={}
    for i in sorted(range(len(rows)), key=lambda i:rank(rows[i])):
        by_key.setdefault(object_key(rows[i]),i)
    return list(by_key.values())


class SheetView:
    def __init__(self,parent,rows,sheets,select,*,embedded=False):
        if embedded:
            w=self.window=tk.Frame(parent,bg=BG)
            w.pack(fill="both",expand=True)
        else:
            w=self.window=tk.Toplevel(parent)
            w.title("原理图定位  ·  仅本机查看")
            w.transient(parent)
            w.configure(bg=BG)
            w.geometry(f"{min(px(990),w.winfo_screenwidth()-60)}x{min(px(700),w.winfo_screenheight()-90)}")
            w.minsize(px(560),px(420))
        self.embedded=embedded
        self.rows,self.sheets,self.select=rows,sheets,select
        self.trace_role=rows[0].get("traceRole")
        self.nav=list(range(len(rows))) if self.trace_role else navigation(rows)
        self.index=self.nav[0]
        self.role="after"
        self.scale=1
        self.origin=(0,0)
        self.drag=None
        self.current=None
        header=tk.Frame(w,bg=WHITE)
        header.pack(fill="x")
        self.title=label(header,"",17,INK,True)
        self.title.pack(side="left",padx=px(16),pady=px(2 if embedded else 12))
        self.indicator=label(header,"",13,MUTED)
        self.indicator.pack(side="right",padx=px(14))
        self.info=label(w,"",14,TEXT,True,justify="left")
        self.info.pack(fill="x",padx=px(16),pady=px(2 if embedded else 8))
        bar=tk.Frame(w,bg=BG)
        bar.pack(fill="x",padx=px(14),pady=(0,px(3 if embedded else 10)))
        for title,command,width in (("上一个",lambda:self.step(-1),7),("下一个",lambda:self.step(1),7),
                                    ("改前",lambda:self.go(self.index,"before"),5),
                                    ("改后",lambda:self.go(self.index,"after"),5),
                                    ("−",lambda:self.zoom(.8),3),("+",lambda:self.zoom(1.25),3),
                                    ("聚焦",self.focus,5),("全图",self.fit,5)):
            if embedded and len(self.nav)==1 and title in ("上一个","下一个"):
                continue
            if self.trace_role and title in ("改前","改后"):
                continue
            b=ttk.Button(bar,text=title,width=min(width,5) if embedded else width,command=command)
            b.pack(side="left",padx=px(2))
        self.status=label(w,"",12,MUTED)
        self.status.pack(side="bottom",fill="x",padx=px(14),pady=px(1 if embedded else 7))
        canvas=self.canvas=tk.Canvas(w,bg=WHITE,highlightthickness=1,highlightbackground="#D9E1ED",takefocus=True)
        canvas.pack(fill="both",expand=True,padx=px(14))
        canvas.bind("<Configure>",self.resize)
        canvas.bind("<ButtonPress-1>",lambda e:setattr(self,"drag",(e.x,e.y,self.origin)))
        canvas.bind("<B1-Motion>",self.pan)
        canvas.bind("<MouseWheel>",lambda e:self.zoom(1.18 if e.delta>0 else 1/1.18,e.x,e.y))
        canvas.bind("<Double-1>",lambda e:self.focus())
        w.bind("<Escape>",lambda e:w.destroy())
        w.bind("<Left>",lambda e:self.step(-1))
        w.bind("<Right>",lambda e:self.step(1))
        w.bind("<plus>",lambda e:self.zoom(1.25))
        w.bind("<minus>",lambda e:self.zoom(.8))
        if not embedded:
            canvas.focus_set()

    def resize(self,event):
        self.info.configure(wraplength=max(200,event.width-px(28)))
        self.draw()

    def pan(self,e):
        if self.drag and self.current:
            x,y,(a,b)=self.drag
            self.origin=a-(e.x-x)/self.scale,b+(e.y-y)/self.scale
            self.draw()

    def zoom(self,amount,x=None,y=None):
        if not self.current:
            return
        scale=min(px(32),max(.01,self.scale*amount))
        if x is not None:
            a,b=self.origin
            factor=1/self.scale-1/scale
            self.origin=a+(x-self.canvas.winfo_width()/2)*factor,b-(y-self.canvas.winfo_height()/2)*factor
        self.scale=scale
        self.draw()

    def step(self,delta):
        key=object_key(self.rows[self.index])
        n=next(n for n,i in enumerate(self.nav) if object_key(self.rows[i])==key)
        i=self.nav[(n+delta)%len(self.nav)]
        self.select(i)
        self.go(i)

    def focus(self):
        if self.current:
            self.origin=self.current[1]
            self.scale=px(4)
        self.draw()

    def go(self,index,role=None):
        self.index=index
        row=self.rows[index]
        self.role=self.trace_role or role or "after"
        self.current=lookup(self.sheets,row,self.role)
        if not self.current and role is None and not self.trace_role:
            self.role="before"
            self.current=lookup(self.sheets,row,self.role)
        title=self.current[0]["name"] if self.current else "未定位"
        side="改前" if self.role=="before" else "改后"
        self.title.configure(text=f"{side}   /   {row.get('board') or '—'}   /   {title}")
        n=next(n for n,i in enumerate(self.nav,1) if object_key(self.rows[i])==object_key(row))
        self.indicator.configure(text=f"对象 {n} / {len(self.nav)}")
        self.color={"outside":RED,"permitted":TEAL}.get(row["classification"],BLUE)
        tag={"outside":"越界","permitted":"符合许可","derived":"同值显示","observed":"已观测"}[row["classification"]]
        field={"value":"数值","Value":"数值","Supplier Part":"商城料号"}.get(row["field"],row["field"])
        self.info.configure(text=f"{tag}    {caption(row)}   ·   {field}     {text(row['before'])} → {text(row['after'])}",
                            fg=self.color)
        if self.trace_role:
            self.indicator.configure(text=f"路径 {n} / {len(self.nav)}")
            self.info.configure(text=f"端点 {caption(row)}   ·   {row[self.role]}   ·   ← → 逐脚定位，顺序不代表信号方向")
        self.drag=None
        self.focus()

    def fit(self):
        if not self.current:
            return
        sheet=self.current[0]
        points=[part["point"] for part in sheet["parts"].values()]+[p for wire in sheet["wires"] for p in wire]
        x,y=zip(*points)
        self.origin=((max(x)+min(x))/2,(max(y)+min(y))/2)
        self.scale=min(max(1,self.canvas.winfo_width()-px(96))/max(1,max(x)-min(x)),
                       max(1,self.canvas.winfo_height()-px(96))/max(1,max(y)-min(y)),px(4))
        self.draw()

    def draw(self):
        c=self.canvas
        c.delete("all")
        w,h=c.winfo_width(),c.winfo_height()
        if not self.current:
            c.create_text(w/2,h/2,text="此版本没有该对象，或缺少唯一的图页及引脚证据。",fill=MUTED,font=font(14))
            self.status.configure(text="未定位   ·   缺少精确端点坐标，可查看路径其他脚" if self.trace_role else "未定位   ·   可切换改前 / 改后或选择其他对象")
            return
        sheet,point=self.current
        row=self.rows[self.index]
        s=self.scale
        def screen(p):
            return w/2+(p[0]-self.origin[0])*s,h/2-(p[1]-self.origin[1])*s
        def draw_line(points,color,width=1,tag="geometry"):
            coords=[screen(p) for p in points]
            if len(coords)>1:
                c.create_line(*coords,fill=color,width=width,capstyle="round",joinstyle="round",tags=tag)
        step=10*s
        while step<px(20):
            step*=5
        a,b=screen((0,0))
        for value in range(int(a%step),w,max(1,round(step))):
            c.create_line(value,0,value,h,fill="#F0F4FA")
        for value in range(int(b%step),h,max(1,round(step))):
            c.create_line(0,value,w,value,fill="#F0F4FA")
        active={r["ref"] for r in self.rows if r["classification"]=="outside" and r.get("board")==sheet["board"]}
        for wire in sheet["wires"]:
            draw_line(wire,"#348579",max(1,px(2)), "wire")
        for ref,obj in sheet["parts"].items():
            x,y=screen(obj["point"])
            color=self.color if ref==row["ref"] else "#BC473B" if ref in active else "#385984"
            for stroke in obj["strokes"]:
                draw_line(stroke,color,px(2))
            for center,rad in obj["circles"]:
                a,b=screen(center)
                c.create_oval(a-rad*s,b-rad*s,a+rad*s,b+rad*s,outline=color)
            if not obj["strokes"]:
                c.create_rectangle(x-3,y-3,x+3,y+3,outline=color)
            if ref!=row["ref"] and (s>=1.7 or ref in active):
                c.create_text(x+px(5),y-px(12),text=ref,anchor="sw",fill=color,font=font(12,ref in active))
            for number,pin in obj["pins"].items():
                a,b=screen(pin["point"])
                c.create_oval(a-2,b-2,a+2,b+2,fill=color,outline="")
                if ref==row["ref"] and s>=2 and len(obj["pins"])<=20:
                    c.create_text(a+px(5),b-px(3),anchor="sw",text=number,font=font(11,True),fill=INK)
        if self.trace_role:
            for j,other in enumerate(self.rows):
                located=lookup(self.sheets,other,self.role)
                if j!=self.index and located and located[0] is sheet:
                    u,v=screen(located[1])
                    c.create_oval(u-6,v-6,u+6,v+6,outline=BLUE,width=2,tags="path_peer")
                    c.create_text(u,v+px(14),text=f"{j+1} · {caption(other)}",font=font(11,True),fill=BLUE)
        x,y=screen(point)
        radius=px(11 if row.get("pin") else 23)
        c.create_oval(x-radius,y-radius,x+radius,y+radius,outline=self.color,width=px(3),tags="target")
        dx=1 if x<w*0.68 else -1
        dy=-1 if y>h*.25 else 1
        a,b=x+dx*px(54),y+dy*px(55)
        c.create_line(x+dx*radius*.71,y+dy*radius*.71,a,b,fill=self.color,width=px(2))
        tag=c.create_text(a+dx*px(10),b,anchor="w" if dx>0 else "e",text=caption(row),font=font(14,True),fill=WHITE)
        l,t,r,bot=c.bbox(tag)
        rect=c.create_rectangle(l-px(8),t-px(4),r+px(8),bot+px(4),fill=self.color,outline="")
        c.tag_lower(rect,tag)
        if self.embedded:
            self.status.configure(text=f"({point[0]:g}, {point[1]:g})  ·  滚轮缩放 / 拖动  ·  简化符号与连线，仅定位")
            return
        self.status.configure(text=f"原图坐标 ({point[0]:g}, {point[1]:g})   ·   滚轮缩放 / 拖动 / ← → 切换   ·   简化符号与连线，仅定位")
