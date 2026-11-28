"""Rounded, keyboard-operable controls for the LumaKeys interface."""
import tkinter as tk
from tkinter import font

from preview import channels, hex_color, mix, rounded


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
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<space>", lambda _: self._activate())
        self.bind("<Return>", lambda _: self._activate())

    def _click(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.focus_set()
            self._activate()

    def _activate(self):
        if self.switch is None:
            self.invoke()
        else:
            self.switch = not self.switch
            if self.invoke(self.switch) is False:
                self.switch = not self.switch
            self._hover(self.hover)
        return "break"

    def _fill(self):
        if self.switch:
            return "#2b9b78" if self.hover else "#279574"
        if self.primary:
            return "#e0d6ff" if self.hover else "#cbbaff"
        return self.palette.bg_hover if self.hover else self.palette.bg_elev

    def _thumb_target(self):
        return 35 if self.switch else 15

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
            rounded(self, 1, 4, 49, 32, 13, fill=hex_color(self.shown),
                    outline="#a992ff" if self.focused else self.palette.border)
            self.create_oval(x-10, 8, x+10, 29, fill="#10101a", outline="", stipple="gray50")
            self.create_oval(x-10, 7, x+10, 27, fill="#fafaff", outline="")
            return
        rounded(self, 1, 1, w-1, h-1, min(17, h/2), fill=hex_color(self.shown),
                outline="#a992ff" if self.focused else self.palette.border)
        if self.tint:
            self.create_oval(12, h/2-4, 20, h/2+4, fill=self.tint, outline=self.palette.border)
        self.create_text(w/2+(4 if self.tint else 0), h/2, text=self.title,
                         fill="#201739" if self.primary else self.palette.fg_text, font=self.font)

    def destroy(self):
        if self.animation:
            self.after_cancel(self.animation)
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
