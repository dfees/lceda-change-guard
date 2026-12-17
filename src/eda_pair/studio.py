"""Desktop controls and optional, explicitly supplied local replay shortcuts."""
import tkinter as tk
from tkinter import ttk
from tkinter.font import Font

from .theme import BG, BLUE, INK, LINE, MUTED, WHITE, PALE, font, px, label, box, icon

NAVY = "#122540"


def controls(style, window):
    """Use ttk states for focus, disabled controls and keyboard activation."""
    style.configure("TCombobox", padding=(px(7), px(5)), arrowsize=px(14),
                    arrowcolor=BLUE, foreground=INK, bordercolor="#C6D5E9",
                    lightcolor=WHITE, darkcolor=WHITE, background=PALE)
    style.map("TCombobox", fieldbackground=[("readonly", WHITE)],
              selectbackground=[("readonly", PALE)], selectforeground=[("readonly", INK)],
              bordercolor=[("focus", BLUE), ("active", BLUE)])
    for key, value in (("background", WHITE), ("foreground", INK),
                       ("selectBackground", BLUE), ("selectForeground", WHITE),
                       ("font", font(13)), ("relief", "flat"), ("borderWidth", 0)):
        window.option_add("*TCombobox*Listbox." + key, value)
    window.option_add("*TCombobox.font", font(13))
    style.configure("Choice.TButton", font=font(13, True), foreground=MUTED,
                    background=BG, padding=(px(9), px(6)), focuscolor=BLUE)
    style.map("Choice.TButton", foreground=[("selected", WHITE), ("active", BLUE)],
              background=[("selected", BLUE), ("active", PALE)],
              focuscolor=[("selected", WHITE)])
    def toggle(fill, on):
        radius = px(10)
        width = 2 * px(18)
        img = tk.PhotoImage(master=window, width=width + px(8), height=2 * radius)
        for y in range(2 * radius):
            dy = y + .5 - radius
            x = radius - round((radius**2 - dy**2)**.5)
            img.put(fill, to=(x, y, width-x, y+1))
            if abs(dy) < radius-px(3):
                half = round(((radius-px(3))**2 - dy**2)**.5)
                mid = width-radius if on else radius
                img.put(WHITE, to=(mid-half, y, mid+half, y+1))
        return img

    images = [toggle("#889BB5", False), toggle(BLUE, True),
              toggle(LINE, False), toggle("#8CAEF4", True)]
    style.element_create("Scope.indicator", "image", images[0],
                         ("disabled", "selected", images[3]), ("disabled", images[2]),
                         ("selected", images[1]))
    style.layout("Scope.TCheckbutton", [("Checkbutton.focus", {"sticky": "nswe", "children": [
        ("Scope.indicator", {"side": "left"}),
        ("Checkbutton.label", {"side": "left"})]})])
    style.configure("Scope.TCheckbutton", background=WHITE, foreground=MUTED,
                    font=font(13, True), focuscolor=BLUE)
    style.map("Scope.TCheckbutton", background=[("active", WHITE)],
              foreground=[("disabled", MUTED), ("selected", BLUE), ("active", BLUE)])
    return images


class Choices(tk.Frame):
    """Compact selection with visible choices, arrow keys and normal Tab order."""
    def __init__(self, parent, options, selected, command):
        super().__init__(parent, bg=BG, padx=px(3), pady=px(3))
        self.buttons = {}
        self.selected = None
        self.command = command
        for key, caption in options:
            button = ttk.Button(self, text=caption, style="Choice.TButton", width=0, cursor="hand2",
                                command=lambda k=key: self.choose(k))
            self.buttons[key] = button
            button.pack(side="left", fill="x", expand=True, padx=1)
            for event, step in (("<Left>", -1), ("<Right>", 1)):
                button.bind(event, lambda e, n=step: self.move(n))
            button.bind("<Return>", lambda e, b=button: (b.invoke(), "break")[1])
        self.choose(selected, notify=False)

    def move(self, step):
        keys = list(self.buttons)
        button = self.buttons[keys[(keys.index(self.selected) + step) % len(keys)]]
        button.invoke()
        button.focus_set()
        return "break"

    def choose(self, key, notify=True):
        self.selected = key
        for name, button in self.buttons.items():
            button.state(["selected" if key == name else "!selected"])
            button.configure(takefocus=(key == name))
        if notify:
            self.command(key)


class ReplayBar:
    """Cases supply only input values and record IDs. Restore always checks evidence."""
    def __init__(self, pane, cases):
        self.pane = pane
        self.cases = cases
        self.saved = None
        self.row = row = tk.Frame(pane.heading, bg=BG)
        row.pack(side="bottom", fill="x", before=pane.heading.winfo_children()[0],
                 pady=(px(9), 0))
        label(row, "工作模式", 13, MUTED, True).pack(side="left", padx=(0, px(8)))
        self.options = Choices(row, [("", "我的工程")] + [(k, "回放 · " + k) for k in cases],
                               "", self.switch)
        self.options.pack(side="left")
        self.info = box(pane.tab)
        self.info.columnconfigure(1, weight=1)
        icon(self.info, "net", BLUE, WHITE, px(32)).grid(row=0, column=0, rowspan=2, padx=px(15))
        self.title = label(self.info, "", 16, INK, True)
        self.title.grid(row=0, column=1, sticky="w", pady=(px(12), px(3)))
        label(self.info, "历史取证  /  校验原件与记录，未重跑 EDA", 12, MUTED).grid(
            row=1, column=1, sticky="w", pady=(0, px(12)))
        self.back = ttk.Button(self.info, text="返回我的工程", command=lambda: self.options.choose(""))
        self.back.grid(row=0, column=2, rowspan=2, padx=px(12))

    def enable(self, busy):
        for b in [*self.options.buttons.values(), self.back]:
            b.state(["disabled" if busy else "!disabled"])
        self.pane.reuse.configure(state="disabled" if busy or self.saved is not None else "normal")

    def switch(self, key):
        p = self.pane
        if not key and self.saved is None:
            return
        if self.saved is None:
            self.saved = tuple(var.get() for var in p.vars.values())
        p.invalidate()
        if not key:
            self.info.master.grid_remove()
            p.setup.grid()
            for var, value in zip(p.vars.values(), self.saved):
                var.set(value)
            self.saved = None
            p.app.controls()
            p.entries["before"].focus_set()
            p.app.viewport.yview_moveto(0)
            return
        p.setup.grid_remove()
        self.info.master.grid(row=1, column=0, sticky="ew")
        self.title.configure(text=key + "  /  记录待核对")
        p.app.controls()
        try:
            values, record = self.cases[key]()
            if (not isinstance(record, str) or not record or len(values) != len(p.vars)
                    or not all(isinstance(value, str) for value in values)):
                raise ValueError("incomplete replay")
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            p.message.configure(text="案例文件不全，请检查本机演示记录。")
            p.app.status.set("未验证 · 案例不可用")
            return
        for var, value in zip(p.vars.values(), values):
            var.set(value)
        _, _, ref, old, new, _ = p.inputs()
        self.title.configure(text=f"{key}    /    许可  {ref}   {old} → {new}")
        p.submit(saved=record)


class DifferenceStrip(tk.Frame):
    """Keep both values in view even when the evidence table scrolls sideways."""
    def __init__(self, parent, table, select):
        super().__init__(parent, bg=NAVY, padx=px(12), pady=px(8))
        self.table, self.select = table, select
        self.face = Font(root=parent, font=font(15, True))
        self.cells = []
        for i, caption in enumerate(("定位", "改前", "改后")):
            col = 2*i
            self.columnconfigure(col, weight=1, uniform="facts")
            label(self, caption, 12, "#AEBDDA").grid(row=0, column=col, sticky="w")
            cell = label(self, "", 15, WHITE if i < 2 else "#8ADFFF", True, width=1)
            cell.grid(row=1, column=col, sticky="ew", padx=(0, px(8)))
            self.cells.append(cell)
        label(self, "→", 17, "#88B1F8").grid(row=0, column=3, rowspan=2, padx=px(9))
        nav = tk.Frame(self, bg=NAVY)
        nav.grid(row=0, column=5, rowspan=2, padx=(px(6),0))
        self.counter = label(nav, "", 12, "#D5E4FF", True)
        self.counter.pack(side="left", padx=(0,px(6)))
        for delta, caption in ((-1, "‹"), (1, "›")):
            b = ttk.Button(nav, text=caption, width=1, command=lambda d=delta: self.step(d))
            b.pack(side="left", padx=px(2))
            b.bind("<Return>", lambda e, btn=b: (btn.invoke(), "break")[1])
        table.bind("<<TreeviewSelect>>", self.refresh, add="+")
        self.cells[-1].bind("<Configure>", self.refresh)

    def index(self):
        chosen = self.table.selection()
        return self.table.index(chosen[0]) if chosen else 0

    def step(self, delta):
        size = len(self.table.get_children())
        if size:
            self.select((self.index()+delta) % size)

    def refresh(self, event=None):
        children = self.table.get_children()
        if not children:
            return
        i = self.index()
        row = self.table.item(children[i], "values")
        self.counter.configure(text=f"{i+1} / {len(children)}")
        for cell, value in zip(self.cells, (row[1], row[3], row[4])):
            width = cell.winfo_width()
            if width > 1 and self.face.measure(value) > width:
                parts = min(len(value)//2, 60)
                while parts and self.face.measure(value[:parts]+"…"+value[-parts:]) > width:
                    parts -= 1
                value = value[:parts]+"…"+value[-parts:] if parts else "…"
            cell.configure(text=value)
