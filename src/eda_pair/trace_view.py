"""Pin-level path browser on top of the sealed schematic evidence."""
import tkinter as tk
from tkinter import ttk

from .net_trace import LIMITS, delta_text, boundaries, route_kind, connection_text, name_text
from .sheet_view import SheetView
from .theme import BG, BLUE, INK, MUTED, RED, TEXT, WHITE, font, px, label


class TraceView:
    def __init__(self,parent,bundle,index,role):
        self.bundle=bundle
        self.viewer=None
        self.rows=[]
        self.entries=[]
        w=self.window=tk.Toplevel(parent)
        w.transient(parent)
        w.geometry(f"{min(px(965),w.winfo_screenwidth()-60)}x{min(px(665),w.winfo_screenheight()-90)}")
        w.title("网络追踪  ·  仅原理图")
        w.configure(bg=BG,padx=px(16),pady=px(14))
        w.minsize(px(550),px(460))
        w.bind("<Escape>",lambda event:w.destroy())
        bar=tk.Frame(w,bg=BG)
        bar.pack(fill="x")
        label(bar,"网络追踪",20,INK,True).pack(side="left")
        self.pick=ttk.Combobox(bar,state="readonly",font=font(14),width=10,
            values=[g["board"]+"   /   "+g["ref"] for g in bundle["objects"]])
        self.pick.pack(side="left",expand=True,fill="x",padx=px(12))
        self.pick.current(index)
        self.pick.bind("<<ComboboxSelected>>",self.refresh)
        self.role=tk.StringVar(w,value=role)
        self.switch={}
        for value,text in (("before","改前"),("after","改后")):
            button=ttk.Radiobutton(bar,text=text,value=value,variable=self.role,command=self.refresh)
            button.pack(side="left",padx=px(4))
            self.switch[value]=button
        self.hint=label(w,LIMITS,12,MUTED,justify="left",wraplength=px(470))
        self.hint.pack(fill="x",pady=px(8))
        summary=tk.Frame(w,bg=WHITE)
        summary.pack(fill="x")
        scrollbar=ttk.Scrollbar(summary)
        scrollbar.pack(side="right",fill="y")
        self.summary=tk.Text(summary,bg=WHITE,fg=INK,height=5,font=font(14),wrap="word",bd=0,padx=px(12),
                             pady=px(7),yscrollcommand=scrollbar.set)
        self.summary.pack(fill="x")
        self.summary.tag_configure("change",foreground=RED,font=font(14,True))
        self.summary.tag_configure("stop",foreground=MUTED,font=font(13))
        scrollbar.configure(command=self.summary.yview)
        self.count=label(w,"",14,INK,True)
        self.count.pack(fill="x",pady=px(8))
        footer=tk.Frame(w,bg=BG)
        footer.pack(side="bottom",fill="x",pady=(px(7),0))
        self.open=ttk.Button(footer,text="沿路径定位",command=self.jump,style="Action.TButton")
        self.open.pack(side="right")
        self.path=label(footer,"",13,BLUE,True,justify="left",wraplength=px(355))
        self.path.pack(side="left",fill="x",expand=True)
        def resize(e):
            if e.widget==w:
                self.hint.configure(wraplength=max(200,e.width-px(40)))
                self.path.configure(wraplength=max(220,e.width-px(210)))
        w.bind("<Configure>",resize)
        frame=tk.Frame(w,bg=WHITE)
        frame.pack(fill="both",expand=True)
        frame.columnconfigure(0,weight=1)
        frame.rowconfigure(0,weight=1)
        keys=("kind","start","network","end","page")
        self.table=ttk.Treeview(frame,columns=keys,show="headings",height=5,selectmode="browse")
        for key,title,width in zip(keys,("关系","起点","终点网络","关联引脚","所在图页"),(142,90,145,164,162)):
            self.table.heading(key,text=title,anchor="w")
            self.table.column(key,width=px(width),minwidth=px(width),anchor="w")
        self.table.grid(row=0,column=0,sticky="nsew")
        vertical=ttk.Scrollbar(frame,command=self.table.yview)
        vertical.grid(row=0,column=1,sticky="ns")
        horizontal=ttk.Scrollbar(frame,orient="horizontal",command=self.table.xview)
        horizontal.grid(row=1,column=0,sticky="ew")
        self.table.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        self.table.tag_configure("link",foreground=BLUE)
        self.table.bind("<<TreeviewSelect>>",self.detail)
        self.table.bind("<Return>",self.jump)
        self.table.bind("<Double-1>",self.jump)
        self.refresh()

    def close_map(self):
        if self.viewer and self.viewer.window.winfo_exists():
            self.viewer.window.destroy()
        self.viewer=None

    def refresh(self,*_):
        self.close_map()
        self.table.delete(*self.table.get_children())
        self.entries=[]
        g=self.bundle["objects"][self.pick.current()]
        self.board=g["board"]
        data=self.bundle["traces"][self.board,g["ref"]]
        text=self.summary
        text.configure(state="normal")
        text.delete("1.0","end")
        if data["status"]=="no_seed":
            text.insert("end","此板仅有许可目标或其他字段差异，未发现可追踪的引脚或改值。")
        elif data["status"]!="scoped":
            text.insert("end","缺少对应引脚，未验证。")
        role=self.role.get()
        for pin in data["pins"]:
            text.insert("end",delta_text(pin)+"\n","change" if pin["delta"] not in ("stable","unverified") else "")
            item=pin[role]
            note=boundaries(item)
            if note:
                text.insert("end",note+"\n","stop")
            for path in item["paths"]:
                a,b=path["nodes"][0],path["nodes"][-1]
                self.entries.append(path)
                self.table.insert("","end",values=(route_kind(path),name_text(a),b["net"],name_text(b),b["page"]),
                                  tags=("link",) if path["depth"] else ())
        if data["omitted"]:
            text.insert("end",f"另有 {data['omitted']} 脚超出追踪上限。","stop")
        text.configure(state="disabled")
        direct=sum(p["depth"]==0 for p in self.entries)
        self.count.configure(text=("改前" if role=="before" else "改后")+
            f"　直接同网 {direct} 条　·　经电阻候选 {len(self.entries)-direct} 条")
        if self.entries:
            node=self.table.get_children()[0]
            self.table.selection_set(node)
            self.table.focus(node)
        self.detail()

    def selected(self):
        sel=self.table.selection()
        return self.entries[self.table.index(sel[0])] if sel else None

    def detail(self,*_):
        row=self.selected()
        self.path.configure(text=connection_text(row["nodes"]) if row else "此侧没有可展开路径，请查看上方说明。")
        self.open.configure(state="normal" if row and self.bundle["sheets"] else "disabled")

    def jump(self,event=None):
        if event is not None and getattr(event,"num",None)==1:
            node=self.table.identify_row(event.y)
            if not node:
                return
            self.table.selection_set(node)
        path=self.selected()
        if not path or not self.bundle["sheets"]:
            return
        self.close_map()
        side=self.role.get()
        rows=[dict(board=self.board,ref=p["ref"],pin=p["pin"],page=p["page"],field="网络",
                   before=p["net"] if side=="before" else None,after=p["net"] if side=="after" else None,
                   traceRole=side,classification="observed") for p in path["nodes"]]
        self.viewer=SheetView(self.window,rows,self.bundle["sheets"],lambda i:None)
        self.viewer.go(0,side)
