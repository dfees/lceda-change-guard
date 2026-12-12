"""Shared drawing primitives. Sizes are logical Tk pixels."""
import tkinter as tk

BG = "#F2F5F8"
WHITE = "#FFFFFF"
NAVY = "#12273C"
INK = "#162C40"
MUTED = "#546A7E"
LINE = "#DDE5EB"
TEAL = "#00766B"
PALE = "#E3F5F1"
RED = "#B63F37"
ROSE = "#FFF0EB"


def font(size, bold=False, family="Microsoft YaHei UI"):
    return family, -size, "bold" if bold else "normal"


def label(parent, text, size=14, color=INK, bold=False, family="Microsoft YaHei UI", **kw):
    return tk.Label(parent, text=text, font=font(size, bold, family), fg=color, bg=parent["bg"],
                    padx=0, pady=0, bd=0, anchor="w", **kw)


def box(parent, bg=WHITE):
    return tk.Frame(parent, bg=bg, highlightbackground=LINE, highlightthickness=1)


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
