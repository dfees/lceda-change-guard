"""Read-only follow-up on an existing blocked comparison."""
import tkinter as tk
from tkinter import ttk, filedialog
from .repair import issues, lines, AREAS
from . import multi_closure, review_history
from .repair import export_lines
from .closure import examine, overview
from .theme import BG, INK, BLUE, WHITE, font


class RepairView:
    def __init__(self, pane, checklist=None):
        self.checklist = checklist
        self.pane = pane
        self.result = None
        w = self.window = tk.Toplevel(checklist.window if checklist else pane.app.window)
        w.title("多项清单复验 · 只读" if checklist else "修复建议与复验 · 只读")
        w.configure(bg=BG, padx=14, pady=14)
        w.geometry("880x650")
        w.minsize(590,430)
        if checklist:
            self.text = checklist.input.get("1.0", "end-1c")
            self.accepted = checklist.result
            tk.Label(w, text=f"已锁定 {len(self.accepted['items'])} 项要求  /  修改清单需重新预览验收",
                     font=font(16, True), fg=INK, bg=BG).pack(anchor="w")
        else:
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
        tk.Label(w, text="选独立修订版，沿用原版与原许可。采集将启动离线 EDA，只读检查原理图。",bg=BG,
                 fg=INK,wraplength=690,justify="left").pack(anchor="w",pady=8)
        row = ttk.Frame(w)
        row.pack(fill="x")
        self.path, self.tag = tk.StringVar(w), tk.StringVar(w)
        ttk.Button(row,text="选修订版",command=self.pick).pack(side="left")
        ttk.Entry(row,textvariable=self.path,width=10).pack(side="left",expand=True,fill="x")
        self.capture = ttk.Button(row, text="采集并复验", style="Action.TButton",
                                  command=lambda: self.submit(True))
        self.capture.pack(side="right")
        row = ttk.Frame(w)
        row.pack(fill="x", pady=5)
        ttk.Label(row,text="已有记录号 ").pack(side="left")
        ttk.Entry(row,textvariable=self.tag,width=15).pack(side="left")
        self.run = ttk.Button(row,text="历史复核",command=self.submit)
        self.run.pack(side="left")
        self.save = ttk.Button(row,text="导出详报 · 勿外发",command=self.write,state="disabled")
        self.save.pack(side="right")
        self.history_buttons = []
        if checklist:
            strip = tk.Frame(w, bg=BG)
            strip.pack(fill="x", pady=4)
            for title, action in (("查看履历", "history"), ("加入履历", "append"), ("返回本次", "current")):
                button = ttk.Button(strip, text=title, command=lambda k=action: self.write(k))
                button.pack(side="left", padx=2)
                self.history_buttons.append(button)
            tk.Label(strip, text="按修订顺序加入 · 仅本机摘要", bg=BG, fg=INK, font=font(12)).pack(side="left")
            self.history, self.append, self.current = self.history_buttons
            self.save.configure(text="导出本次详报")
        box = ttk.Frame(w)
        box.pack(expand=True,fill="both")
        bar = ttk.Scrollbar(box)
        bar.pack(side="right",fill="y")
        self.body = tk.Text(box,wrap="char",fg=INK,bg=WHITE,font=font(14),padx=12,pady=10,
                            yscrollcommand=bar.set,spacing3=5)
        self.body.pack(expand=True,fill="both")
        bar.configure(command=self.body.yview)
        self.serial = 0
        self.path.trace_add("write", lambda *_: self.tag.set(""))
        self.tag.trace_add("write",self.reset)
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
        for button in self.history_buttons:
            button.configure(state="disabled")
        self.show("未复验。请保留问题版及基线原路径。修订版需使用独立目录。")

    def request(self):
        return (*self.pane.inputs()[:2],self.path.get().strip(),self.pane.last["run"],self.tag.get().strip())

    def evaluate(self, args, selected, capture=None):
        if self.checklist:
            return multi_closure.follow(args, selected, capture, self.text, self.accepted)
        return examine(args, selected, capture)

    def content(self, data):
        if self.checklist:
            return multi_closure.lines(data, self.fresh)
        return lines(data, overview(data, self.fresh))

    def submit(self, fresh=False):
        if self.pane.app.busy:
            return
        from .pair_pane import invoke
        if fresh:
            self.tag.set("")
        self.reset()
        args = self.request()
        if not args[2] or (not fresh and not args[-1]):
            self.show("未验证。请选择修订版。仅历史复核需要记录号。")
            return
        selected = self.pane.last
        serial = self.serial
        self.show("正在检查三版目录并采集修订版，请勿移动文件…" if fresh else "正在核对两份记录及三版输入…")
        def done(data,error):
            if not self.window.winfo_exists() or serial != self.serial:
                return
            if error or not data:
                self.show("未验证。请核对三版独立工程目录、原版哈希和许可。" +
                          ("检查离线 EDA 是否可用。" if fresh else "请检查记录号。"))
                return
            if fresh:
                self.tag.set(data["runs"][1])
            self.fresh = fresh
            self.result = data
            self.show("\n\n".join(self.content(data)))
            self.save.configure(state="normal")
            for button in self.history_buttons:
                button.configure(state="normal")
        self.pane.app.start(lambda: self.evaluate(args, selected, invoke if fresh else None), done,
                            "正在采集并复验…" if fresh else "历史复验 · 不启动 EDA")

    def write(self, action="export"):
        if self.pane.app.busy or not self.result:
            return
        args, result, serial = self.request(), self.result, self.serial
        selected = self.pane.last
        def generate():
            verified = self.evaluate(args, selected)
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
            if action == "current":
                self.show("\n\n".join(self.content(data)))
                return
            if action in ("history", "append"):
                try:
                    content = review_history.history(data, append=action == "append")
                except Exception:
                    self.show("履历未验证。请检查本机 reports/history 目录、摘要完整性及版本冲突。")
                    return
                self.show("\n\n".join(content))
                return
            try:
                name = export_lines(self.content(data))
            except Exception:
                self.show("报告未保存，请检查本地 reports 目录。")
                return
            self.show("已保存 reports/" + name + "\n\n" + "\n\n".join(self.content(data)))
        self.pane.app.start(generate,done,"正在复核清单与来源记录…")
