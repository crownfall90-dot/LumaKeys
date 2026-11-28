"""Rounded, keyboard-operable controls for the LumaKeys interface."""
from functools import lru_cache
import tkinter as tk
from tkinter import font
import time

from preview import channels, hex_color, mix, rounded


@lru_cache(maxsize=256)
def smooth_circle_image(size: int, fill_hex: str, bg_hex: str, border_hex: str = "") -> tk.PhotoImage:
    """Render an anti-aliased circle using 4x4 subpixel supersampling."""
    fc = channels(fill_hex)
    bc = channels(bg_hex)
    ec = channels(border_hex) if border_hex else None
    r_outer = size * 0.5 - 0.6
    r_inner = max(0.0, r_outer - 1.2) if ec is not None else r_outer
    r_out2, r_in2 = r_outer * r_outer, r_inner * r_inner
    cx = cy = size * 0.5
    subs = (0.125, 0.375, 0.625, 0.875)
    buf = bytearray(size * size * 3)
    idx = 0
    for py in range(size):
        for px in range(size):
            cov_fill = 0
            cov_edge = 0
            for sy in subs:
                dy = (py + sy) - cy
                dy2 = dy * dy
                for sx in subs:
                    dx = (px + sx) - cx
                    d2 = dx * dx + dy2
                    if d2 <= r_in2:
                        cov_fill += 1
                    elif d2 <= r_out2:
                        cov_edge += 1
            cov_bg = 16 - cov_fill - cov_edge
            if ec is not None:
                r = (fc[0] * cov_fill + ec[0] * cov_edge + bc[0] * cov_bg) // 16
                g = (fc[1] * cov_fill + ec[1] * cov_edge + bc[1] * cov_bg) // 16
                b = (fc[2] * cov_fill + ec[2] * cov_edge + bc[2] * cov_bg) // 16
            else:
                r = (fc[0] * (cov_fill + cov_edge) + bc[0] * cov_bg) // 16
                g = (fc[1] * (cov_fill + cov_edge) + bc[1] * cov_bg) // 16
                b = (fc[2] * (cov_fill + cov_edge) + bc[2] * cov_bg) // 16
            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            idx += 3
    header = f"P6\n{size} {size}\n255\n".encode("ascii")
    return tk.PhotoImage(data=header + bytes(buf), format="PPM")


class ColorDot(tk.Canvas):
    """Smooth anti-aliased round color swatch button."""

    def __init__(self, parent, color_hex: str, invoke, palette, size: int = 24):
        self.color_hex = color_hex
        self.invoke = invoke
        self.palette = palette
        self.size = size
        self.hover = False
        self._img = None
        super().__init__(parent, bg=parent.cget("bg"), width=size, height=size,
                         highlightthickness=0, cursor="hand2", takefocus=True)
        self.bind("<Enter>", lambda _: self._set_hover(True))
        self.bind("<Leave>", lambda _: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<space>", lambda _: self._activate())
        self.bind("<Return>", lambda _: self._activate())
        self._draw()

    def _set_hover(self, value: bool) -> None:
        if self.hover != value:
            self.hover = value
            self._draw()

    def _click(self, event) -> None:
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self._activate()

    def _activate(self) -> str:
        self.invoke()
        return "break"

    def _draw(self) -> None:
        self.delete("all")
        border = "#ffffff" if self.hover else self.palette.border
        d = self.size - 2 if not self.hover else self.size
        self._img = smooth_circle_image(d, self.color_hex, self.cget("bg"), border)
        self.create_image(self.size / 2, self.size / 2, image=self._img)


class PillButton(tk.Canvas):
    def __init__(self, parent, title, invoke, palette, motion, primary=False, tint=None, switch=None):
        self.title = title
        self.invoke = invoke
        self.palette = palette
        self.motion = motion
        self.primary = primary
        self.switch = switch
        self.tint = tint
        self.hover = False
        self.pressed = False
        self.enabled = True
        self.busy = False
        self.spinner = None
        self.focused = False
        self.animation = None
        self.font = font.Font(family="Segoe UI Semibold", size=10)
        width = 50 if switch is not None else max(76, self.font.measure(title)+32)
        super().__init__(parent, bg=parent.cget("bg"), width=width, height=36,
                         highlightthickness=0, cursor="hand2", takefocus=True)
        self.shown = channels(self._fill())
        self.bind("<Configure>", lambda _: self._draw())
        self.bind("<Enter>", lambda _: self._hover(True))
        self.bind("<Leave>", lambda _: self._hover(False))
        self.bind("<FocusIn>", lambda _: self._focus(True))
        self.bind("<FocusOut>", lambda _: self._focus(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<space>", lambda _: self._activate())
        self.bind("<Return>", lambda _: self._activate())

    def _click(self, event):
        self.pressed = False
        self._draw()
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.focus_set()
            self._activate()

    def _activate(self):
        if self.busy or not self.enabled:
            return "break"
        if self.switch is None:
            self.invoke()
        else:
            self.switch = not self.switch
            if self.invoke(self.switch) is False:
                self.switch = not self.switch
            if self.winfo_exists():
                self._hover(self.hover)
        return "break"

    def _press(self, _):
        if not self.busy and self.enabled:
            self.pressed = True
            self._draw()

    def set_busy(self, value):
        if self.busy == value:
            return
        self.busy = value
        if self.spinner:
            self.after_cancel(self.spinner)
            self.spinner = None
        self._spin()

    def _spin(self):
        self._draw()
        self.spinner = self.after(35, self._spin) if self.busy and self.motion() else None

    def _fill(self):
        if self.switch:
            return "#2b9b78" if self.hover else "#279574"
        if self.primary:
            return "#e0d6ff" if self.hover else "#cbbaff"
        return self.palette.bg_hover if self.hover else self.palette.bg_elev

    def _thumb_target(self):
        return 35 if self.switch else 15

    def set_switch(self, value):
        if self.switch != value:
            self.switch = value
            self._hover(self.hover)

    def _hover(self, hover):
        self.hover = hover
        if self.animation:
            self.after_cancel(self.animation)
        self._animate(8 if self.motion() else 0)

    def _animate(self, steps):
        target = channels(self._fill())
        self.shown = mix(self.shown, target, .35) if steps else target
        if self.switch is not None:
            thumb = getattr(self, "thumb", self._thumb_target())
            self.thumb = thumb + (self._thumb_target()-thumb)*.42 if steps else self._thumb_target()
        self._draw()
        self.animation = self.after(16, self._animate, steps-1) if steps else None

    def set_tint(self, tint):
        if self.tint != tint:
            self.tint = tint
            self._draw()

    def set_primary(self, primary, title=None):
        changed = self.primary != primary or (title is not None and self.title != title)
        if title is not None:
            self.title = title
        self.primary = primary
        if changed:
            self.shown = channels(self._fill())
            self._draw()

    def _focus(self, value):
        self.focused = value
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20:
            return
        if self.switch is not None:
            x = getattr(self, "thumb", self._thumb_target())
            self.thumb = x
            bg_pill = hex_color(self.shown)
            rounded(self, 1, 4, 49, 32, 13, fill=bg_pill,
                    outline="#a992ff" if self.focused else self.palette.border)
            self._thumb_img = smooth_circle_image(20, "#fafaff", bg_pill)
            self.create_image(x, 18, image=self._thumb_img)
            return
        inset = 2 if self.pressed and self.motion() else 0
        bg_pill = hex_color(self.shown)
        rounded(self, 1+inset, 1+inset, w-1-inset, h-1-inset, min(17, h/2),
                fill=bg_pill,
                outline="#a992ff" if self.focused else self.palette.border)
        if self.tint:
            x = 16 if self.title else w/2
            d = 10 if self.title else 16
            self._tint_img = smooth_circle_image(d, self.tint, bg_pill, self.palette.border)
            self.create_image(x, h/2, image=self._tint_img)
        offset = 13 if self.busy else 4 if self.tint else 0
        if self.busy:
            angle = int(time.monotonic()*360) % 360 if self.motion() else 35
            self.create_arc(12, h/2-6, 24, h/2+6, start=angle, extent=258,
                            style="arc", outline="#9d82ff", width=2)
        self._draw_title(w, h, offset)

    def _draw_title(self, w, h, offset):
        self.create_text(w/2+offset, h/2, text="Ищем…" if self.busy else self.title,
                         fill="#201739" if self.primary else self.palette.fg_text, font=self.font)

    def destroy(self):
        if self.animation:
            self.after_cancel(self.animation)
        if self.spinner:
            self.after_cancel(self.spinner)
        super().destroy()


class Slider(tk.Canvas):
    def __init__(self, parent, palette, low, high, step, value, changed, display):
        super().__init__(parent, bg=parent.cget("bg"), height=29, width=90,
                         highlightthickness=0, takefocus=True, cursor="hand2")
        self.palette = palette
        self.low, self.high, self.step = low, high, step
        self.value = value
        self.changed = changed
        self.display = display
        self.bind("<Configure>", lambda _: self._draw())
        self.bind("<FocusIn>", lambda _: self._draw())
        self.bind("<FocusOut>", lambda _: self._draw())
        self.bind("<Button-1>", self._move)
        self.bind("<B1-Motion>", self._move)
        self.bind("<Left>", lambda _: self._set(self.value-step))
        self.bind("<Right>", lambda _: self._set(self.value+step))
        self.bind("<Home>", lambda _: self._set(low))
        self.bind("<End>", lambda _: self._set(high))

    def _bounds(self):
        return 9, max(10, self.winfo_width()-49)

    def _move(self, event):
        self.focus_set()
        left, right = self._bounds()
        self._set(self.low + (event.x-left)/(right-left)*(self.high-self.low))

    def _set(self, value):
        val = max(self.low, min(self.high, self.low+round((value-self.low)/self.step)*self.step))
        val = int(val) if self.step == 1 else round(val, 2)
        if val != self.value:
            self.value = val
            self.changed(val)
            self._draw()
        return "break"

    def _draw(self):
        self.delete("all")
        left, right = self._bounds()
        x = left + (right-left)*(self.value-self.low)/(self.high-self.low)
        rounded(self, left-3, 11, right+3, 17, 3, fill=self.palette.bg_hover, outline="")
        rounded(self, left-3, 11, max(left+3,x+3), 17, 3, fill="#9d82ff", outline="")
        self.create_oval(x-7, 8, x+7, 22, fill=self.palette.canvas_bg, outline="", stipple="gray50")
        self.create_oval(x-7, 6, x+7, 20, fill="#f9f6ff",
                         outline="#8a65ff" if self.focus_get() == self else self.palette.border)
        self.create_text(self.winfo_width()-1, 14, text=self.display(self.value), anchor="e",
                         fill=self.palette.fg_muted, font=("Segoe UI", 9))


class EffectTile(PillButton):
    def __init__(self, parent, title, invoke, palette, motion, primary=False):
        super().__init__(parent, title, invoke, palette, motion, primary=primary)
        self.font.configure(size=9)
        self.configure(width=90, height=40)

    def _draw_title(self, w, h, offset):
        self.create_text(w/2, h/2, text=self.title, width=max(25, w-14),
                         justify="center", fill="#201739" if self.primary else self.palette.fg_text,
                         font=self.font)


class ThemeTile(PillButton):
    def __init__(self, parent, theme, active, invoke, palette, motion):
        self.theme = theme
        super().__init__(parent, theme.name, invoke, palette, motion, primary=active)
        self.font.configure(size=9)
        self.configure(width=118, height=57)

    def _draw_title(self, w, h, offset):
        bg_pill = hex_color(self.shown)
        self._dot_imgs = []
        for i, color in enumerate((self.theme.bg_main, self.theme.bg_elev, self.theme.fg_text)):
            x = w/2 - 15 + i*15
            img = smooth_circle_image(12, color, bg_pill, self.theme.border)
            self._dot_imgs.append(img)
            self.create_image(x, 15, image=img)
        self.create_text(w/2, h-17, text=self.title,
                         fill="#201739" if self.primary else self.palette.fg_text, font=self.font)


_PAINT = {"keyboard": "#ae95ff", "mouse": "#71dbec", "gamepad": "#86eac1", "pc": "#ffc087"}


def _device_symbol(canvas, role, x, y, color):
    if role == "mouse":
        rounded(canvas, x-8, y-12, x+8, y+12, 8, fill="", outline=color, width=2)
        canvas.create_line(x, y-11, x, y-2, fill=color, width=2, capstyle=tk.ROUND)
    elif role == "gamepad":
        rounded(canvas, x-15, y-7, x+15, y+7, 6, fill="", outline=color, width=2)
        canvas.create_line(x-10, y, x-4, y, fill=color, width=2, capstyle=tk.ROUND)
        canvas.create_line(x-7, y-3, x-7, y+3, fill=color, width=2, capstyle=tk.ROUND)
        for dx in (5, 9):
            canvas.create_oval(x+dx-1, y-1, x+dx+1, y+1, fill=color, outline="")
    elif role == "pc":
        rounded(canvas, x-8, y-12, x+8, y+12, 3, fill="", outline=color, width=2)
        canvas.create_oval(x-3, y-8, x+3, y-2, outline=color)
        canvas.create_oval(x-3, y+2, x+3, y+8, outline=color)
    elif role == "receiver":
        rounded(canvas, x-7, y-10, x+7, y+10, 4, fill="", outline=color, width=2)
        canvas.create_line(x-4, y-5, x+4, y-5, fill=color, width=2)
        canvas.create_oval(x-2, y+2, x+2, y+6, fill=color, outline="")
    else:
        rounded(canvas, x-14, y-8, x+14, y+8, 4, fill="", outline=color, width=2)
        for dy in (-3, 1):
            for dx in (-8, -4, 0, 4, 8):
                canvas.create_oval(x+dx-1, y+dy-1, x+dx+1, y+dy+1, fill=color, outline="")
        canvas.create_line(x-4, y+5, x+4, y+5, fill=color)


class DeviceCard(PillButton):
    def __init__(self, parent, item, active, invoke, palette, motion):
        self.item = item
        self.active = active
        self.caption = font.Font(family="Segoe UI", size=9)
        super().__init__(parent, item.display_name, invoke, palette, motion)
        self.configure(width=230, height=57)

    def _fill(self):
        palette = self.palette
        base = channels(palette.bg_hover if self.hover else palette.bg_card)
        if self.active:
            return hex_color(mix(base, (133, 99, 242), .31 if palette.is_dark else .20))
        return hex_color(base)

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 80:
            return
        palette = self.palette
        tint = _PAINT.get(self.item.role, _PAINT["pc"])
        color = tint if palette.is_dark else hex_color(mix(channels(tint), (25, 21, 40), .46))
        inset = 2 if self.pressed and self.motion() else 0
        rounded(self, 1+inset, 1+inset, w-1-inset, h-1-inset, 16,
                fill=hex_color(self.shown), outline=color if self.active or self.focused else palette.border)
        badge_bg = hex_color(mix(channels(palette.bg_elev), channels(tint), .14))
        rounded(self, 9+inset, 10+inset, 47-inset, h-10-inset, 12, fill=badge_bg, outline="")
        _device_symbol(self, self.item.role, 28, h/2, color)
        title = self.title
        while len(title) > 1 and self.font.measure(title + "…") > w-78:
            title = title[:-1]
        if title != self.title:
            title += "…"
        self.create_text(57, 20, text=title, anchor="w", fill=palette.fg_text, font=self.font)
        if not self.item.available:
            caption = "Подключение ожидается"
        elif self.item.role == "receiver":
            caption = "Док-станция / USB"
        else:
            caption = "RGB · подключено" if self.item.driver_factory else "Подключено · без RGB"
        self.create_text(57, 37, text=caption, anchor="w", fill=palette.fg_muted, font=self.caption)
        if self.active:
            self.create_oval(w-16, 24, w-10, 30, fill=color, outline="")


class ChoiceButton(PillButton):
    def __init__(self, parent, choices, selected, callback, palette, motion, width):
        self.choices = choices
        self.selected = selected
        self.callback = callback
        self.popup = None
        super().__init__(parent, choices.get(selected, "Выбрать"), self._open, palette, motion)
        self.configure(width=max(108, width*7))
        self.bind("<Down>", lambda _: self._activate())

    def _draw(self):
        super()._draw()
        w, h = self.winfo_width(), self.winfo_height()
        if w > 30:
            self.create_line(w-22, h/2-2, w-17, h/2+3, w-12, h/2-2,
                             fill=self.palette.fg_muted, width=2, capstyle=tk.ROUND, joinstyle=tk.ROUND)

    def _draw_title(self, w, h, offset):
        title = self.title
        if self.font.measure(title) > w-43:
            while title and self.font.measure(title + "…") > w-43:
                title = title[:-1]
            title += "…"
        self.create_text(14, h/2, text=title, anchor="w", fill=self.palette.fg_text, font=self.font)

    def _choose(self, key):
        self._close()
        self.selected = key
        self.set_primary(False, self.choices[key])
        self.callback(key)

    def _close(self, _=None):
        if self.popup is not None:
            popup, self.popup = self.popup, None
            popup.destroy()

    def _open(self):
        if self.popup is not None:
            self._close()
            return
        if not self.choices:
            return
        popup = tk.Toplevel(self)
        self.popup = popup
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(self.winfo_toplevel())
        popup.attributes("-topmost", True)
        pal = self.palette
        width = max(self.winfo_width(), 130, max(self.font.measure(v)+44 for v in self.choices.values()))
        height = min(len(self.choices), 7)*39 + 12
        x = min(self.winfo_rootx(), self.winfo_screenwidth()-width-12)
        y = self.winfo_rooty()+self.winfo_height()+6
        if y+height > self.winfo_screenheight()-34:
            y = self.winfo_rooty()-height-5
        canvas = tk.Canvas(popup, bg=pal.bg_card, highlightbackground=pal.border, highlightthickness=1)
        canvas.pack(fill="both", expand=True)
        frame = tk.Frame(canvas, bg=pal.bg_card)
        canvas.create_window((5, 5), window=frame, anchor="nw", width=width-10)
        canvas.configure(scrollregion=(0, 0, width, len(self.choices)*39+12))
        buttons = []
        for key, title in self.choices.items():
            button = PillButton(frame, ("✓   " if key == self.selected else "")+title,
                                lambda k=key: self._choose(k), pal, self.motion, primary=key == self.selected)
            button.pack(fill="x", pady=(0, 3))
            buttons.append(button)

        def focus_row(index):
            if len(buttons) > 7:
                canvas.yview_moveto(max(0, min(index, len(buttons)-7))/len(buttons))
            buttons[index].focus_set()
            return "break"

        def outside(event):
            if not (x <= event.x_root < x+width and y <= event.y_root < y+height):
                self._close()

        for i, button in enumerate(buttons):
            button.bind("<Up>", lambda _, j=i: focus_row((j-1) % len(buttons)))
            button.bind("<Down>", lambda _, j=i: focus_row((j+1) % len(buttons)))
        popup.bind("<Escape>", self._close)
        popup.bind("<Button-1>", outside, add="+")
        popup.bind("<MouseWheel>", lambda event: canvas.yview_scroll(-1 if event.delta > 0 else 1, "units"))
        popup.geometry(f"{width}x{height}+{x}+{y}")
        popup.deiconify()
        popup.grab_set()
        focus_row(list(self.choices).index(self.selected) if self.selected in self.choices else 0)
        if self.motion():
            def fade(step):
                if self.popup is not popup:
                    return
                popup.attributes("-alpha", min(1, .64+step*.09))
                if step < 4:
                    popup.after(16, fade, step+1)
            fade(0)

    def destroy(self):
        self._close()
        super().destroy()
