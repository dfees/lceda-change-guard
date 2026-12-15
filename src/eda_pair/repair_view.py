"""Read-only follow-up on an existing blocked comparison."""
import tkinter as tk
from tkinter import ttk, filedialog
from .repair import issues, lines, verify, export, AREAS
from .theme import BG, INK, BLUE, WHITE, font


class RepairView:
    def __init__(self, pane):
        self.pane = pane
        self.result = None
        w = self.window = tk.Toplevel(pane.app.window)
        w.title("修复建议与复验 · 只读")
        w.configure(bg=BG, padx=14, pady=14)
        w.geometry("800x570")
        w.minsize(540,400)
        self.items = list(issues(pane.last).values())
        self.rows = ttk.Combobox(w, state="readonly", values=[
            f'{r["board"]} / {r["ref"]} {r.get("pin") or ""} · {AREAS[r["area"]]} / {r["field"]}'
            for r in (v["row"] for v in self.items)])
        self.rows.pack(fill="x")
        self.rows.bind("<<ComboboxSelected>>", self.suggest)
        self.advice = tk.Label(w, bg=BG, fg=BLUE, font=font(14), anchor="w", justify="left", wraplength=480)
        self.advice.pack(fill="x", pady=6)
        self.locate = ttk.Button(w,text="在原图定位选中项",command=self.jump)
        self.locate.pack(anchor="w")
        if not pane.last.get("_sheets") or not self.items:
            self.locate.configure(state="disabled")
        if self.items:
            self.rows.current(0)
            self.suggest()
        else:
            self.advice.configure(text="未定位到具体越界字段，请先核对拦截原因。")
        tk.Label(w, text="先用同一基线和许可比较修订版，再填入该次记录号。复验不启动 EDA。",bg=BG,
                 fg=INK,wraplength=485,justify="left").pack(anchor="w",pady=8)
        row = ttk.Frame(w)
        row.pack(fill="x")
        self.path, self.tag = tk.StringVar(w), tk.StringVar(w)
        ttk.Button(row,text="选修订版",command=self.pick).pack(side="left")
        ttk.Entry(row,textvariable=self.path,width=10).pack(side="left",expand=True,fill="x")
        ttk.Label(row,text=" 记录号 ").pack(side="left")
        ttk.Entry(row,textvariable=self.tag,width=15).pack(side="left")
        self.run = ttk.Button(row,text="复验",command=self.submit)
        self.run.pack(side="left")
        self.save = ttk.Button(w,text="导出本地对照报告",command=self.write,state="disabled")
        self.save.pack(anchor="w",pady=6)
        box = ttk.Frame(w)
        box.pack(expand=True,fill="both")
        bar = ttk.Scrollbar(box)
        bar.pack(side="right",fill="y")
        self.body = tk.Text(box,wrap="char",fg=INK,bg=WHITE,font=font(14),padx=12,pady=10,
                            yscrollcommand=bar.set,spacing3=5)
        self.body.pack(expand=True,fill="both")
        bar.configure(command=self.body.yview)
        self.serial = 0
        for var in (self.path,self.tag):
            var.trace_add("write",self.reset)
        self.reset()

    def suggest(self,*_):
        self.advice.configure(text=self.items[self.rows.current()]["advice"])

    def jump(self):
        row = self.items[self.rows.current()]["row"]
        self.pane.select_row(self.pane.visible.index(row))
        self.pane.open_sheet()

    def pick(self):
        name = filedialog.askopenfilename(parent=self.window,filetypes=[("完整工程","*.eprj3")])
        if name:
            self.path.set(name)

    def show(self,text):
        self.body.configure(state="normal")
        self.body.delete("1.0","end")
        self.body.insert("end",text)
        self.body.configure(state="disabled")

    def reset(self,*_):
        self.serial += 1
        self.result = None
        self.save.configure(state="disabled")
        self.show("未复验。请保留问题版及基线原路径。修订版需使用独立目录。")

    def request(self):
        return (*self.pane.inputs()[:2],self.path.get().strip(),self.pane.last["run"],self.tag.get().strip())

    def submit(self):
        if self.pane.app.busy:
            return
        self.reset()
        args = self.request()
        serial = self.serial
        self.show("正在核对两份记录及三版输入…")
        def done(data,error):
            if not self.window.winfo_exists() or serial != self.serial:
                return
            if error or not data:
                self.show("未验证。请检查记录号、工程原路径、基线哈希和许可是否一致。")
                return
            self.result = data
            self.show("\n\n".join(lines(data)))
            self.save.configure(state="normal")
        self.pane.app.start(lambda:verify(*args),done,"正在复验原理图改动…")

    def write(self):
        if self.pane.app.busy or not self.result:
            return
        args, result, serial = self.request(), self.result, self.serial
        def generate():
            verified = verify(*args)
            if verified != result:
                raise ValueError()
            return verified
        def done(data,error):
            if not self.window.winfo_exists() or serial != self.serial:
                return
            if error or data != result:
                self.reset()
                self.show("未验证。记录已变化或无法核对，请重新采集。")
                return
            try:
                name = export(data)
            except Exception:
                self.show("报告未保存，请检查本地 reports 目录。")
                return
            self.show("已保存 reports/" + name + "\n\n" + "\n\n".join(lines(data)))
        self.pane.app.start(generate,done,"正在复核导出证据…")
