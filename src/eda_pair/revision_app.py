"""Single workflow for read-only schematic comparison."""
import tkinter as tk
from queue import Empty, Queue
from threading import Thread
from tkinter import ttk

from .pair_pane import PairPane
from .theme import BG, INK, LINE, MUTED, BLUE, TEXT, WHITE, PALE, box, font, icon, label, init_metrics, px


class RevisionApp:
    def __init__(self, window, error=None):
        self.window = window
        self.queue = Queue()
        self.busy = False
        self.environment_error = error
        init_metrics(window)
        self.status = tk.StringVar(value="就绪")
        window.title("Change Guard  ·  立创智检")
        width = min(px(1180), max(620, window.winfo_screenwidth() - px(64)))
        height = min(px(820), max(520, window.winfo_screenheight() - px(96)))
        window.geometry(f"{width}x{height}")
        window.minsize(min(width, px(550)), min(height, px(456)))
        window.configure(bg=BG)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.styles()

        header = tk.Frame(window, bg=WHITE)
        header.pack(fill="x")
        brand = box(header, BLUE, 10, border=None)
        brand.master.pack(side="left", padx=(px(24), px(10)), pady=px(12))
        icon(brand, "chip", WHITE, BLUE, px(26)).pack()
        label(header, "Change Guard", 20, INK, True, "Segoe UI").pack(side="left")
        caption = label(header, "立创智检", 14, MUTED)
        caption.pack(side="left", padx=px(12))
        pill = box(header, PALE, 13, border=None)
        pill.master.pack(side="right", padx=px(24))
        icon(pill, "lock", BLUE, PALE, px(16)).pack(side="left", padx=(px(5), px(4)))
        label(pill, "本机只读", 12, BLUE, True).pack(side="left", padx=(0, px(6)))
        tk.Frame(window, bg=LINE, height=1).pack(fill="x")

        footer = tk.Frame(window, bg=WHITE)
        footer.pack(side="bottom", fill="x")
        tk.Frame(window, bg=LINE, height=1).pack(side="bottom", fill="x")
        self.scope = label(footer, "PCB 不参与许可  ·  整板未验证", 12, MUTED)
        self.scope.pack(side="right", padx=px(18))
        tk.Label(footer, textvariable=self.status, font=font(12), fg=MUTED, bg=WHITE,
                 anchor="w", bd=0).pack(fill="x", expand=True, padx=px(20), pady=px(8))

        self.viewport = view = tk.Canvas(window, bg=BG, bd=0, highlightthickness=0, takefocus=False)
        bar = ttk.Scrollbar(window, command=view.yview, takefocus=False)
        view.configure(yscrollcommand=bar.set, yscrollincrement=px(12))
        view.pack(fill="both", expand=True)
        area = tk.Frame(view, bg=BG)
        item = view.create_window(0, 0, anchor="nw", window=area)
        self.pair = PairPane(self, area)
        self.controls()

        def fit(event=None):
            height = max(view.winfo_height(), area.winfo_reqheight())
            width = max(1, view.winfo_width())
            if (int(view.itemcget(item, "width")), int(view.itemcget(item, "height"))) != (width, height):
                view.itemconfigure(item, width=width, height=height)
            view.configure(scrollregion=(0, 0, width, height))
            if height > view.winfo_height():
                if not bar.winfo_manager():
                    bar.pack(side="right", fill="y", before=view)
            else:
                bar.pack_forget()
                view.yview_moveto(0)

        def scroll(event):
            if event.widget != self.pair.table:
                view.yview_scroll(-3 if event.delta > 0 else 3, "units")

        def reveal(event):
            if not str(event.widget).startswith(str(area)):
                return
            y = event.widget.winfo_rooty() - view.winfo_rooty()
            bottom = y + event.widget.winfo_height()
            if y < 0 or bottom > view.winfo_height():
                shift = y - px(12) if y < 0 else bottom - view.winfo_height() + px(12)
                view.yview_moveto((view.canvasy(0) + shift) / max(1, area.winfo_height()))

        def compact_title(event):
            # In short, wide viewports keep the title in the fixed toolbar.
            compact = event.width >= px(890) and event.height < px(590)
            if compact and self.pair.heading.winfo_manager():
                self.pair.heading.grid_remove()
                caption.configure(text="原理图版本比较")
                self.pair.setup.grid_configure(pady=(px(8), 0))
                ttk.Style(window).configure("Treeview", rowheight=px(34))
            elif not compact and not self.pair.heading.winfo_manager():
                self.pair.heading.grid()
                caption.configure(text="立创智检")
                self.pair.setup.grid_configure(pady=0)
                ttk.Style(window).configure("Treeview", rowheight=px(38))
            window.after_idle(fit)

        view.bind("<Configure>", compact_title)
        window.after_idle(fit)
        window.after(120, fit)
        window.after(60, self.drain)
        self.fit = fit
        area.bind("<Configure>", fit, add="+")
        window.bind("<MouseWheel>", scroll, add="+")
        window.bind("<FocusIn>", reveal, add="+")
        window.bind("<Alt-Down>", lambda e: view.yview_scroll(1, "pages"))
        window.bind("<Alt-Up>", lambda e: view.yview_scroll(-1, "pages"))
        self.pair.entries["before"].focus_set()

    def controls(self):
        state = "disabled" if self.busy or self.environment_error else "normal"
        self.pair.compare.configure(state=state)
        self.pair.pcb_switch.configure(state=state)

    def styles(self):
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure("Treeview", font=font(14), rowheight=px(38), foreground=TEXT,
                        background=WHITE, fieldbackground=WHITE, borderwidth=0)
        style.layout("Treeview", [("Treeview.treearea", {"sticky":"nswe"})])
        style.map("Treeview", background=[("selected", "#DBE9FF")],
                  foreground=[("selected", "#183B77")])
        style.configure("Treeview.Heading", font=font(12, True), foreground=MUTED,
                        background="#F4F7FB", relief="flat", borderwidth=0, padding=(px(8), px(8)))
        style.configure("TEntry", padding=(px(9), px(7)), bordercolor="#CFD9E7",
                        lightcolor=WHITE, darkcolor=WHITE, foreground=INK, fieldbackground=WHITE)
        style.map("TEntry", bordercolor=[("focus", BLUE)])
        style.configure("TButton", font=font(13, True), padding=(px(10), px(7)), foreground=BLUE,
                        background=PALE, relief="flat", borderwidth=0, focuscolor=BLUE)
        style.map("TButton", background=[("pressed", "#D5E4FF"), ("active", "#E1EBFF")])
        style.configure("Action.TButton", font=font(14, True), foreground=WHITE, background=BLUE,
                        padding=(px(17), px(9)), focuscolor=WHITE)
        style.map("Action.TButton", background=[("disabled", LINE), ("pressed", "#1849B6"),
                                                ("active", "#1C54D4")],
                  foreground=[("disabled", MUTED), ("!disabled", WHITE)])
        from .theme import button_edges
        self.button_images = button_edges(style, self.window)
        style.configure("TScrollbar", troughcolor=BG, background=LINE, borderwidth=0,
                        arrowsize=px(12), gripcount=0)
        style.configure("Horizontal.TProgressbar", troughcolor=PALE, background=BLUE,
                        thickness=px(4), borderwidth=0)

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
