"""Desktop preview and explicit, rechecked export. No project edits."""
import os
import tkinter as tk
from datetime import datetime, timedelta, timezone
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from eda_snapshot.client import ReadError
from . import report_center
from .native import c, require
from .theme import BG, INK, WHITE, font, label, px


def start(panel):
    if panel.pane.app.busy or not panel.pane.last:
        return
    if panel.center and panel.center.window.winfo_exists():
        panel.center.window.lift()
        return
    panel.center = Center(panel)
    panel.center.refresh()


class Center:
    def __init__(self, panel):
        self.panel = panel
        self.pane = panel.pane
        self.version = self.pane.version
        self.history = panel.history
        self.preview = self.path = None
        self.stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
        w = self.window = tk.Toplevel(panel.window, bg=BG)
        w.title("立创智检  ·  审查报告中心")
        w.geometry(f"{min(px(850), w.winfo_screenwidth()-60)}x{min(px(645), w.winfo_screenheight()-80)}")
        w.minsize(px(520), px(395))
        w.bind("<Escape>", lambda _: w.destroy())
        bar = tk.Frame(w, bg="#122540", padx=px(18), pady=px(15))
        bar.pack(fill="x")
        label(bar, "审查报告中心", 18, WHITE, True).pack(side="left")
        label(bar, "只读复核    /    离线 HTML", 13, "#C6DCFF", True).pack(side="right")
        row = tk.Frame(w, bg=BG)
        row.pack(fill="x", padx=px(16), pady=px(10))
        from .studio import Choices
        self.mode = Choices(row, (("brief", "脱敏摘要"), ("local", "本机详报 · 含工程信息")),
                            "brief", lambda _: self.show())
        self.mode.pack(side="left")
        self.choices = self.mode.buttons
        self.notice = label(w, "", 13, INK, True)
        self.notice.pack(anchor="w", padx=px(20))
        footer = tk.Frame(w, bg=BG)
        footer.pack(side="bottom", fill="x", padx=px(16), pady=px(12))
        self.export = ttk.Button(footer, text="保存摘要", style="Action.TButton", command=lambda: self.refresh(True), state="disabled")
        self.export.pack(side="right")
        self.folder = ttk.Button(footer, text="报告目录", command=self.reveal, state="disabled")
        self.folder.pack(side="right", padx=px(5))
        self.note = label(footer, "正在复核证据…", 12, INK)
        self.note.pack(side="left")
        self.text = ScrolledText(w, bg=WHITE, fg=INK, relief="flat", wrap="word", state="disabled",
                                 font=font(14), padx=px(18), pady=px(16))
        self.text.pack(fill="both", expand=True, padx=px(16), pady=px(9))
        self.text.tag_configure("title", font=font(18, True), foreground="#174B80")

    def show(self):
        key = self.mode.selected
        self.folder.configure(state="disabled")
        self.path = None
        local = key == "local"
        self.notice.configure(text="仅限本机 · 导出附定位图与网络路径，请勿外发" if local else
                              "仅含统计和结论 · 不含位号、图纸、路径和对话原文",
                              fg="#984600" if local else "#175F75")
        if self.preview:
            self.note.configure(text="内容预览 · 尚未导出")
            self.export.configure(state="normal", text="保存本机详报" if local else "保存摘要")
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("end", self.preview[key][0])
            self.text.tag_add("title", "1.0", "1.end")
            self.text.configure(state="disabled")
            self.text.yview_moveto(0)

    def refresh(self, saving=False):
        if self.pane.app.busy:
            return
        mode = self.mode.selected
        self.export.configure(state="disabled")
        self.folder.configure(state="disabled")
        for button in self.choices.values():
            button.configure(state="disabled")
        args = self.panel.view.args
        binding = self.panel.view.bundle["binding"]
        answers = dict(self.history["answers"]) if self.history else {}
        self.note.configure(text="正在复核证据…")

        def done(data, error):
            if not self.window.winfo_exists():
                self.pane.app.status.set("预览已关闭，未导出")
                return
            if (error or not data or self.version != self.pane.version or self.history is not self.panel.history
                    or (saving and data != self.preview)):
                self.window.destroy()
                self.pane.app.status.set("报告未生成，请重新核对证据和输入")
                return
            for button in self.choices.values():
                button.configure(state="normal")
            if not saving:
                self.preview = data
                self.show()
                self.pane.app.status.set("预览就绪，未保存")
                return
            self.export.configure(state="normal")
            try:
                self.path = report_center.save(mode, self.preview, data)
            except (OSError, ValueError, RuntimeError, ReadError):
                self.note.configure(text="保存失败，请检查目录权限")
                self.pane.app.status.set("报告未保存")
                return
            self.folder.configure(state="normal")
            self.note.configure(text="已保存  " + self.path.name)
            self.pane.app.status.set("报告仅保存至本机，未发送")

        self.pane.app.start(lambda: report_center.prepare(args, binding, answers, self.stamp),
                            done, "正在核对报告与历史取证…")

    def reveal(self):
        try:
            c.refuse_link(self.path.parent)
            require(self.path.parent.resolve(strict=True) == self.path.parent, "目录变化")
            os.startfile(str(self.path.parent))
        except (OSError, ValueError, RuntimeError, ReadError):
            self.note.configure(text="报告目录不可用")
