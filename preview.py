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


def _silhouette(canvas, x, y, w, h, contour, **options):
    points = [value for u, v in contour for value in (x + u*w, y + v*h)]
    return canvas.create_polygon(*points, smooth="raw", splinesteps=20, **options)


_MOUSE_SHELL = (
    (.50, .02), (.73, .02), (.91, .11), (.94, .31),
    (.95, .45), (.84, .57), (.92, .69),
    (1.02, .89), (.78, .99), (.50, .99),
    (.23, .99), (-.02, .89), (.08, .69),
    (.16, .57), (.05, .45), (.06, .31),
    (.09, .11), (.27, .02), (.50, .02),
)

_PAD_SHELL = (
    (.50, .10), (.58, .10), (.68, .06), (.78, .06),
    (.91, .06), (.96, .23), (.99, .54),
    (1.04, .83), (.94, .95), (.81, .88),
    (.71, .82), (.68, .63), (.62, .62),
    (.57, .62), (.44, .62), (.38, .62),
    (.32, .63), (.30, .82), (.19, .88),
    (.06, .95), (-.04, .83), (.01, .54),
    (.04, .23), (.09, .06), (.22, .06),
    (.32, .06), (.42, .10), (.50, .10),
)


class KeyboardPreview(tk.Canvas):
    def __init__(self, parent, app):
        super().__init__(parent, highlightthickness=0, height=284)
        self.app = app
        self.geometry_key = None
        self.parts = []
        self.labels = {size: font.Font(self, family="Segoe UI", size=size) for size in range(6, 10)}
        self.colors = {}
        self.drawn_hex = {}
        self.bind("<Button-1>", self._paint)
        self.bind("<B1-Motion>", self._paint)
        self.bind("<Button-3>", self._paint)
        self.bind("<B3-Motion>", self._paint)
        self.tick_job = None
        self.bind("<Map>", self._resume)
        self.bind("<Unmap>", self._pause)

    def destroy(self):
        self._pause()
        super().destroy()

    def _resume(self, _=None):
        if self.tick_job is None:
            self.tick_job = self.after(10, self._tick)

    def _pause(self, _=None):
        if self.tick_job is not None:
            self.after_cancel(self.tick_job)
            self.tick_job = None

    def _paint(self, event):
        if self.app.light.get("kind") != "perkey" or not self.app.kb or not self.app.kb.supports_per_key:
            return
        if self.app.preview_content()[2]:
            return
        black = event.num == 3 or bool(event.state & 0x0400)
        for key, box, *_ in self.parts:
            if box[0] <= event.x <= box[2] and box[1] <= event.y <= box[3]:
                self.app.paint_key(key, black)
                break

    def _draw(self, w, h, keys, palette, role):
        self.delete("all")
        glass = palette.use_glass
        base = channels(palette.bg_card)
        a = (81, 60, 142) if palette.is_dark else (192, 180, 249)
        b = (15, 84, 96) if palette.is_dark else (180, 226, 231)
        self.configure(bg=palette.bg_main, cursor="crosshair" if self.app.light["kind"] == "perkey" else "arrow")
        radius = 22
        for x in range(0, w, 4):
            t = (x+2) / w
            distance = max(0, radius-min(x+2, w-x-2))
            inset = radius - math.sqrt(max(0, radius**2-distance**2))
            tint = mix(a, b, t)
            self.create_rectangle(x, inset, x+4, h-inset, fill=hex_color(mix(base, tint, 0.36 if glass else 0.10)),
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
        if role == "mouse":
            self._draw_mouse(w/2, 49, min(151, (h-67)*.65), h-71, keys, palette)
            return
        if role == "pc":
            self._draw_pc_leds(w/2, 49, min(w-64, 520), h-71, keys, palette)
            return
        if role == "gamepad":
            height = min(202, h-64)
            self._draw_gamepad(w/2, max(44, (h-height)/2+13), min(366, height*1.78), height, keys, palette)
            return
        available_width = w
        if role in {"desk", "sync"}:
            kb_keys = getattr(self.app.kb, "keyboard_keys", [])
            mouse_keys = getattr(self.app.kb, "mouse_keys", [])
            gamepad_keys = getattr(self.app.kb, "gamepad_keys", [])
            extra_keys = getattr(self.app.kb, "extra_keys", [])
            devices = [
                (mouse_keys, self._draw_mouse, min(112, h*.33), 68, min(h-85, 2.05*min(112, h*.33))),
                (gamepad_keys, self._draw_gamepad, min(188, h*.57), 76, min(142, h*.48)),
                (extra_keys, self._draw_pc_leds, min(128, h*.43), 72, min(177, h-112)),
            ]
            devices = [item for item in devices if item[0]]
            spacing = 18
            width = sum(item[2] + spacing for item in devices)
            factor = min(1, (w*.51 if kb_keys else w-64) / max(1, width))
            span = width * factor
            available_width = w - span - 16 if kb_keys else 0
            position = available_width + 4 if kb_keys else (w-span)/2
            for zones, draw, dimension, minimum_top, height in devices:
                dimension *= factor
                height *= factor
                draw(position+dimension/2, max(minimum_top, (h-height)/2+12), dimension, height, zones, palette)
                position += dimension + spacing*factor
            keys = kb_keys
            if not keys:
                return
        offset = min(k.col for k in keys)
        cols = max(k.col + k.width for k in keys) - offset
        rows = max(k.row for k in keys) + 1
        unit = min(45, (available_width-79) / cols, (h-85) / rows)
        left = (available_width - cols * unit) / 2
        top = 44 + (h-57-rows*unit) / 2
        if unit < 3:
            return
        right = available_width-left
        bottom = top+rows*unit
        edge = hex_color(mix(channels(palette.border), channels(palette.fg_muted), .20))
        rounded(self, left-15, top-8, right+15, bottom+17, 16, fill=palette.canvas_bg, outline="")
        rounded(self, left-12, top-11, right+12, bottom+11, 14, fill=palette.bg_elev, outline=edge)
        rounded(self, left-8, top-7, right+8, bottom+7, 11, fill=palette.canvas_bg, outline="")
        self.create_line(left+8, top-8, right-8, top-8, fill=palette.bg_hover, width=1)
        self.create_line(left+9, bottom+9, right-9, bottom+9, fill=palette.border, width=1)
        for key in keys:
            x, y = left + (key.col-offset) * unit, top + key.row * unit
            box = (x+2, y+2, x+key.width*unit-2, y+unit-3)
            radius = min(7, unit*0.18)
            if unit >= 15:
                rounded(self, box[0], box[1]+2, box[2], box[3]+2, radius,
                        fill=palette.bg_card, outline=palette.border)
            rect = rounded(self, *box, radius, fill=palette.bg_elev, outline=palette.border)
            mark = self.create_line(x+unit*.22, y+unit-6, x+min(key.width*unit-6, unit*.72), y+unit-6,
                                    fill=palette.border, width=1, capstyle=tk.ROUND)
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
        edge = hex_color(mix(channels(palette.border), channels(palette.fg_muted), .24))
        _silhouette(self, left-4, top+6, width+8, height+4, _MOUSE_SHELL,
                    fill=palette.canvas_bg, outline="")
        _silhouette(self, left, top, width, height, _MOUSE_SHELL,
                    fill=palette.bg_elev, outline=edge)
        _silhouette(self, left+width*.065, top+height*.024, width*.87, height*.91, _MOUSE_SHELL,
                    fill=palette.bg_card, outline=palette.border)
        split = top+height*.38
        self.create_line(center, top+height*.035, center, split, fill=edge, width=1)
        self.create_line(left+width*.15, split-height*.012, center, split,
                         right-width*.15, split-height*.012, fill=edge, smooth=True, width=1)
        wheel_w = max(3, width*.058)
        rounded(self, center-wheel_w-2, top+height*.115, center+wheel_w+2, top+height*.285,
                wheel_w, fill=palette.canvas_bg, outline=edge)
        rounded(self, center-wheel_w, top+height*.134, center+wheel_w, top+height*.265,
                wheel_w*.8, fill=palette.bg_hover, outline=palette.border)
        for i in range(5):
            y = top+height*(.158+i*.019)
            self.create_line(center-wheel_w*.66, y, center+wheel_w*.66, y, fill=edge)
        oval_y = top+height*.444
        rounded(self, center-width*.052, oval_y-height*.015, center+width*.052, oval_y+height*.015,
                5, fill=palette.canvas_bg, outline=palette.border)
        for i in range(5):
            y = top+height*(.56+i*.025)
            for side in (-1, 1):
                x = center + side*width*(.39+abs(i-2)*.005)
                self.create_line(x, y, x-side*width*.039, y+height*.010, fill=palette.border)
        if len(keys) == 1:
            key = keys[0]
            box = (left+width*.16, bottom-height*.21, right-width*.16, bottom-height*.065)
            underglow = rounded(self, *box, width*.20, fill=palette.bg_elev, outline=palette.border)
            y = bottom-height*.116
            line = self.create_line(left+width*.28, y-height*.012, center, y+height*.025,
                                    right-width*.28, y-height*.012, fill=palette.border,
                                    width=max(2, width*.035), capstyle=tk.ROUND, smooth=True)
            self.parts.append((key, box, underglow, line))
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

    def _draw_gamepad(self, center, top, width, height, keys, palette):
        if height < 40 or not keys:
            return
        left = center-width/2
        edge = hex_color(mix(channels(palette.border), channels(palette.fg_muted), .25))
        _silhouette(self, left-3, top+5, width+6, height+3, _PAD_SHELL,
                    fill=palette.canvas_bg, outline="")
        for dx in (.14, .70):
            rounded(self, left+width*dx, top, left+width*(dx+.16), top+height*.17,
                    width*.04, fill=palette.canvas_bg, outline=edge)
        _silhouette(self, left, top, width, height, _PAD_SHELL,
                    fill=palette.bg_elev, outline=edge)
        _silhouette(self, left+width*.027, top+height*.04, width*.946, height*.87, _PAD_SHELL,
                    fill=palette.bg_card, outline=palette.border)
        r = min(width*.105, height*.16)
        for index, (x, y) in enumerate(((.28, .32), (.61, .49))):
            cx, cy = left+width*x, top+height*y
            box = (cx-r, cy-r, cx+r, cy+r)
            outer = self.create_oval(*box, fill=palette.bg_hover, outline=palette.border, width=max(2, r*.17))
            inner = self.create_oval(cx-r*.76, cy-r*.76, cx+r*.76, cy+r*.76,
                                     fill=palette.canvas_bg, outline=edge)
            self.create_oval(cx-r*.48, cy-r*.50, cx+r*.48, cy+r*.46, fill=palette.bg_elev, outline=palette.border)
            self.create_arc(cx-r*.44, cy-r*.45, cx+r*.44, cy+r*.43,
                            start=36, extent=120, style="arc", outline=edge)
            if index < len(keys):
                self.parts.append((keys[index], box, outer, inner))

        dx, dy = left+width*.395, top+height*.495
        d = r*.72
        self.create_oval(dx-d, dy-d, dx+d, dy+d, fill=palette.canvas_bg, outline=palette.border)
        v, t = d*.82, d*.25
        self.create_polygon(dx-t, dy-v, dx+t, dy-v, dx+t, dy-t, dx+v, dy-t, dx+v, dy+t,
                            dx+t, dy+t, dx+t, dy+v, dx-t, dy+v, dx-t, dy+t, dx-v, dy+t,
                            dx-v, dy-t, dx-t, dy-t, fill=palette.bg_hover, outline=edge, joinstyle=tk.ROUND)
        for name, x, y in (("Y", .77, .228), ("B", .835, .313), ("A", .77, .398), ("X", .705, .313)):
            cx, cy = left+width*x, top+height*y
            button = r*.34
            self.create_oval(cx-button, cy-button, cx+button, cy+button, fill=palette.bg_hover, outline=edge)
            if width >= 160:
                self.create_text(cx, cy, text=name, fill=palette.fg_muted, font=("Segoe UI", 7))
        for x in (.447, .552):
            cx, cy = left+width*x, top+height*.26
            rounded(self, cx-r*.30, cy-r*.12, cx+r*.30, cy+r*.12, r*.12,
                    fill=palette.bg_hover, outline=edge)
        for j in range(5):
            y = top+height*(.64+j*.029)
            for side in (-1, 1):
                x = center + side*width*(.34+j*.006)
                self.create_line(x-side*width*.013, y, x+side*width*.017, y+height*.006, fill=palette.border)

    def _draw_pc_leds(self, center, top, width, height, keys, palette):
        if height < 30 or not keys:
            return
        left, right = center - width / 2, center + width / 2
        bottom = top + height
        rounded(self, left, top, right, bottom, 16, fill=palette.canvas_bg, outline=palette.border)
        columns = max(1, math.ceil(math.sqrt(len(keys))))
        rows = max(1, math.ceil(len(keys) / columns))
        cell = min((width - 24) / columns, (height - 24) / rows)
        for i, key in enumerate(keys):
            row, col = divmod(i, columns)
            x = center + (col - (columns - 1) / 2) * cell
            y = top + height / 2 + (row - (rows - 1) / 2) * cell
            r = max(4, min(20, cell * 0.36))
            box = (x - r, y - r, x + r, y + r)
            led = self.create_oval(*box, fill=palette.bg_elev, outline=palette.border, width=2)
            mark = self.create_oval(x - r * 0.35, y - r * 0.35, x + r * 0.35, y + r * 0.35,
                                    fill=palette.bg_hover, outline=palette.border)
            self.parts.append((key, box, led, mark))

    def _tick(self):
        self.tick_job = None
        if not self.winfo_ismapped():
            return
        try:
            app = self.app
            w, h = self.winfo_width(), self.winfo_height()
            if w < 100 or h < 100:
                return
            role, keys, inactive = app.preview_content()
            geometry = (w, h, id(keys), app.palette.id, app.light["kind"], app.preview_detail(), role, inactive)
            if geometry != self.geometry_key:
                self.geometry_key = geometry
                self._draw(w, h, keys, app.palette, role)
                self.colors = {}
                self.drawn_hex = {}
            now = time.monotonic() if app.motion else 0
            base = channels(app.palette.bg_elev)
            edge = channels(app.palette.border)
            dark = app.palette.is_dark
            for key, _, rect, mark in self.parts:
                target = (0, 0, 0) if inactive else self._color(key, now)
                shown = mix(self.colors.get(rect, target), target, 0.32) if app.motion else target
                self.colors[rect] = shown
                strength = max(shown) / 255
                fill_h = hex_color(mix(base, shown, 0.28 if dark else 0.17))
                out_h = hex_color(mix(edge, shown, 0.65*strength))
                mark_h = hex_color(mix(edge, shown, 0.9*strength))
                prev = self.drawn_hex.get(rect)
                if prev != (fill_h, out_h, mark_h):
                    self.drawn_hex[rect] = (fill_h, out_h, mark_h)
                    self.itemconfigure(rect, fill=fill_h, outline=out_h)
                    self.itemconfigure(mark, fill=mark_h)
        finally:
            static = (self.app.light["disabled"] or self.app.light["kind"] == "perkey" or
                      (self.app.light["kind"] == "software" and self.app.light["effect"] == "static"))
            delay = 125 if (static or not self.app.motion or not self.parts) else 50
            self.tick_job = self.after(delay, self._tick)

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
