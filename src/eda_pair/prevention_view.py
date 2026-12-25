"""Selection never grants permission or executes a review."""
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from . import prevention
from .theme import BG, INK, WHITE, font, label, px


def summary(data):
    if not data:
        return "预警未验证 · 请检查本机履历与原始记录"
    source = f"履历 {data['total']} 版" if data["total"] > 1 else "仅本次 · 无匹配履历"
    return f"{source}　风险提示 {len(data['alerts'])} 条　可选保护 {len(data['offers'])} 项"


class Suggestions:
    def __init__(self, view, args, shown):
        self.view, self.args, self.shown = view, args, shown
        self.accepted = view.result
        w = self.window = tk.Toplevel(view.window, bg=BG, padx=px(16), pady=px(12))
        w.title("下一轮保护建议 · 只读")
        w.geometry(f"{min(px(840), w.winfo_screenwidth()-60)}x{min(px(610), w.winfo_screenheight()-80)}")
        w.minsize(px(530), px(440))
        w.bind("<Escape>", lambda _: w.destroy())
        label(w, summary(shown), 16, INK, True).pack(anchor="w")
        label(w, "按手动加入顺序统计。要求复发不等于同一故障，缺证与未映射项请人工核对。",
              12, INK, wraplength=px(490), justify="left").pack(anchor="w", pady=px(6))
        footer = tk.Frame(w, bg=BG)
        footer.pack(side="bottom", fill="x", pady=px(8))
        self.apply = ttk.Button(footer, text="加入草稿并预览", style="Action.TButton",
                                command=self.adopt, state="disabled")
        self.apply.pack(side="right")
        ttk.Button(footer, text="取消", command=w.destroy).pack(side="right", padx=px(4))
        self.note = label(footer, "未勾选 · 不会自动验收", 12, INK, wraplength=px(235), justify="left")
        self.note.pack(side="left")
        alerts = ScrolledText(w, font=font(13), bg=WHITE, fg=INK, height=6, wrap="char",
                              padx=px(10), pady=px(6), relief="flat")
        alerts.pack(fill="x")
        alerts.insert("end", "\n".join(shown["alerts"]) or "未发现清单条目不符或缺证，仍需核查清单外变化。")
        alerts.insert("end", f"\n未映射的清单外字段 {shown['unmapped']} 个。仅提供能从原版核实的保护项。")
        alerts.configure(state="disabled")
        label(w, "选择下一轮要补充的检查 · 可多选，空格切换", 14, INK, True).pack(anchor="w", pady=px(8))
        frame = tk.Frame(w, bg=BG)
        frame.pack(fill="both", expand=True)
        bar = ttk.Scrollbar(frame)
        bar.pack(side="right", fill="y")
        self.listbox = tk.Listbox(frame, selectmode="multiple", exportselection=False, relief="flat",
                                  font=font(14), bg=WHITE, fg=INK, yscrollcommand=bar.set)
        bar.configure(command=self.listbox.yview)
        self.listbox.pack(fill="both", expand=True)
        for opt in shown["offers"]:
            versions = opt["versions"]
            self.listbox.insert("end", f"  {opt['clause']}　·　{len(versions)} 版出现清单外变化，最近第 {versions[-1]} 版")
        self.listbox.bind("<<ListboxSelect>>", self.select)
        self.listbox.focus_set()
        self.detail = ScrolledText(w, height=3, wrap="char", font=font(13), relief="flat", bg=WHITE, fg=INK)
        self.detail.pack(fill="x", pady=px(5))
        self.select()

    def select(self, *_):
        chosen = self.listbox.curselection()
        count = len(chosen)
        room = 20 - len(self.accepted["items"])
        self.note.configure(text=f"已选 {count} 项 · 还可补充 {room} 项")
        self.apply.configure(state="normal" if 0 < count <= room else "disabled")
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        for i in chosen:
            option = self.shown["offers"][i]
            self.detail.insert("end", option["clause"] + " ← " + "、".join(option["reasons"]) + "\n")
        if not count:
            self.detail.insert("end", "选择后查看触发字段。原许可保持不变。" if self.shown["offers"]
                               else "暂无可补充项。已有保护项、改值冲突与无法定位的对象不会自动加入。")
        self.detail.configure(state="disabled")

    def adopt(self):
        view = self.view
        app = view.pane.app
        if app.busy or view.result is not self.accepted:
            return
        chosen = self.listbox.curselection()
        if not chosen:
            return
        self.listbox.configure(state="disabled")
        self.apply.configure(state="disabled")
        self.note.configure(text="核对履历与原件…")

        def done(text, error):
            if not self.window.winfo_exists():
                app.status.set("已取消，未改草稿")
                return
            view.edit(None)
            if (error or not text or view.result is not self.accepted or
                    view.input.get("1.0", "end-1c") != self.args[3]):
                self.window.destroy()
                view.clear()
                view.state.configure(text="未采用，请重新预览核对")
                app.status.set("清单、取证或履历无法复核，未添加建议")
                return
            self.window.destroy()
            view.input.delete("1.0", "end")
            view.input.insert("1.0", text)
            view.edit(None)
            view.audit("preview")

        app.start(lambda: prevention.revalidate(self.args, self.accepted, self.shown, chosen),
                  done, "仅复核保护建议，不写回工程…")
