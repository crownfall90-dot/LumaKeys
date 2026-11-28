"""Keyboard preview for LumaKeys."""
from __future__ import annotations

import colorsys
import math
import time
import tkinter as tk
from tkinter import font

from settings import rgb


def hex_color(color):
    return "#%02x%02x%02x" % rgb(color)


def mix(a, b, amount):
    return tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def channels(hex_value):
    return tuple(bytes.fromhex(hex_value[1:]))


def rounded(canvas, x, y, x2, y2, radius, **options):
    r = min(radius, (x2-x)/2, (y2-y)/2)
    k = r * 0.55228475
    return canvas.create_polygon(
        x+r, y,
        x+r, y, x2-r, y, x2-r, y,
        x2-r+k, y, x2, y+r-k, x2, y+r,
        x2, y+r, x2, y2-r, x2, y2-r,
        x2, y2-r+k, x2-r+k, y2, x2-r, y2,
        x2-r, y2, x+r, y2, x+r, y2,
        x+r-k, y2, x, y2-r+k, x, y2-r,
        x, y2-r, x, y+r, x, y+r,
        x, y+r-k, x+r-k, y, x+r, y,
        smooth="raw", splinesteps=16, **options,
    )


class KeyboardPreview(tk.Canvas):
    def __init__(self, parent, app):
        super().__init__(parent, highlightthickness=0, height=284)
        self.app = app
        self.geometry_key = None
        self.parts = []
        self.labels = {size: font.Font(self, family="Segoe UI", size=size) for size in range(6, 10)}
        self.colors = {}
        self.bind("<Button-1>", self._paint)
        self.bind("<B1-Motion>", self._paint)
        self.bind("<Button-3>", self._paint)
        self.bind("<B3-Motion>", self._paint)
        self.tick_job = self.after(28, self._tick)

    def destroy(self):
        self.after_cancel(self.tick_job)
        super().destroy()

    def _paint(self, event):
        if self.app.light.get("kind") != "perkey" or not self.app.kb or not self.app.kb.supports_per_key:
            return
        black = event.num == 3 or bool(event.state & 0x0400)
        for key, box, *_ in self.parts:
            if box[0] <= event.x <= box[2] and box[1] <= event.y <= box[3]:
                self.app.paint_key(key, black)
                break

    def _draw(self, w, h, keys, palette):
        self.delete("all")
        glass = palette.use_glass
        base = channels(palette.bg_card)
        a = (81, 60, 142) if palette.is_dark else (192, 180, 249)
        b = (15, 84, 96) if palette.is_dark else (180, 226, 231)
        self.configure(bg=palette.bg_main, cursor="crosshair" if self.app.light["kind"] == "perkey" else "arrow")
        radius = 22
        for x in range(0, w, 2):
            t = (x+1) / w
            distance = max(0, radius-min(x+1, w-x-1))
            inset = radius - math.sqrt(max(0, radius**2-distance**2))
            tint = mix(a, b, t)
            self.create_rectangle(x, inset, x+2, h-inset, fill=hex_color(mix(base, tint, 0.36 if glass else 0.10)),
                                  width=0)
        rounded(self, 1, 1, w-1, h-1, radius, fill="", outline=palette.border)
        self.create_text(24, 22, text="ПРЕДПРОСМОТР", anchor="nw", fill=palette.fg_muted,
                         font=("Segoe UI Semibold", 9))
        hint = "ЛКМ · цвет    ПКМ · убрать цвет" if self.app.light["kind"] == "perkey" else self.app.preview_detail()
        self.create_text(w-24, 22, text=hint, anchor="ne", fill=palette.fg_muted, font=("Segoe UI", 9))
        if not keys:
            self.parts = []
            self.create_text(w/2, h/2, text="Эффект воспроизводится прошивкой", fill=palette.fg_text,
                             font=("Segoe UI Semibold", 15))
            return

        self.parts = []
        role = self.app.device_role
        if role == "mouse":
            self._draw_mouse(w/2, 49, min(151, (h-67)*.65), h-71, keys, palette)
            return
        available_width = w
        if role == "desk":
            mouse_width = min(122, max(66, h*.34))
            available_width -= mouse_width + 80
            self._draw_mouse(available_width + (w-available_width)/2 - 14, 63,
                             mouse_width, h-97, self.app.kb.mouse_keys, palette)
            keys = self.app.kb.keyboard_keys
        cols = max(k.col + k.width for k in keys)
        rows = max(k.row for k in keys) + 1
        unit = min(45, (available_width-79) / cols, (h-85) / rows)
        left = (available_width - cols * unit) / 2
        top = 44 + (h-57-rows*unit) / 2
        if unit < 3:
            return
        rounded(self, left-11, top-9, available_width-left+11, top+rows*unit+9, 14,
                fill=palette.canvas_bg, outline=palette.border)
        for key in keys:
            x, y = left + key.col * unit, top + key.row * unit
            box = (x+2, y+2, x+key.width*unit-2, y+unit-2)
            rect = rounded(self, *box, min(7, unit*0.18), fill=palette.bg_elev, outline=palette.border)
            mark = self.create_line(x+8, y+unit-6, x+min(key.width*unit-8, 22), y+unit-6,
                                    fill=palette.border, width=1)
            if unit >= 16:
                available = key.width*unit-8
                label = key.name
                face = next((self.labels[size] for size in (9, 8, 7)
                             if self.labels[size].measure(label) <= available), self.labels[6])
                while label and face.measure(label) > available:
                    label = label[:-1]
                self.create_text(x+key.width*unit/2, y+unit/2-1, text=label,
                                 fill=palette.fg_text, font=("Segoe UI", face.cget("size")))
            self.parts.append((key, box, rect, mark))

    def _draw_mouse(self, center, top, width, height, keys, palette):
        if height < 30:
            return
        left, right = center-width/2, center+width/2
        bottom = top+height
        rounded(self, left-6, top+5, right+6, bottom+8, width/2, fill=palette.canvas_bg, outline="")
        rounded(self, left, top, right, bottom, width/2, fill=palette.bg_elev, outline=palette.border)
        self.create_line(center, top+4, center, top+height*.35, fill=palette.border)
        rounded(self, center-5, top+height*.13, center+5, top+height*.30, 5,
                fill=palette.bg_hover, outline=palette.border)
        if len(keys) == 1:
            key = keys[0]
            box = (left+12, bottom-height*.26, right-12, bottom-13)
            shell = rounded(self, *box, width*.25, fill=palette.bg_elev, outline=palette.border)
            line = self.create_line(left+width*.31, bottom-height*.14, right-width*.31,
                                    bottom-height*.14, fill=palette.border, width=3, capstyle=tk.ROUND)
            self.parts.append((key, box, shell, line))
            return
        columns = max(1, math.ceil(math.sqrt(len(keys))))
        rows = math.ceil(len(keys)/columns)
        cell = min(width*.66/columns, height*.44/rows)
        for i, key in enumerate(keys):
            row, col = divmod(i, columns)
            x = center + (col-(columns-1)/2)*cell
            y = top+height*.49 + (row+.5)*cell
            r = cell*.34
            box = (x-r, y-r, x+r, y+r)
            led = self.create_oval(*box, fill=palette.bg_elev, outline=palette.border)
            mark = self.create_line(x-r*.35, y, x+r*.35, y, fill=palette.border, width=2)
            self.parts.append((key, box, led, mark))

    def _tick(self):
        try:
            if not self.winfo_ismapped():
                return
            app = self.app
            w, h = self.winfo_width(), self.winfo_height()
            if w < 100 or h < 100:
                return
            keys = app.kb.keys if app.kb else app.demo_keys
            geometry = (w, h, id(keys), app.palette.id, app.light["kind"], app.preview_detail())
            if geometry != self.geometry_key:
                self.geometry_key = geometry
                self._draw(w, h, keys, app.palette)
                self.colors = {}
            now = time.monotonic() if app.motion else 0
            base = channels(app.palette.bg_elev)
            edge = channels(app.palette.border)
            for key, _, rect, mark in self.parts:
                target = self._color(key, now)
                shown = mix(self.colors.get(rect, target), target, 0.26) if app.motion else target
                self.colors[rect] = shown
                strength = max(shown) / 255
                self.itemconfigure(rect, fill=hex_color(mix(base, shown, 0.26 if app.palette.is_dark else 0.15)),
                                   outline=hex_color(mix(edge, shown, 0.6*strength)))
                self.itemconfigure(mark, fill=hex_color(mix(edge, shown, 0.9*strength)))
        finally:
            self.tick_job = self.after(33 if self.app.motion else 150, self._tick)

    def _color(self, key, now):
        app = self.app
        light = app.light
        if light["disabled"]:
            return (0, 0, 0)
        if light["kind"] == "perkey":
            return rgb(light["keys"].get(str(key.addr), (0, 0, 0)))
        if app.engine and app.engine.running and app.motion:
            return key.r, key.g, key.b
        if light["kind"] == "hardware":
            tint = rgb(light["hw_color"])
            strength = max(0, (light["hw_brightness"]-1)/3)
            wave = light["rainbow"]
        else:
            tint = rgb(light["color1"])
            strength = light["brightness"]
            effect = light["effect"]
            wave = effect in {"rainbow_wave", "color_cycle", "twinkle_rainbow"}
            if effect == "gradient":
                tint = mix(tint, rgb(light["color2"]), min(1, key.col/17))
            if effect == "breathing":
                strength *= 0.56 + 0.44*math.sin(now*2*light["speed"])
        if wave:
            color = colorsys.hsv_to_rgb((now*0.16 + key.col*0.036 + key.row*0.017) % 1, 0.74, 1)
            tint = tuple(round(c*255) for c in color)
        return tuple(round(c*strength) for c in tint)
