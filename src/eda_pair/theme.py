"""Light desktop palette and pixel metrics. No external fonts or image assets."""
import tkinter as tk
from tkinter import font as tkfont

BG = "#F1F5FB"
WHITE = "#FFFFFF"
INK = "#1D2D48"
TEXT = "#364864"
MUTED = "#586B86"
LINE = "#DCE5F1"
BLUE = "#2563EB"
PALE = "#EFF5FF"
TEAL = "#107454"
MINT = "#E7F7F1"
RED = "#B43536"
ROSE = "#FFF0EF"
GRAY = "#EFF2F7"
SCALE = 1.0
FAMILY = "Microsoft YaHei UI"


def init_metrics(window):
    global SCALE, FAMILY
    SCALE = min(2, max(1, round(window.winfo_fpixels("1i") / 96, 2)))
    available = set(tkfont.families(window))
    FAMILY = next((f for f in ("Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "SimSun")
                   if f in available), tkfont.nametofont("TkDefaultFont").actual("family"))


def px(size):
    return round(size * SCALE)


def font(size, bold=False, family=None):
    return family or FAMILY, -px(size), "bold" if bold else "normal"


def label(parent, text, size=14, color=INK, bold=False, family=None, **kw):
    return tk.Label(parent, text=text, font=font(size, bold, family), fg=color, bg=parent["bg"],
                    padx=0, pady=0, bd=0, anchor="w", **kw)


def box(parent, bg=WHITE, radius=11, border=LINE):
    """Keep Tk's native geometry and focus traversal inside a rounded panel."""
    outer = tk.Frame(parent, bg=parent["bg"])
    skin = tk.Canvas(outer, bg=parent["bg"], highlightthickness=0, bd=0, takefocus=False)
    skin.place(relwidth=1, relheight=1)
    content = tk.Frame(outer, bg=bg)
    r = px(radius)
    content.pack(fill="both", expand=True, padx=max(2, r//2), pady=max(2, r//2))

    def paint(event):
        w, h = event.width - 1, event.height - 1
        a = min(r, w//2, h//2)
        skin.delete("all")
        skin.create_polygon(a, 0, w-a, 0, w, 0, w, a, w, h-a, w, h, w-a, h,
                            a, h, 0, h, 0, h-a, 0, a, 0, 0,
                            smooth=True, splinesteps=16, fill=getattr(content, "tint", bg), outline=getattr(content, "tint", border or bg))
    skin.bind("<Configure>", paint)
    return content


def badge(parent, text, color=MUTED, fill=GRAY):
    chip = box(parent, fill, 10, border=None)
    widget = label(chip, text, 13, color, True)
    widget.pack(padx=px(7))
    return widget


def tint(widget, text, fg, bg):
    widget.configure(text=text, fg=fg, bg=bg)
    panel = widget.master
    panel.configure(bg=bg)
    canvas = panel.master.winfo_children()[0]
    canvas.itemconfigure("all", fill=bg, outline=bg)
    panel.tint = bg


def icon(parent, name, color, background, side=22):
    canvas = tk.Canvas(parent, width=side, height=side, background=background,
                       highlightthickness=0, bd=0, takefocus=False)
    scale = side / 24

    def coords(points):
        return [round(v * scale) for v in points]

    def stroke(*points):
        canvas.create_line(*coords(points), fill=color, width=max(2, round(scale * 1.65)),
                           capstyle="round", joinstyle="round")

    def dot(x, y, radius=2):
        canvas.create_oval(*coords((x-radius, y-radius, x+radius, y+radius)), fill=color, outline=color)

    if name == "chip":
        stroke(3, 5, 12, 1, 21, 5, 21, 14, 17, 19, 12, 22, 7, 19, 3, 14, 3, 5)
        stroke(7, 9, 12, 14, 17, 9)
        for x, y in ((7, 9), (12, 14), (17, 9)):
            dot(x, y, 1.5)
    elif name == "lock":
        stroke(5, 11, 19, 11, 19, 21, 5, 21, 5, 11)
        stroke(8, 11, 8, 6, 10, 4, 14, 4, 16, 6, 16, 11)
        stroke(12, 15, 12, 17)
    elif name == "check":
        stroke(5, 12, 10, 17, 20, 6)
    elif name == "stop":
        stroke(8, 2, 16, 2, 22, 8, 22, 16, 16, 22, 8, 22, 2, 16, 2, 8, 8, 2)
        stroke(12, 7, 12, 13)
        dot(12, 17, 1)
    elif name == "preview":
        stroke(2, 12, 7, 6, 12, 5, 17, 6, 22, 12, 17, 18, 12, 19, 7, 18, 2, 12)
        dot(12, 12, 3)
    elif name == "value":
        stroke(3, 7, 21, 7)
        stroke(3, 17, 21, 17)
        dot(8, 7, 3)
        dot(16, 17, 3)
    elif name == "net":
        stroke(5, 5, 10, 5, 15, 12, 20, 12)
        stroke(5, 19, 10, 19, 15, 12)
        for x, y in ((4, 5), (4, 19), (20, 12)):
            dot(x, y)
    elif name == "split":
        stroke(4, 12, 9, 12, 15, 5, 20, 5)
        stroke(9, 12, 15, 19, 20, 19)
        for x, y in ((4, 12), (20, 5), (20, 19)):
            dot(x, y)
    return canvas


def button_edges(style, window):
    """Nine-slice backgrounds; interaction, focus and key events stay native ttk."""
    images = []
    radius = px(7)
    side = radius * 2 + 1

    def tile(fill, base=WHITE):
        image = tk.PhotoImage(master=window, width=side, height=side)
        image.put(base, to=(0, 0, side, side))
        images.append(image)
        for y in range(side):
            inset = radius - round((radius**2 - (radius-y)**2)**.5)
            image.put(fill, to=(inset, y, side-inset, y+1))
        return image

    for name, normal, hover, down, base in (
            ("TButton", "#E6EFFF", "#D9E7FF", "#CADFFF", WHITE),
            ("Toolbar.TButton", "#E1EBFF", "#D2E3FF", "#CADFFF", BG),
            ("Choice.TButton", "#E4ECF8", "#D4E5FC", "#CDDEFC", BG),
            ("Action.TButton", BLUE, "#1C54D4", "#1849B6", WHITE)):
        edge = "Guard." + name + ".edge"
        style.element_create(edge, "image", tile(normal, base), ("selected", tile(BLUE, base)),
                             ("disabled", tile("#E9EEF6", base)), ("pressed", tile(down, base)),
                             ("active", tile(hover, base)),
                             border=radius, padding=0, sticky="nsew")
        style.layout(name, [(edge, {"sticky":"nsew", "children":[
            ("Button.focus", {"sticky":"nsew", "children":[
                ("Button.padding", {"sticky":"nsew", "children":[
                    ("Button.label", {"sticky":"nsew"})]})]})]})])
    return images
