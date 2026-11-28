"""
Кастомная минималистичная палитра выбора цвета с живым предпросмотром на клавиатуре.
"""

from __future__ import annotations

import colorsys
import time
import tkinter as tk
from typing import Callable, Optional, Tuple

from theme import THEMES, ThemePalette, apply_window_backdrop

RGB = Tuple[int, int, int]

SV_SIZE = 220
HUE_W = 22
HUE_H = 220

SWATCHES: list[RGB] = [
    (124, 92, 255),
    (0, 229, 255),
    (255, 40, 75),
    (255, 115, 0),
    (255, 215, 0),
    (30, 235, 130),
    (45, 115, 255),
    (255, 50, 180),
    (255, 255, 255),
    (0, 0, 0),
]


def _rgb_to_hex(rgb: RGB) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _clamp255(v: int) -> int:
    return max(0, min(255, int(v)))


class ColorPickerDialog(tk.Toplevel):
    """Палитра с живым предпросмотром цвета прямо на клавиатуре."""

    def __init__(
        self,
        parent: tk.Misc,
        initial_color: RGB,
        title: str = "Выбор цвета",
        on_preview: Optional[Callable[[RGB], None]] = None,
        on_apply: Optional[Callable[[RGB], None]] = None,
        icon_path: Optional[str] = None,
        palette: Optional[ThemePalette] = None,
        accent: str = "#7C5CFF",
        accent_hover: str = "#9278FF",
        auto_save: bool = False,
    ) -> None:
        super().__init__(parent)
        self.pal = palette or THEMES["glass"]
        self.accent = accent
        self.accent_hover = accent_hover
        self.auto_save = auto_save

        self.title(title)
        self.resizable(False, False)
        self.configure(bg=self.pal.bg_main)
        self.transient(parent)  # type: ignore[arg-type]
        self.grab_set()
        if icon_path:
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass

        self.initial_color = initial_color
        self.on_preview = on_preview
        self.on_apply = on_apply
        self.result: Optional[RGB] = None
        self._last_preview_t = 0.0
        self._updating_ui = False

        h, s, v = colorsys.rgb_to_hsv(initial_color[0] / 255.0, initial_color[1] / 255.0, initial_color[2] / 255.0)
        self.hue = h
        self.sat = s
        self.val = v

        self._sv_img = tk.PhotoImage(width=SV_SIZE, height=SV_SIZE)
        self._hue_img = tk.PhotoImage(width=HUE_W, height=HUE_H)

        self._build_ui()
        self._render_hue_bar()
        self._render_sv_box()
        self._update_controls_from_hsv(preview=False)

        self.protocol("WM_DELETE_WINDOW", self._apply if self.auto_save else self._cancel)
        self._center_over_parent(parent)
        apply_window_backdrop(self, is_dark=self.pal.is_dark, use_glass=self.pal.use_glass)
        if self.pal.alpha < 1.0:
            try:
                self.attributes("-alpha", self.pal.alpha)
            except Exception:
                pass

        if not self.auto_save:
            self._emit_preview(force=True)

    def _center_over_parent(self, parent: tk.Misc) -> None:
        self.update_idletasks()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        w = self.winfo_width()
        h = self.winfo_height()
        x = max(20, px + (pw - w) // 2)
        y = max(20, py + (ph - h) // 2)
        self.geometry(f"+{x}+{y}")

    def _build_ui(self) -> None:
        p = self.pal
        root = tk.Frame(self, bg=p.bg_main, padx=16, pady=14)
        root.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            root,
            text="Двигайте курсор по палитре — цвет сразу виден на устройстве",
            bg=p.bg_main,
            fg=p.fg_muted,
            font=("Segoe UI", 8),
        ).pack(anchor=tk.W, pady=(0, 10))

        top = tk.Frame(root, bg=p.bg_main)
        top.pack(fill=tk.X)

        self.sv_canvas = tk.Canvas(
            top, width=SV_SIZE, height=SV_SIZE, bg="#000000", highlightthickness=1, highlightbackground=p.border, cursor="crosshair"
        )
        self.sv_canvas.pack(side=tk.LEFT)
        self.sv_canvas.create_image(0, 0, anchor=tk.NW, image=self._sv_img)
        self._sv_cursor = self.sv_canvas.create_oval(-6, -6, 6, 6, outline="#FFFFFF", width=2)
        self.sv_canvas.bind("<Button-1>", self._on_sv_event)
        self.sv_canvas.bind("<B1-Motion>", self._on_sv_event)

        self.hue_canvas = tk.Canvas(
            top, width=HUE_W, height=HUE_H, bg="#000000", highlightthickness=1, highlightbackground=p.border, cursor="sb_v_double_arrow"
        )
        self.hue_canvas.pack(side=tk.LEFT, padx=(10, 14))
        self.hue_canvas.create_image(0, 0, anchor=tk.NW, image=self._hue_img)
        self._hue_line = self.hue_canvas.create_rectangle(0, 0, HUE_W, 4, outline="#FFFFFF", width=2)
        self.hue_canvas.bind("<Button-1>", self._on_hue_event)
        self.hue_canvas.bind("<B1-Motion>", self._on_hue_event)

        side = tk.Frame(top, bg=p.bg_card, highlightthickness=1, highlightbackground=p.border, padx=12, pady=10, width=210)
        side.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        side.pack_propagate(False)

        prev_row = tk.Frame(side, bg=p.bg_card)
        prev_row.pack(fill=tk.X, pady=(0, 10))
        self.old_swatch = tk.Label(prev_row, text="Было", bg=_rgb_to_hex(self.initial_color), fg="#FFFFFF", font=("Segoe UI", 8), height=2)
        self.old_swatch.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.new_swatch = tk.Label(prev_row, text="Стало", bg=_rgb_to_hex(self.initial_color), fg="#FFFFFF", font=("Segoe UI Semibold", 8), height=2)
        self.new_swatch.pack(side=tk.LEFT, fill=tk.X, expand=True)

        hex_row = tk.Frame(side, bg=p.bg_card)
        hex_row.pack(fill=tk.X, pady=(0, 10))
        tk.Label(hex_row, text="HEX", bg=p.bg_card, fg=p.fg_muted, font=("Segoe UI", 9), width=4, anchor=tk.W).pack(side=tk.LEFT)
        self.hex_var = tk.StringVar(value=_rgb_to_hex(self.initial_color).upper())
        self.hex_entry = tk.Entry(
            hex_row,
            textvariable=self.hex_var,
            bg=p.bg_elev,
            fg=p.fg_text,
            insertbackground=p.fg_text,
            relief=tk.FLAT,
            font=("Consolas", 10),
        )
        self.hex_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=3)
        self.hex_entry.bind("<Return>", self._on_hex_commit)
        self.hex_entry.bind("<FocusOut>", self._on_hex_commit)

        self.rgb_vars = [tk.IntVar(value=c) for c in self.initial_color]
        self.rgb_val_labels: list[tk.Label] = []
        for idx, (lbl, col_fg) in enumerate([("R", "#FF5C77"), ("G", "#2EE59D"), ("B", "#4DA6FF")]):
            row = tk.Frame(side, bg=p.bg_card)
            row.pack(fill=tk.X, pady=3)
            tk.Label(row, text=lbl, bg=p.bg_card, fg=col_fg, font=("Segoe UI Bold", 9), width=2).pack(side=tk.LEFT)
            sc = tk.Scale(
                row,
                from_=0,
                to=255,
                orient=tk.HORIZONTAL,
                variable=self.rgb_vars[idx],
                showvalue=False,
                bg=p.bg_card,
                fg=p.fg_text,
                troughcolor=p.bg_elev,
                highlightthickness=0,
                bd=0,
                sliderrelief=tk.FLAT,
                command=lambda _v, i=idx: self._on_rgb_slider(i),
            )
            sc.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)
            vl = tk.Label(row, text="0", bg=p.bg_card, fg=p.fg_text, font=("Consolas", 9), width=3, anchor=tk.E)
            vl.pack(side=tk.RIGHT)
            self.rgb_val_labels.append(vl)

        sw_row = tk.Frame(root, bg=p.bg_main)
        sw_row.pack(fill=tk.X, pady=(12, 12))
        for rgb in SWATCHES:
            b = tk.Button(
                sw_row,
                bg=_rgb_to_hex(rgb),
                relief=tk.FLAT,
                bd=0,
                height=1,
                cursor="hand2",
                command=lambda c=rgb: self._select_preset(c),
            )
            b.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2, ipady=4)

        btn_row = tk.Frame(root, bg=p.bg_main)
        btn_row.pack(fill=tk.X)

        cancel_btn = tk.Button(
            btn_row,
            text="Отмена",
            command=self._cancel,
            bg=p.bg_elev,
            fg=p.fg_text,
            activebackground=p.bg_hover,
            activeforeground=p.fg_text,
            relief=tk.FLAT,
            font=("Segoe UI", 9),
            padx=16,
            pady=7,
            cursor="hand2",
        )
        if not self.auto_save:
            cancel_btn.pack(side=tk.RIGHT, padx=(8, 0))

        apply_btn = tk.Button(
            btn_row,
            text="Готово" if self.auto_save else "Применить",
            command=self._apply,
            bg=self.accent,
            fg="#FFFFFF",
            activebackground=self.accent_hover,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI Semibold", 9),
            padx=20,
            pady=7,
            cursor="hand2",
        )
        apply_btn.pack(side=tk.RIGHT)

    def _render_hue_bar(self) -> None:
        buf = bytearray(HUE_W * HUE_H * 3)
        idx = 0
        for y in range(HUE_H):
            h = y / max(1, HUE_H - 1)
            r, g, b = colorsys.hsv_to_rgb(h, 1.0, 1.0)
            row = bytes((int(r * 255), int(g * 255), int(b * 255))) * HUE_W
            buf[idx:idx + len(row)] = row
            idx += len(row)
        header = f"P6\n{HUE_W} {HUE_H}\n255\n".encode("ascii")
        self._hue_img.configure(data=header + bytes(buf))

    def _render_sv_box(self) -> None:
        hr, hg, hb = colorsys.hsv_to_rgb(self.hue, 1.0, 1.0)
        hr255, hg255, hb255 = hr * 255.0, hg * 255.0, hb * 255.0
        dr, dg, db = hr255 - 255.0, hg255 - 255.0, hb255 - 255.0
        denom = float(SV_SIZE - 1)
        s_vals = [x / denom for x in range(SV_SIZE)]
        buf = bytearray(SV_SIZE * SV_SIZE * 3)
        idx = 0
        for y in range(SV_SIZE):
            v = 1.0 - (y / denom)
            base = 255.0 * v
            vr, vg, vb = dr * v, dg * v, db * v
            for s in s_vals:
                buf[idx] = int(base + vr * s)
                buf[idx + 1] = int(base + vg * s)
                buf[idx + 2] = int(base + vb * s)
                idx += 3
        header = f"P6\n{SV_SIZE} {SV_SIZE}\n255\n".encode("ascii")
        self._sv_img.configure(data=header + bytes(buf))

    def _current_rgb(self) -> RGB:
        r, g, b = colorsys.hsv_to_rgb(self.hue, self.sat, self.val)
        return (_clamp255(round(r * 255)), _clamp255(round(g * 255)), _clamp255(round(b * 255)))

    def _on_sv_event(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        x = max(0, min(SV_SIZE - 1, event.x))
        y = max(0, min(SV_SIZE - 1, event.y))
        self.sat = x / float(SV_SIZE - 1)
        self.val = 1.0 - (y / float(SV_SIZE - 1))
        self._update_controls_from_hsv(preview=True)

    def _on_hue_event(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        y = max(0, min(HUE_H - 1, event.y))
        self.hue = y / float(HUE_H - 1)
        self._render_sv_box()
        self._update_controls_from_hsv(preview=True)

    def _on_rgb_slider(self, _idx: int) -> None:
        if self._updating_ui:
            return
        r, g, b = (v.get() for v in self.rgb_vars)
        self.hue, self.sat, self.val = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        self._render_sv_box()
        self._update_controls_from_hsv(preview=True)

    def _on_hex_commit(self, _e: tk.Event) -> None:  # type: ignore[type-arg]
        txt = self.hex_var.get().strip().lstrip("#")
        if len(txt) == 6:
            try:
                rgb = (int(txt[0:2], 16), int(txt[2:4], 16), int(txt[4:6], 16))
                self._select_preset(rgb)
            except ValueError:
                pass

    def _select_preset(self, rgb: RGB) -> None:
        self.hue, self.sat, self.val = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
        self._render_sv_box()
        self._update_controls_from_hsv(preview=True, force_preview=True)

    def _update_controls_from_hsv(self, preview: bool = True, force_preview: bool = False) -> None:
        self._updating_ui = True
        rgb = self._current_rgb()
        hex_s = _rgb_to_hex(rgb)
        lum = rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114
        fg_c = "#111111" if lum > 145 else "#FFFFFF"

        self.new_swatch.configure(bg=hex_s, fg=fg_c)
        self.hex_var.set(hex_s.upper())
        for i, val in enumerate(rgb):
            self.rgb_vars[i].set(val)
            self.rgb_val_labels[i].configure(text=str(val))

        cx = int(self.sat * (SV_SIZE - 1))
        cy = int((1.0 - self.val) * (SV_SIZE - 1))
        self.sv_canvas.coords(self._sv_cursor, cx - 6, cy - 6, cx + 6, cy + 6)
        self.sv_canvas.itemconfigure(self._sv_cursor, outline="#111111" if lum > 180 else "#FFFFFF")

        hy = int(self.hue * (HUE_H - 1))
        self.hue_canvas.coords(self._hue_line, 0, max(0, hy - 2), HUE_W, min(HUE_H, hy + 2))

        self._updating_ui = False
        if preview:
            self._emit_preview(force=force_preview)

    def _emit_preview(self, force: bool = False) -> None:
        if not self.on_preview:
            return
        now = time.monotonic()
        if not force and (now - self._last_preview_t) < 0.025:
            return
        self._last_preview_t = now
        self.on_preview(self._current_rgb())

    def _apply(self) -> None:
        rgb = self._current_rgb()
        self.result = rgb
        if self.on_apply:
            self.on_apply(rgb)
        self.destroy()

    def _cancel(self) -> None:
        self.result = None
        if self.on_preview:
            self.on_preview(self.initial_color)
        self.destroy()
