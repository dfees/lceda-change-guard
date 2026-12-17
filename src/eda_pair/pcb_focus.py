"""Read-only, same-scale projection of verified component centers."""
import tkinter as tk
from tkinter import ttk
from .pcb_review import FIELDS, RECORDS
from .theme import BG, INK, MUTED, RED, WHITE, font, label, px


def projection(points, targets, width, height, zoom):
    frame = targets if zoom and targets else points
    xs,ys = zip(*frame)
    cx,cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    span = max(max(xs)-min(xs),max(ys)-min(ys))
    if not span and zoom:
        span = max((max(abs(x-cx),abs(y-cy)) for x,y in points), default=0)/4
    scale = min(max(1,width-px(68))/max(max(xs)-min(xs),span/8 or 1),
                max(1,height-px(68))/max(max(ys)-min(ys),span/8 or 1))
    return lambda p: (width/2+(p[0]-cx)*scale,height/2-(p[1]-cy)*scale)


def detail(row, pair):
    field = row["field"]
    if field in RECORDS:
        return (f"{field}  记录 {row['before']} → {row['after']}   "
                f"移除 {row['removed']} / 新增 {row['added']} · 没有器件定位证据")
    def side(part):
        if not part:
            return "不存在"
        x,y = part["point"]
        return f"{part['ref']}  ({x}, {y})  {part['angle']}°  层 {part['layer']}  {part['footprint'][0]}"
    lines = ["前   "+side(pair[0]), "后   "+side(pair[1])]
    if field=="pad":
        def pad(v):
            return f"{v[0]} 脚 · {v[1] or '空网名'}" if v else "无此焊盘"
        lines.insert(0,f"焊盘 {row['padId']}   {pad(row['before'])} → {pad(row['after'])}  ·  仅定位所属器件")
    if field=="footprint":
        lines.append(f"封装 ID   {row['before'][1]} → {row['after'][1]}")
    return "\n".join(lines)


class PcbFocus:
    def __init__(self, parent, result, sides):
        self.result,self.sides = result,sides
        w = self.window = tk.Toplevel(parent,bg=BG)
        w.title("Change Guard  ·  PCB 对照")
        w.geometry(f"{min(px(920),w.winfo_screenwidth()-60)}x{min(px(690),w.winfo_screenheight()-90)}")
        w.minsize(px(490),px(420))
        w.bind("<Escape>",lambda _:w.destroy())
        bar = tk.Frame(w,bg="#172941",padx=px(14),pady=px(10))
        bar.pack(fill="x")
        label(bar,"PCB 对照",18,WHITE,True).pack(side="left")
        label(bar,"取证回放   /   "+result["run"]+"   ·   未写入",12,"#CBDAF1").pack(side="right")
        body = tk.Frame(w,bg=BG)
        body.pack(fill="both",expand=True,padx=px(12),pady=px(8))
        names = [b["board"] for b in result["checked"]]
        names.sort(key=lambda name:not any(r["board"]==name for r in result["rows"]))
        names.extend(result["gaps"])
        row = tk.Frame(body,bg=BG)
        row.pack(fill="x")
        self.guard = None
        self.inspect = ttk.Button(row,text="铜层与禁改区",command=self.open_guard)
        self.inspect.pack(side="right")
        self.zoom = tk.BooleanVar(w)
        self.toggle = ttk.Checkbutton(row,text="局部放大",style="Scope.TCheckbutton",variable=self.zoom,command=self.draw)
        self.toggle.pack(side="right")
        self.state = label(row,"",13,MUTED,True)
        self.state.pack(side="right",padx=px(8))
        self.board = ttk.Combobox(row,values=names,state="readonly",width=14)
        self.board.pack(fill="x",expand=True)
        self.board.bind("<<ComboboxSelected>>",self.select_board)
        block = tk.Frame(body,bg=WHITE)
        self.listing = ttk.Treeview(block,show="tree",height=4,selectmode="browse")
        self.listing.column("#0",width=120)
        scroll = ttk.Scrollbar(block,command=self.listing.yview)
        self.listing.configure(yscrollcommand=scroll.set)
        block.pack(fill="x",pady=px(6))
        scroll.pack(side="right",fill="y")
        self.listing.pack(fill="x",expand=True)
        self.listing.bind("<<TreeviewSelect>>",self.draw)
        label(body,"○ 改前   ● 改后    /    器件中心投影 · 几何结果见铜层与禁改区",12,MUTED).pack(side="bottom",anchor="w")
        self.note = tk.Text(body,height=4,font=font(13),wrap="char",fg=INK,bg=WHITE,
                            padx=px(8),pady=px(4),relief="flat")
        self.note.pack(side="bottom",fill="x",pady=px(5))
        self.canvas = tk.Canvas(body,highlightthickness=0,bg="#13263B",height=1)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",self.draw)
        if names:
            self.board.current(0)
        w.bind("<Configure>",self.resize)
        self.select_board()

    def resize(self,event):
        if event.widget==self.window:
            rows = 2 if event.height < px(560) else 4
            if int(self.listing["height"])!=rows:
                self.listing.configure(height=rows)

    def open_guard(self):
        from .zone_view import ZoneView
        if self.guard and self.guard.window.winfo_exists():
            self.guard.window.lift()
            return
        self.guard = ZoneView(self.window,self.result,self.board.get())

    def select_board(self,*_):
        if self.guard and self.guard.window.winfo_exists():
            self.guard.window.destroy()
        self.guard = None
        name = self.board.get()
        self.listing.delete(*self.listing.get_children())
        self.rows = []
        self.items = [{},{}]
        self.zoom.set(False)
        if name and name not in self.result["gaps"]:
            self.items = [self.sides[k]["boards"][name]["inventory"]["items"] for k in ("before","after")]
            self.rows = [r for r in self.result["rows"] if r["board"]==name]
            count = len(self.rows)
            if not count:
                self.rows = [dict(componentId=k,ref=v["ref"],field="定位")
                             for k,v in sorted(self.items[1].items(),key=lambda x:x[1]["ref"])]
            for i,r in enumerate(self.rows):
                suffix = "  "+str(r["padId"]) if r["field"]=="pad" else ""
                self.listing.insert("","end",iid=str(i),text=f"  {i+1}    {r['ref']}    "
                                    +FIELDS.get(r["field"],r["field"])+suffix)
            self.listing.selection_set("0")
            self.listing.focus("0")
            status = f"本板 {count} 项差异" if count else "本板所查字段未见差异"
            if self.result["gaps"]:
                status += " · 另有板未验证"
            self.state.configure(text=status,fg=RED if count else MUTED)
        else:
            self.state.configure(text="未验证",fg=MUTED)
        self.draw()

    def draw(self,*_):
        c = self.canvas
        c.delete("all")
        sel = self.listing.selection()
        row = self.rows[int(sel[0])] if sel else None
        pair = [items.get(row.get("componentId")) if row else None for items in self.items]
        msg = detail(row,pair) if row else "缺少匹配的 PCB 证据。请勾选附带读取 PCB 后重新采集。"
        self.note.configure(state="normal")
        self.note.delete("1.0","end")
        self.note.insert("end",msg)
        self.note.configure(state="disabled")
        w,h = c.winfo_width(),c.winfo_height()
        targets = [p["point"] for p in pair if p]
        self.toggle.configure(state="normal" if targets else "disabled")
        if not targets:
            c.create_text(w/2,h/2,text="无可核实的器件坐标",font=font(14),fill=WHITE)
            return
        points = [v["point"] for items in self.items for v in items.values()]
        project = projection(points,targets,w,h,self.zoom.get())
        for x,y in map(project,points):
            if 0<=x<=w and 0<=y<=h:
                c.create_oval(x-2,y-2,x+2,y+2,fill="#7891A9",outline="",tags="context")
        a,b = map(project,(targets[0],targets[-1]))
        if a!=b:
            c.create_line(*a,*b,arrow=tk.LAST,width=px(2),fill="#F5BA59",tags="movement")
        if pair[0]:
            x,y = a
            c.create_oval(x-11,y-11,x+11,y+11,outline="#62BFFF",width=3,tags="before")
        x,y = b
        if pair[1]:
            c.create_oval(x-6,y-6,x+6,y+6,fill="#FF9968",outline=WHITE,tags="after")
        c.create_text(x,y-22,text=row["ref"],fill=WHITE,font=font(13,True),tags="target")
