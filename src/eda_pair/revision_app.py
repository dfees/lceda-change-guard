"""Responsive shell for the read-only Change Guard desktop."""
import tkinter as tk
from queue import Empty, Queue
from threading import Thread
from tkinter import ttk

from .pair_pane import PairPane
from .theme import BG, INK, LINE, MUTED, NAVY, TEAL, WHITE, font, icon, label


class RevisionApp:
    def __init__(self, window, error=None):
        self.window = window
        self.queue = Queue()
        self.busy = False
        self.status = tk.StringVar(value="就绪")
        window.title("Change Guard  ·  立创智检")
        width = min(1160, max(640, window.winfo_screenwidth() - 90))
        height = min(830, max(500, window.winfo_screenheight() - 105))
        window.geometry(f"{width}x{height}")
        window.minsize(610, 560)
        window.configure(bg=BG)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(1, weight=1)
        self.styles()

        header = tk.Frame(window, bg=NAVY, height=64)
        header.grid(row=0, column=0, sticky="ew")
        header.pack_propagate(False)
        icon(header, "chip", "#66E3C5", NAVY, 34).pack(side="left", padx=(22, 10))
        label(header, "Change Guard", 21, WHITE, True, "Segoe UI").pack(side="left")
        label(header, "立创智检", 15, "#C3D0DD").pack(side="left", padx=(16, 0))
        label(header, "本机只读", 14, "#CBDFEB").pack(side="right", padx=(7, 24))
        icon(header, "lock", "#79D9C6", NAVY, 20).pack(side="right")

        area = tk.Frame(window, bg=BG, padx=16, pady=10)
        area.grid(row=1, column=0, sticky="nsew")
        self.pair = PairPane(self, area)
        self.environment_error = error
        if error:
            self.pair.message.configure(text=error)
            self.status.set("未验证 · 缺少离线依赖")
            self.pair.compare.configure(state="disabled")
        self.pair.entries["before"].focus_set()
        footer = tk.Frame(window, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        footer.grid(row=2, column=0, sticky="ew")
        tk.Label(footer, textvariable=self.status, fg=INK, bg=WHITE, font=font(13),
                 anchor="w", padx=20, pady=6).pack(side="left")
        label(footer, "只读比较  /  不写回", 12, MUTED).pack(side="right", padx=20)
        window.after(60, self.drain)

    def controls(self):
        state = "disabled" if self.busy or self.environment_error else "normal"
        self.pair.compare.configure(state=state)

    def styles(self):
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure("Treeview", font=font(14), rowheight=29, foreground=INK)
        style.configure("Treeview.Heading", font=font(13, True), foreground=MUTED, background=BG)
        style.configure("TButton", font=font(13), padding=(8, 4))
        style.configure("Vertical.TScrollbar", troughcolor=BG, background="#CAD5DD",
                        bordercolor=BG, arrowcolor=MUTED, gripcount=0, arrowsize=12)
        style.configure("Action.TButton", font=font(14, True), foreground=WHITE, background=TEAL,
                        borderwidth=0, padding=(15, 9), focuscolor=WHITE)
        style.map("Action.TButton", background=[("disabled", LINE), ("pressed", "#09544E"), ("active", "#086762")])

    def start(self, action, callback, status):
        if self.busy:
            return

        def run():
            try:
                self.queue.put((callback, action(), None))
            except Exception as error:
                self.queue.put((callback, None, error))

        self.busy = True
        self.status.set(status)
        self.controls()
        Thread(target=run, daemon=False).start()

    def drain(self):
        try:
            callback, result, error = self.queue.get_nowait()
        except Empty:
            pass
        else:
            self.busy = False
            callback(result, error)
            self.controls()
        self.window.after(60, self.drain)

    def close(self):
        if self.busy:
            self.status.set("核对完成后可关闭窗口")
        else:
            self.window.destroy()
