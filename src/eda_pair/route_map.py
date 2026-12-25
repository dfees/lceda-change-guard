"""Scrollable Tk path diagram. No inferred direction or CAD edits."""
import tkinter as tk
from tkinter import ttk
from . import graph, net_trace
from .sheet_view import SheetView
from .theme import BG, BLUE, INK, WHITE, MUTED, LINE, PALE, RED, ROSE, font, label, px


def start(ask):
    pane = ask.panel.pane
    if pane.app.busy or ask.current is None or not pane.last:
        return
    if ask.map and ask.map.window.winfo_exists():
        ask.map.window.lift()
        return
    view = ask.panel.view
    serial, version, index = ask.serial, pane.version, ask.current
    ask.graph_button.configure(state="disabled")

    def done(data, error):
        if version != pane.version or not ask.window.winfo_exists():
            return
        if error:
            pane.invalidate()
            pane.message.configure(text="路径取证无法复核，请重新采集。")
            pane.app.status.set("关系图未验证")
            return
        if serial != ask.serial:
            pane.app.status.set("已更换问题，关系图已丢弃")
            return
        ask.graph_button.configure(state="normal")
        if not data:
            ask.draw([("未验证", "请选择包含引脚或器件变化的排查项。")])
            return
        ask.map = RouteMap(ask.window, *data)
        pane.app.status.set("历史原理图路径 · 未写入工程")

    pane.app.start(lambda: graph.load(view.args, view.bundle["binding"], index), done,
                   "正在核对原理图与引脚身份…")


class RouteMap:
    def __init__(self, parent, objects, sheets):
        self.objects, self.sheets = objects, sheets
        self.viewer = None
        w = self.window = tk.Toplevel(parent, bg=BG)
        w.title("立创智检 · 传播关系图")
        w.geometry(f"{min(px(960),w.winfo_screenwidth()-60)}x{min(px(680),w.winfo_screenheight()-84)}")
        w.minsize(px(510), px(390))
        w.bind("<Escape>", lambda _: w.destroy())
        top = tk.Frame(w, bg="#122540", padx=px(14), pady=px(12))
        top.pack(fill="x")
        label(top, "传播关系图", 17, WHITE, True).pack(side="left")
        label(top, "历史原理图    /    未推断信号方向", 12, "#C6DCFF").pack(side="right")
        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=px(12), pady=px(9))
        self.pick = ttk.Combobox(bar, state="readonly", width=16,
                                 values=[f"{b} / {r}" for (b,r), _ in objects])
        self.pick.current(0)
        self.pick.pack(side="left")
        self.pick.bind("<<ComboboxSelected>>", lambda _: self.draw())
        self.role = tk.StringVar(w, value="after")
        self.switch = {}
        for key, title in (("before","改前"), ("after","改后")):
            btn = ttk.Radiobutton(bar, text=title, variable=self.role, value=key, command=self.draw)
            btn.pack(side="left", padx=px(7))
            self.switch[key] = btn
        self.count = label(bar, "", 12, BLUE, True)
        self.count.pack(side="right")
        label(w, "蓝色起点   ·   红色变更   ·   紫色跨页   ·   虚线经电阻    /    点击节点查看原图",
              12, MUTED).pack(anchor="w", padx=px(14), pady=px(4))
        self.note = label(w, "", 12, INK, wraplength=px(460), justify="left")
        self.note.pack(side="bottom", fill="x", padx=px(14), pady=px(7))
        frame = tk.Frame(w, bg=WHITE)
        frame.pack(fill="both", expand=True, padx=px(12))
        c = self.canvas = tk.Canvas(frame, bg=WHITE, highlightthickness=0, takefocus=True)
        for orient, side, axis in (("horizontal","bottom","x"), ("vertical","right","y")):
            scroll = ttk.Scrollbar(frame, orient=orient, command=getattr(c, axis+"view"))
            scroll.pack(side=side, fill=axis)
            c.configure(**{axis+"scrollcommand":scroll.set})
        c.pack(fill="both", expand=True)
        c.bind("<MouseWheel>", lambda e:c.yview_scroll(-1 if e.delta>0 else 1,"units"))
        c.bind("<Shift-MouseWheel>", lambda e:c.xview_scroll(-1 if e.delta>0 else 1,"units"))
        c.bind("<Configure>", lambda e:self.note.configure(wraplength=max(220,e.width-10)))
        c.bind("<Key-Right>", lambda _:self.move(1))
        c.bind("<Key-Left>", lambda _:self.move(-1))
        c.bind("<Return>", lambda _:self.open(self.index))
        c.focus_set()
        self.draw()

    def draw(self):
        self.close_sheet()
        (board, ref), trace = self.objects[self.pick.current()]
        role = self.role.get()
        paths, stops = graph.lanes(trace, role)
        self.count.configure(text=f"{len(paths)} 条路径   ·   {sum(p['changed'] for p in paths)} 条变化")
        c = self.canvas
        c.delete("all")
        self.targets = []
        self.index = 0
        for i, path in enumerate(paths):
            rows = graph.rows(board, path, role)
            y = px(52 + i*100)
            color = RED if path["changed"] else MUTED
            c.create_text(px(55), y-px(10), text=path["tag"], font=font(13,True), fill=color)
            if path["crossPage"]:
                c.create_text(px(55), y+px(12), text="跨页", font=font(12,True), fill="#7442AF")
            for j, n in enumerate(path["nodes"]):
                x = px(170 + j*258)
                if j:
                    resistor = j % 2 == 0
                    c.create_line(x-px(193), y, x-px(65), y, fill=color, width=2,
                                  dash=(5,4) if resistor else ())
                    caption = "经 " + n["ref"] if resistor else n["net"]
                    c.create_text(x-px(129), y-px(15), text=caption[:15], font=font(12), fill=color)
                tag = "point"+str(len(self.targets))
                fill, fg = (BLUE,WHITE) if not j else (ROSE,RED) if path["changed"] else (PALE,INK)
                box = (x-px(65), y-px(32), x+px(65), y+px(32))
                c.create_rectangle(*box, fill=fill, outline=LINE, tags=tag)
                c.create_text(x, y-px(10), text=net_trace.label(n)[:16], fill=fg, font=font(14,True), tags=tag)
                c.create_text(x, y+px(13), text=n["page"][:15], fill=fg, font=font(12), tags=tag)
                c.tag_bind(tag, "<Button-1>", lambda e,k=len(self.targets):self.open(k))
                c.tag_bind(tag,"<Enter>",lambda e:c.configure(cursor="hand2"))
                c.tag_bind(tag,"<Leave>",lambda e:c.configure(cursor=""))
                self.targets.append((rows,j,box))
            c.create_line(px(16),y+px(48),px(840),y+px(48),fill=LINE)
        if not paths:
            c.create_text(px(18),px(35),anchor="w",text="没有可展开的路径，请核对取证范围。",fill=MUTED,font=font(14))
        self.region = (0,0,c.bbox("all")[2]+px(20),c.bbox("all")[3]+px(12))
        c.configure(scrollregion=self.region)
        c.xview_moveto(0)
        c.yview_moveto(0)
        self.note.configure(text="。".join(stops[:2]) or "左右键选择，回车定位。仅供排查，未验证实际故障。")

    def move(self, delta):
        if not self.targets:
            return
        self.index = (self.index+delta)%len(self.targets)
        rows, j, box = self.targets[self.index]
        c = self.canvas
        c.delete("cursor")
        c.create_rectangle(*box,outline="#DA8600",width=3,tags="cursor")
        c.tag_bind("cursor","<Button-1>",lambda _:self.open(self.index))
        c.xview_moveto(max(0,box[0]-px(90))/self.region[2])
        c.yview_moveto(max(0,box[1]-px(60))/self.region[3])
        r = rows[j]
        self.note.configure(text=f"{r['ref']}.{r['pin']}   /   {r['page']}   /   {r[self.role.get()]}")

    def close_sheet(self):
        if self.viewer and self.viewer.window.winfo_exists():
            self.viewer.window.destroy()
        self.viewer = None

    def open(self, index):
        if not self.targets:
            return
        self.index = index
        self.move(0)
        rows, j, _ = self.targets[index]
        self.close_sheet()
        if not graph.can_open(self.sheets, rows[j]):
            self.note.configure(text="图页、引脚或网名无法唯一对应，已停止定位。")
            return
        self.viewer = SheetView(self.window,rows,self.sheets,lambda _:None)
        self.viewer.go(j)
