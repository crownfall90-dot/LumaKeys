"""LumaKeys desktop application."""
from __future__ import annotations

import colorsys
import ctypes
from ctypes import wintypes
from pathlib import Path
from queue import Empty, SimpleQueue
import random
import sys
from threading import Thread
import tkinter as tk
from tkinter import messagebox, simpledialog
import webbrowser

from autostart import is_autostart_enabled, set_autostart
from boot_restore import desktop_control, restore_before_sign_in
from color_picker import ColorPickerDialog
from controls import ChoiceButton, ColorDot, DeviceCard, EffectTile, PillButton, Slider, ThemeTile, smooth_circle_image
from drivers import discover_visible_devices
from drivers.base import DeviceCandidate, KeyDef
from drivers.dark_project_kd87a import build_kd87a_keymap
from effects import EffectEngine, SOFTWARE_EFFECTS
from preview import KeyboardPreview, hex_color
from settings import (APP_DIR, APP_NAME, CONFIG_PATH, DEFAULT_LIGHT, RESOURCE_DIR, load_settings,
                      read_object, remember_effect_palette, rgb, save_settings, select_effect_palette)
from theme import THEMES, apply_window_backdrop
from tray import PowerRequests, TrayIcon
from updater import APP_VERSION, check_for_update, download_update, launch_installer_and_reopen

ICON = RESOURCE_DIR / "lumakeys.ico"
ACCENT = "#a992ff"
KINDS = {"software": "Эффекты приложения", "hardware": "Эффекты клавиатуры", "perkey": "Цвет по клавишам"}
EFFECTS = dict(SOFTWARE_EFFECTS)
SHARED_ID = "desk:shared"


class LumaKeys(tk.Tk):
    def __init__(self, minimized=False):
        super().__init__()
        self.withdraw()
        self.title(APP_NAME)
        self.geometry("1210x800")
        self.minsize(1010, 710)
        if ICON.is_file():
            self.iconbitmap(str(ICON))
        self.option_add("*Font", "{Segoe UI} 10")
        self.config_data = load_settings()
        self.devices = self.config_data.setdefault("devices", {})
        self.palette = THEMES.get(self.config_data.get("theme"), THEMES["glass"])
        self.motion = self.config_data.get("motion", True)
        self.candidate = None
        self.candidates = []
        self.focus_id = self.config_data.get("focused_device")
        focus_info = self.config_data.get("focused_device_info") or {}
        self.remembered_focus = (DeviceCandidate(self.focus_id, focus_info["name"], "Ожидание подключения",
                                                None, role=focus_info["role"], can_sync=False, available=False)
                                 if self.focus_id and {"name", "role"} <= focus_info.keys() else None)
        self.sync_enabled = self.config_data.get("sync_enabled")
        self.sidebar_signature = None
        self.kb = self.engine = None
        self.mouse = None
        self.mouse_dpi = None
        self.demo_keys = build_kd87a_keymap()
        self.offline_preview = {
            "keyboard": self.demo_keys,
            "mouse": [KeyDef("Подсветка", 0, 0, 0)],
            "gamepad": [KeyDef("Левый стик", 0, 0, 0), KeyDef("Правый стик", 1, 1, 1)],
            "pc": [KeyDef("Подсветка", 0, 0, 0)],
        }
        self.light = DEFAULT_LIGHT.copy()
        self.brush = (162, 136, 255)
        self.page = "lighting"
        self.page_motion = None
        self.apply_job = None
        self.save_job = None
        self.color_buttons = {}
        self.effect_tiles = {}
        self.palette_slot = "color1"
        self.power_button = None
        self.rainbow_button = None
        self.update_button = None
        self.available_update = None
        self.updating = False
        self.backdrop_theme = None
        self.ui_ready = False
        self.background = minimized
        self.update_checked = False
        self.open_requested = None
        self.scan_active = False
        self.scan_again = False
        self.scan_manual = False
        self.scan_timer = None
        self.applied = False
        self.closing = False
        self.power_paused = False
        self.saving_error = False
        self.messages = SimpleQueue()
        self.power_requests = PowerRequests()
        self.autostart_on = (set_autostart(True) if "autostart" not in self.config_data else
                             is_autostart_enabled())
        if "autostart" not in self.config_data and self.autostart_on:
            self.config_data["autostart"] = True
            self._save()
        self.tray = TrayIcon(APP_NAME, str(ICON), lambda: self.messages.put("show"), [
            ("Открыть Luma", lambda: self.messages.put("show")),
            ("Включить / выключить подсветку", lambda: self.messages.put("power")),
            ("Закрыть интерфейс", lambda: self.messages.put("background")),
            ("Завершить фоновые эффекты", lambda: self.messages.put("quit")),
        ], on_power=self.power_requests.notify,
            show_icon=not minimized or self.config_data.get("minimize_to_tray", True),
            on_device_change=lambda: self.messages.put("device_change"))
        self.tray.start()
        self.protocol("WM_DELETE_WINDOW", self._close_window)
        self.bind("<Map>", self._window_visibility)
        self.bind("<Unmap>", self._window_visibility)
        if not minimized:
            self._show()
        self.after(0, self._scan)
        self.after(80, self._poll)

    def _label(self, parent, text, size=10, muted=False, weight="normal"):
        return tk.Label(parent, text=text, bg=parent.cget("bg"),
                        fg=self.palette.fg_muted if muted else self.palette.fg_text,
                        font=("Segoe UI", size, weight), anchor="w", borderwidth=0)

    def _button(self, parent, text, command, primary=False, tint=None):
        return PillButton(parent, text, command, self.palette, lambda: self.motion,
                          primary=primary, tint=tint)

    def _combo(self, parent, choices, selected, callback, width=25):
        return ChoiceButton(parent, choices, selected, callback, self.palette, lambda: self.motion, width)

    def _build(self, animate=False):
        self.ui_ready = True
        if self.page_motion:
            self.after_cancel(self.page_motion)
            self.page_motion = None
        for child in self.winfo_children():
            child.destroy()
        pal = self.palette
        self.configure(bg=pal.bg_main)
        top = tk.Frame(self, bg=pal.bg_main)
        top.pack(fill="x", padx=32, pady=(20, 14))
        logo = tk.Canvas(top, width=37, height=37, bg=pal.bg_main, highlightthickness=0)
        logo.pack(side="left", padx=(0, 10))
        self._logo_img = smooth_circle_image(35, "#a992ff", pal.bg_main)
        logo.create_image(18.5, 18.5, image=self._logo_img)
        logo.create_line(11, 12, 11, 25, 24, 25, fill="#201638", width=3, capstyle=tk.ROUND, joinstyle=tk.ROUND)
        logo.create_line(25, 10, 25, 19, fill="#201638", width=2, capstyle=tk.ROUND)
        logo.create_line(20.5, 14.5, 29.5, 14.5, fill="#201638", width=2, capstyle=tk.ROUND)
        self._label(top, APP_NAME, 16, weight="bold").pack(side="left")
        nav = self._button(top, "⚙  Настройки" if self.page == "lighting" else "‹  Подсветка",
                           self._navigate)
        nav.pack(side="right")
        if self.available_update is not None:
            label = "Загрузка…" if self.updating else f"⬇  Загрузить обновление v{self.available_update.version}"
            self.update_button = self._button(top, label, self._start_update, primary=True)
            self.update_button.pack(side="right", padx=(0, 10))
        else:
            self.update_button = None
        self.stage = tk.Frame(self, bg=pal.bg_main)
        self.stage.pack(fill="both", expand=True, padx=32, pady=(0, 17))
        self.footer = self._label(self, "", 9, muted=True)
        self.footer.pack(fill="x", padx=32, pady=(0, 12))
        self._page(animate)
        if self.backdrop_theme != pal.id:
            self.backdrop_theme = pal.id
            apply_window_backdrop(self, pal.is_dark, pal.use_glass)

    def _page(self, animate=False):
        if not self.ui_ready:
            return
        if self.page_motion:
            self.after_cancel(self.page_motion)
            self.page_motion = None
        for child in self.stage.winfo_children():
            child.destroy()
        self.body = tk.Frame(self.stage, bg=self.palette.bg_main)
        self.body.place(x=0, y=0, relwidth=1, relheight=1)
        if self.page == "lighting":
            self._lighting_page()
        else:
            self._settings_page()
        self._status()
        if animate and self.motion:
            body = self.body
            def slide(step):
                if not body.winfo_exists():
                    return
                offset = round(18 * (1 - step/10)**3)
                body.place_configure(y=offset, height=-offset)
                self.page_motion = self.after(16, slide, step+1) if step < 10 else None
            slide(0)

    def _navigate(self):
        self.page = "settings" if self.page == "lighting" else "lighting"
        self._build(animate=True)

    def _devices_panel(self):
        pal = self.palette
        sidebar = tk.Frame(self.body, bg=pal.bg_main, width=234)
        sidebar.pack(side="left", fill="y", padx=(0, 18))
        sidebar.pack_propagate(False)
        heading = tk.Frame(sidebar, bg=pal.bg_main)
        heading.pack(fill="x", pady=(4, 13))
        self._label(heading, "Устройства", 16, weight="bold").pack(side="left")
        self.device_count = self._label(heading, "", 10, muted=True)
        self.device_count.pack(side="right", padx=(2, 3))
        sync = tk.Frame(sidebar, bg=pal.bg_card, padx=11, pady=9)
        sync.pack(fill="x", pady=(0, 11))
        names = tk.Frame(sync, bg=pal.bg_card)
        names.pack(side="left", fill="x", expand=True)
        self._label(names, "Общий эффект", 10, weight="bold").pack(fill="x")
        self.sync_caption = self._label(names, "", 9, muted=True)
        self.sync_caption.pack(fill="x", pady=(2, 0))
        self.sync_switch = PillButton(sync, "Общий эффект", self._set_sync, pal, lambda: self.motion,
                                      switch=bool(self.sync_enabled))
        self.sync_switch.pack(side="right")
        self.device_rail = tk.Canvas(sidebar, bg=pal.bg_main, borderwidth=0, highlightthickness=0)
        self.device_rail.pack(fill="both", expand=True)
        self.device_list = tk.Frame(self.device_rail, bg=pal.bg_main)
        pane = self.device_rail.create_window((0, 0), window=self.device_list, anchor="nw", width=234)
        self.device_rail.bind("<Configure>", lambda event: self.device_rail.itemconfigure(pane, width=event.width))
        self.device_list.bind("<Configure>", lambda _: self.device_rail.configure(scrollregion=self.device_rail.bbox("all")))
        self.device_rail.bind("<MouseWheel>", self._scroll_devices)
        self.scan_button = self._button(sidebar, "⌕  Найти устройства", lambda: self._scan(manual=True))
        self.scan_button.pack(side="bottom", fill="x", pady=(11, 0))
        if self.sync_enabled and self.focus_id:
            self._button(sidebar, "Общий обзор", self._show_overview).pack(side="bottom", fill="x", pady=(7, 0))
        self.sidebar_signature = None
        self._update_devices()

    def _scroll_devices(self, event):
        area = self.device_rail.bbox("all")
        if area and area[3] > self.device_rail.winfo_height():
            self.device_rail.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _color_dot(self, parent, color, command):
        dot = ColorDot(parent, hex_color(color), command, self.palette, size=24)
        dot.pack(side="left", padx=2)

    def _lighting_page(self):
        self.color_buttons = {}
        self.effect_tiles = {}
        self.rainbow_button = None
        panel = tk.Frame(self.body, bg=self.palette.bg_main)
        panel.pack(side="right", fill="both", expand=True)
        self._devices_panel()
        line = tk.Frame(panel, bg=panel.cget("bg"))
        line.pack(fill="x", pady=(0, 13))
        heading = {
            "mouse": "Подсветка мыши",
            "desk": "Синхронизация",
            "sync": "Все устройства",
            "pc": "Подсветка ПК и вентиляторов",
            "gamepad": "Подсветка геймпада",
        }.get(self.device_role, "Подсветка")
        focused = self._focused_device()
        if focused:
            heading = {"mouse": "Подсветка мыши", "gamepad": "Подсветка геймпада",
                       "pc": "Подсветка ПК", "keyboard": "Подсветка клавиатуры"}.get(focused.role, heading)
        title = tk.Frame(line, bg=line.cget("bg"))
        title.pack(side="left", fill="x", expand=True)
        if focused and focused.available and not focused.driver_factory:
            self._label(title, focused.display_name, 24, weight="bold").pack(fill="x")
            self._label(title, "Устройство подключено", 10, muted=True).pack(fill="x", pady=(2, 0))
            card = tk.Frame(panel, bg=self.palette.bg_card, padx=24, pady=24)
            card.pack(fill="both", expand=True)
            if focused.role == "receiver":
                self._label(card, "USB-приёмник 8BitDo", 17, weight="bold").pack(fill="x")
                self._label(card, "Док-станция заряжает контроллер. Windows видит USB-приёмник 2.4G.",
                            10, muted=True).pack(fill="x", pady=(8, 4))
                self._label(card, "Включите контроллер и выберите карточку «8BitDo Ultimate 2» для настройки RGB.",
                            10, muted=True).pack(fill="x")
                return
            self._label(card, "Подсветка недоступна", 17, weight="bold").pack(fill="x")
            self._label(card, "Для устройства нужен совместимый драйвер RGB.", 10, muted=True).pack(fill="x", pady=(8, 15))
            self._button(card, "Совместимость OpenRGB ↗", lambda: webbrowser.open("https://openrgb.org/devices.html")).pack(anchor="w")
            return
        self._label(title, heading, 26, weight="bold").pack(fill="x")
        device = focused or self.candidate
        if device and device.role not in {"desk", "sync"}:
            caption = device.display_name + (" · Ожидание подключения" if not device.available else "")
            self._label(title, caption, 10, muted=True).pack(fill="x", pady=(1, 0))
        elif self.sync_enabled:
            self._label(title, "Общий профиль · устройства в списке слева", 10, muted=True).pack(fill="x", pady=(1, 0))
        self.power_button = self._button(
            line, "⏻  Включить" if self.light["disabled"] else "⏻  Выключить",
            self._toggle_lights, primary=self.light["disabled"],
        )
        self.power_button.pack(side="right", pady=8)
        if self.mouse is not None and self.mouse_dpi and (not focused or focused.role == "mouse"):
            values = sorted({self.mouse_dpi, *self.mouse.dpi_presets})
            dpi_combo = self._combo(line, {value: f"{value} DPI" for value in values},
                                    self.mouse_dpi, self._change_dpi, 12)
            dpi_combo.pack(side="right", padx=(0, 10), pady=10)
        pal = self.palette
        work = tk.Frame(panel, bg=pal.bg_card, highlightbackground=pal.border, highlightthickness=1)
        work.pack(side="bottom", fill="x", pady=(11, 0))
        kind = self.light["kind"]
        choices = self._supported_kinds()
        key = "mode" if kind == "hardware" else "effect"

        top = tk.Frame(work, bg=pal.bg_card)
        top.pack(fill="x", padx=12, pady=(9, 6))
        self._label(top, "Эффекты" if kind != "perkey" else "Настройка зон", 12, weight="bold").pack(side="left")
        labels = {"software": "Анимации", "hardware": "Встроенные", "perkey": "По зонам"}
        if len(choices) > 1:
            for value in reversed(choices):
                button = self._button(top, labels[value], lambda mode=value: self._pick_kind(mode),
                                      primary=value == kind)
                button.configure(height=30)
                button.pack(side="right", padx=(3, 0))
        elif kind != "perkey":
            self._label(top, "Автосохранение", 9, muted=True).pack(side="right")

        quick_colors = (
            (124, 92, 255), (0, 229, 255), (255, 40, 75), (255, 115, 0),
            (255, 215, 0), (30, 235, 130), (45, 115, 255), (255, 255, 255),
        )
        if kind == "perkey":
            row = tk.Frame(work, bg=pal.bg_card)
            row.pack(fill="x", padx=12, pady=(0, 8))
            brush_btn = self._button(row, "Кисть", lambda: self._choose_color("brush"), tint=hex_color(self.brush))
            brush_btn.pack(side="left", padx=(0, 6))
            self.color_buttons["brush"] = brush_btn
            self._button(row, "Залить", lambda: self._fill(self.brush)).pack(side="left", padx=(0, 6))
            self._button(row, "Очистить", lambda: self._fill((0, 0, 0))).pack(side="left", padx=(0, 6))
            self._profiles_menu(row)
            for color in quick_colors:
                self._color_dot(row, color, lambda c=color: self._quick_brush(c))
        else:
            self._effect_grid(work, key)
            self._palette_strip(work, kind, quick_colors)
        self.preview = KeyboardPreview(panel, self)
        self.preview.configure(height=190)
        self.preview.pack(fill="both", expand=True)

    def _effect_grid(self, parent, key):
        pal = self.palette
        grid = tk.Frame(parent, bg=pal.bg_card)
        grid.pack(fill="x", padx=10, pady=(0, 5))
        modes = self._available_effects()
        columns = 6 if len(modes) > 15 else min(5, max(1, len(modes)))
        for column in range(columns):
            grid.grid_columnconfigure(column, weight=1, uniform="effects")
        for index, (value, title) in enumerate(modes.items()):
            row, column = divmod(index, columns)
            tile = EffectTile(grid, title, lambda v=value: self._change(key, v),
                              pal, lambda: self.motion, primary=value == self.light[key])
            tile.configure(height=30)
            tile.grid(row=row, column=column, sticky="ew", padx=2, pady=2)
            self.effect_tiles[value] = tile

    def _software_palette(self):
        pal = self.light.get("palette")
        if not isinstance(pal, list) or len(pal) < 2:
            pal = [list(self.light.get("color1", [124, 92, 255])),
                   list(self.light.get("color2", [0, 229, 255]))]
        pal = [list(c[:3]) for c in pal[:7]]
        self.light["palette"] = pal
        self.light["color1"] = list(pal[0])
        self.light["color2"] = list(pal[1])
        return pal

    def _get_slot_color(self, key):
        if key == "brush":
            return self.brush
        if key.startswith("pal:"):
            idx = int(key.split(":", 1)[1])
            pal = self._software_palette()
            return rgb(pal[idx] if 0 <= idx < len(pal) else pal[0])
        return rgb(self.light[key])

    def _set_slot_color(self, key, color):
        c_list = list(color)
        if key.startswith("pal:"):
            idx = int(key.split(":", 1)[1])
            pal = self._software_palette()
            if 0 <= idx < len(pal):
                pal[idx] = c_list
                if idx == 0:
                    self.light["color1"] = list(c_list)
                elif idx == 1:
                    self.light["color2"] = list(c_list)
        else:
            self.light[key] = c_list

    def _palette_strip(self, parent, kind, quick_colors):
        pal = self.palette
        strip = tk.Frame(parent, bg=pal.bg_card)
        strip.pack(fill="x", padx=12, pady=(2, 4))
        self._label(strip, "Палитра", 9, muted=True).pack(side="left", padx=(0, 6))
        if kind == "hardware":
            colors = ("hw_color",)
        else:
            sw_pal = self._software_palette()
            colors = tuple(f"pal:{i}" for i in range(len(sw_pal)))
        if self.palette_slot not in colors:
            self.palette_slot = colors[0]
        for number, key in enumerate(colors, 1):
            label = str(number) if len(colors) > 2 else (f"Цвет {number}" if len(colors) == 2 else "Цвет")
            chip = self._button(strip, label, lambda k=key: self._select_palette_slot(k),
                                primary=key == self.palette_slot, tint=hex_color(self._get_slot_color(key)))
            chip.configure(height=28, width=38 if len(colors) > 2 else 78)
            chip.pack(side="left", padx=(0, 3))
            self.color_buttons[key] = chip
        if kind == "software":
            if len(colors) < 7:
                add_btn = self._button(strip, "+", self._add_palette_color)
                add_btn.configure(height=28, width=28)
                add_btn.pack(side="left", padx=(0, 2))
            if len(colors) > 2:
                rem_btn = self._button(strip, "−", self._remove_palette_color)
                rem_btn.configure(height=28, width=28)
                rem_btn.pack(side="left", padx=(0, 4))
        for color in quick_colors:
            self._color_dot(strip, color, lambda c=color: self._quick_color(self.palette_slot, c))
        custom = self._button(strip, "Свой", lambda: self._choose_color(self.palette_slot))
        custom.configure(height=28, width=56)
        custom.pack(side="left", padx=(4, 0))
        if kind == "software":
            rnd = self._button(strip, "🎲", self._random_palette)
            rnd.configure(height=28, width=34)
            rnd.pack(side="left", padx=(3, 0))
            dir_lbl = "⇄ →" if self.light.get("direction", 1) >= 0 else "⇄ ←"
            self.dir_button = self._button(strip, dir_lbl, self._toggle_direction)
            self.dir_button.configure(height=28, width=48)
            self.dir_button.pack(side="right")
        if kind == "hardware" and self.kb.supports_rainbow_flag:
            self.rainbow_button = self._button(
                strip, "Спектр", lambda: self._change("rainbow", not self.light["rainbow"]),
                primary=self.light["rainbow"],
            )
            self.rainbow_button.configure(height=30)
            self.rainbow_button.pack(side="right")
        sliders = tk.Frame(parent, bg=pal.bg_card)
        sliders.pack(fill="x", padx=12, pady=(3, 5))
        if kind == "hardware":
            self._scale(sliders, "Яркость", "hw_brightness", 1, self.kb.max_brightness, 1)
            self._scale(sliders, "Скорость", "hw_speed", 1, self.kb.max_speed, 1)
        else:
            self._scale(sliders, "Яркость", "brightness", 0, 1, .01)
            self._scale(sliders, "Скорость", "speed", .1, 4.0, .05)
            sliders2 = tk.Frame(parent, bg=pal.bg_card)
            sliders2.pack(fill="x", padx=12, pady=(0, 6))
            self._scale(sliders2, "Сдвиг ↔", "offset_x", -1.0, 1.0, .05)
            self._scale(sliders2, "Сдвиг ↕", "offset_y", -1.0, 1.0, .05)

    def _select_palette_slot(self, key):
        self.palette_slot = key
        for color_key, widget in self.color_buttons.items():
            widget.set_primary(color_key == key)

    def _add_palette_color(self):
        pal = self._software_palette()
        if len(pal) >= 7:
            return
        hue = (len(pal) * 0.6180339887 + random.random() * 0.15) % 1.0
        new_c = [int(v * 255) for v in colorsys.hsv_to_rgb(hue, 0.9, 1.0)]
        pal.append(new_c)
        self.palette_slot = f"pal:{len(pal) - 1}"
        remember_effect_palette(self.light)
        self._page()
        self._schedule_apply(16)
        self._schedule_save()

    def _remove_palette_color(self):
        pal = self._software_palette()
        if len(pal) <= 2:
            return
        pal.pop()
        if self.palette_slot.startswith("pal:"):
            idx = int(self.palette_slot.split(":", 1)[1])
            if idx >= len(pal):
                self.palette_slot = f"pal:{len(pal) - 1}"
        remember_effect_palette(self.light)
        self._page()
        self._schedule_apply(16)
        self._schedule_save()

    def _toggle_direction(self):
        cur = self.light.get("direction", 1)
        new_dir = -1 if cur >= 0 else 1
        self.light["direction"] = new_dir
        if hasattr(self, "dir_button") and self.dir_button.winfo_exists():
            self.dir_button.set_primary(new_dir < 0, "⇄ →" if new_dir >= 0 else "⇄ ←")
        self._schedule_apply(16)
        self._schedule_save()

    def _random_palette(self):
        pal = self._software_palette()
        base_h = random.random()
        step = 1.0 / max(2, len(pal))
        for i in range(len(pal)):
            h = (base_h + i * step + random.uniform(-0.04, 0.04)) % 1.0
            c = [int(v * 255) for v in colorsys.hsv_to_rgb(h, random.uniform(0.78, 1.0), 1.0)]
            pal[i] = c
            key = f"pal:{i}"
            if key in self.color_buttons:
                self.color_buttons[key].set_tint(hex_color(c))
        self.light["color1"] = list(pal[0])
        self.light["color2"] = list(pal[1])
        self.light["disabled"] = False
        remember_effect_palette(self.light)
        self._schedule_apply(16)
        self._schedule_save()

    def _sync_effect_controls(self, value):
        if self.light.get("kind") == "software":
            sw_pal = self._software_palette()
            expected_keys = {f"pal:{i}" for i in range(len(sw_pal))}
            if set(self.color_buttons.keys()) != expected_keys:
                self._page()
                return
        for effect, tile in self.effect_tiles.items():
            tile.set_primary(effect == value)
        for key, button in self.color_buttons.items():
            button.set_tint(hex_color(self._get_slot_color(key)))
        if self.rainbow_button:
            self.rainbow_button.set_primary(self.light["rainbow"])

    def _scale(self, parent, label, key, low, high, step):
        pal = self.palette
        section = tk.Frame(parent, bg=pal.bg_card)
        section.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self._label(section, label, 9, muted=True).pack(fill="x")
        def display(value):
            if key == "brightness":
                return f"{value:.0%}"
            if key == "speed":
                return f"{value:.1f}×"
            if key in ("offset_x", "offset_y"):
                return "Центр" if abs(value) < 0.03 else f"{value:+.0%}"
            if key == "hw_brightness":
                return "Выкл" if value == 1 else f"{round((value-1)/(high-1)*100)}%"
            return str(value)
        Slider(section, pal, low, high, step, self.light.get(key, 0.0),
               lambda value: self._change(key, value), display).pack(fill="x")

    def _settings_page(self):
        pal = self.palette
        self._label(self.body, "Настройки", 27, weight="bold").pack(fill="x", pady=(0, 16))
        card = tk.Frame(self.body, bg=pal.bg_card, highlightthickness=1, highlightbackground=pal.border)
        card.pack(fill="x")

        def setting(title, description):
            if card.winfo_children():
                tk.Frame(card, bg=pal.border, height=1).pack(fill="x", padx=18)
            row = tk.Frame(card, bg=pal.bg_card)
            row.pack(fill="x", padx=18, pady=11)
            labels = tk.Frame(row, bg=pal.bg_card)
            labels.pack(side="left")
            self._label(labels, title, 11, weight="bold").pack(fill="x")
            self._label(labels, description, 9, muted=True).pack(fill="x", pady=(2, 0))
            return row
        row = setting("Тема", "Оформление приложения")
        previews = tk.Frame(row, bg=pal.bg_card)
        previews.pack(side="right")
        for key, theme in THEMES.items():
            ThemeTile(previews, theme, key == pal.id, lambda choice=key: self._theme(choice),
                      pal, lambda: self.motion).pack(side="left", padx=(4, 0))
        toggles = [
            ("Анимации", "Переходы и движение в предпросмотре", self.motion, self._motion),
            ("Запуск с Windows", "Восстанавливает сохранённую подсветку", self.autostart_on, self._autostart),
            ("Значок в трее", "Показывает значок, пока подсветка работает в фоне",
             self.config_data.get("minimize_to_tray", True), self._minimize),
        ]
        for title, description, state, callback in toggles:
            row = setting(title, description)
            PillButton(row, title, callback, pal, lambda: self.motion, switch=state).pack(side="right")
        row = setting("Устройства", "Клавиатуры, мыши, геймпады 8BitDo и любые устройства OpenRGB")
        self._button(row, "Найти", self._scan).pack(side="right", padx=(8, 0))
        self._button(row, "OpenRGB ↗", lambda: webbrowser.open("https://openrgb.org/")).pack(side="right")
        row = setting("Обновления", f"Текущая версия: v{APP_VERSION}")
        if self.available_update is not None:
            self._button(row, f"⬇  Загрузить обновление v{self.available_update.version}",
                         self._start_update, primary=True).pack(side="right")
        else:
            self._button(row, "Проверить", lambda: self._check_updates_bg(manual=True)).pack(side="right")
        if self.mouse is not None and self.mouse_dpi:
            row = setting("Чувствительность мыши", self.mouse.device_name)
            values = sorted({self.mouse_dpi, *self.mouse.dpi_presets})
            self._combo(row, {value: f"{value} DPI" for value in values}, self.mouse_dpi,
                        self._change_dpi, 20).pack(side="right")
        self._button(self.body, "Закрыть интерфейс", self._close_window).pack(anchor="w", pady=(18, 0))

    def _change_dpi(self, value):
        if self.mouse and self.mouse.set_dpi(value):
            self.mouse_dpi = value
        else:
            messagebox.showerror(APP_NAME, "Мышь не подтвердила изменение DPI.", parent=self)
            self._page()

    def _theme(self, value):
        if self.palette.id == value:
            return
        self.palette = THEMES[value]
        self.config_data["theme"] = value
        self._save()
        self._build(animate=True)

    def _motion(self, value):
        self.motion = self.config_data["motion"] = value
        self._save()

    def _autostart(self, value):
        if set_autostart(value):
            self.autostart_on = self.config_data["autostart"] = value
            self._save()
            return True
        messagebox.showerror(APP_NAME, "Не удалось изменить автозапуск Windows.", parent=self)
        return False

    def _minimize(self, value):
        self.config_data["minimize_to_tray"] = value
        self._save()

    def _supported_kinds(self):
        if self.kb is None:
            return ["software"]
        if self.candidate.driver_id == SHARED_ID:
            return ["software"]
        return (["software"] if self.kb.supports_per_key else []) + (
            ["hardware"] if self.kb.supports_hardware_modes else []) + (
            ["perkey"] if self.kb.supports_per_key else [])

    def _available_effects(self):
        if self.light["kind"] == "hardware":
            return {mode.mode_id: mode.name for mode in self.kb.hardware_modes}
        if self.device_role == "mouse":
            return {key: name for key, name in EFFECTS.items() if key != "reactive_ripple"}
        return EFFECTS

    def _pick_kind(self, value):
        self._change("kind", value, rebuild=True)

    def _choose_color(self, key):
        val = self._get_slot_color(key)
        selected_light = self.light

        def preview_color(color):
            if key == "brush":
                self.brush = color
                if "brush" in self.color_buttons:
                    self.color_buttons["brush"].set_tint(hex_color(color))
                if self.device_role == "mouse" and self.kb and len(self.kb.keys) == 1:
                    self.light["keys"][str(self.kb.keys[0].addr)] = list(color)
                    self.light["disabled"] = False
                    self._sync_power_button()
                    self._apply_lights()
            else:
                self._set_slot_color(key, color)
                self.light["disabled"] = False
                self._sync_power_button()
                if key in self.color_buttons:
                    self.color_buttons[key].set_tint(hex_color(color))
                self._apply_lights()

        def save_preview(color):
            if self.light is not selected_light:
                return
            current = self._get_slot_color(key)
            if current == color:
                return
            preview_color(color)
            remember_effect_palette(self.light)
            if self.save_job is None:
                self._schedule_save()

        def apply_color(color):
            save_preview(color)
            self._flush_light_changes()

        ColorPickerDialog(self, val, on_preview=save_preview, on_apply=apply_color, palette=self.palette,
                          accent="#7355cb", accent_hover="#876bdd", icon_path=str(ICON), auto_save=True)

    def _quick_color(self, key, color):
        self._set_slot_color(key, color)
        self.light["disabled"] = False
        self._sync_power_button()
        if key in self.color_buttons:
            self.color_buttons[key].set_tint(hex_color(color))
        remember_effect_palette(self.light)
        self._apply_lights()
        self._persist_light()

    def _quick_brush(self, color):
        self.brush = color
        if "brush" in self.color_buttons:
            self.color_buttons["brush"].set_tint(hex_color(color))
        if self.device_role == "mouse" and self.kb and len(self.kb.keys) == 1:
            self._fill(color)

    def _sync_power_button(self):
        if self.power_button and self.power_button.winfo_exists():
            self.power_button.set_primary(
                self.light["disabled"],
                "⏻  Включить" if self.light["disabled"] else "⏻  Выключить",
            )

    def paint_key(self, key, black):
        color = (0, 0, 0) if black else self.brush
        current = self.light["keys"]
        if tuple(current.get(str(key.addr), (0, 0, 0))) != color:
            current[str(key.addr)] = list(color)
            self._change("keys", current)

    def _fill(self, color):
        self._change("keys", {str(key.addr): list(color) for key in self.kb.keys})

    def _profiles_menu(self, row):
        profiles = self.light.setdefault("profiles", {})
        button = self._button(row, "Профили ▾", lambda: menu.tk_popup(button.winfo_rootx(),
                                                                    button.winfo_rooty()+button.winfo_height()))
        menu = tk.Menu(button, tearoff=False)
        for name in sorted(profiles):
            menu.add_command(label=name, command=lambda n=name: self._change("keys", profiles[n].copy()))
        if profiles:
            menu.add_separator()
        menu.add_command(label="Сохранить текущий…", command=self._save_profile)
        if profiles:
            delete = tk.Menu(menu, tearoff=False)
            for name in sorted(profiles):
                delete.add_command(label=name, command=lambda n=name: self._delete_profile(n))
            menu.add_cascade(label="Удалить", menu=delete)
        button.pack(side="left")

    def _save_profile(self):
        name = simpledialog.askstring(APP_NAME, "Название профиля", parent=self)
        if name and name.strip():
            self.light["profiles"][name.strip()] = self.light["keys"].copy()
            self._save()
            self._page()

    def _delete_profile(self, name):
        if messagebox.askyesno(APP_NAME, f"Удалить профиль «{name}»?", parent=self):
            del self.light["profiles"][name]
            self._save()
            self._page()

    def _persist_light(self):
        if self.candidate:
            self.devices[self.candidate.driver_id] = self.light
            self._save()

    def _schedule_save(self):
        if self.save_job:
            self.after_cancel(self.save_job)
        self.save_job = self.after(300, self._flush_save)

    def _flush_save(self):
        self.save_job = None
        self._persist_light()

    def _change(self, key, value, rebuild=False):
        palette_changed = key in {"effect", "mode", "kind"}
        if palette_changed:
            select_effect_palette(self.light, key, value)
            if key != "kind":
                self._sync_effect_controls(value)
        else:
            self.light[key] = value
        if key == "rainbow":
            remember_effect_palette(self.light)
        if key in {"effect", "mode", "kind", "color1", "color2", "hw_color"}:
            self.light["disabled"] = False
            self._sync_power_button()
        if key == "rainbow" and self.rainbow_button and self.rainbow_button.winfo_exists():
            self.rainbow_button.set_primary(bool(value))
        if key == "disabled":
            self._sync_power_button()
        if rebuild:
            self._page(animate=key == "kind")
        if palette_changed or key == "rainbow":
            self._persist_light()
        if self.light["kind"] == "software" and not self.light["disabled"] and self.engine and self.engine.running:
            self.engine.configure(self.light["effect"], self.light["speed"], self.light["brightness"],
                                  rgb(self.light["color1"]), rgb(self.light["color2"]))
            self._schedule_save()
            return
        if self.apply_job:
            self.after_cancel(self.apply_job)
        self.apply_job = self.after(18, self._apply_pending)

    def _apply_pending(self):
        self.apply_job = None
        self._apply_lights()
        self._schedule_save()

    def _toggle_lights(self):
        self._change("disabled", not self.light["disabled"])

    def _apply_lights(self, reenter=False):
        if self.power_paused or not self.kb or not self.kb.connected:
            return
        light = self.light
        kind = light["kind"]
        if kind == "software" and not light["disabled"]:
            sw_pal = [rgb(c) for c in self._software_palette()]
            self.engine.configure(
                light["effect"], light["speed"], light["brightness"],
                sw_pal[0], sw_pal[1],
                offset_x=light.get("offset_x", 0.0),
                offset_y=light.get("offset_y", 0.0),
                direction=light.get("direction", 1),
                palette=sw_pal,
            )
            self.applied = self.engine.start()
        else:
            was_running = self.engine.running
            self.engine.stop()
            if light["disabled"] and not self.kb.supports_per_key:
                self.applied = self.kb.set_hardware_mode(mode=1, brightness=1, color=(0, 0, 0))
            elif not light["disabled"] and kind == "hardware":
                self.applied = self.kb.set_hardware_mode(light["mode"], light["hw_brightness"],
                                                         light["hw_speed"], rgb(light["hw_color"]), light["rainbow"])
            else:
                prev = getattr(self, "manual_mode", False)
                ready = (prev and not was_running and not reenter) or self.kb.enter_per_key_mode()
                self.manual_mode = ready
                if ready:
                    for key in self.kb.keys:
                        color = (0, 0, 0) if light["disabled"] else rgb(light["keys"].get(str(key.addr), [0, 0, 0]))
                        key.set_rgb(*color)
                self.applied = ready and self.kb.push_keys()
                self._status()
                return
        self.manual_mode = False
        self._status()

    def _scan(self, manual=False):
        if self.scan_active or self.power_paused:
            return
        self.scan_active = True
        self.scan_manual = manual
        self._update_devices()
        def discover():
            try:
                self.messages.put(("devices", discover_visible_devices()))
            except (OSError, ValueError):
                self.messages.put(("devices", None))
        Thread(target=discover, daemon=True).start()

    def _poll(self):
        self.power_requests.dispatch(self._system_power)
        if self.closing:
            return
        if self.open_requested and self.open_requested():
            self._show()
        try:
            while True:
                message = self.messages.get_nowait()
                if message == "show":
                    self._show()
                elif message == "power":
                    self._toggle_lights()
                elif message == "quit":
                    self._quit()
                    return
                elif message == "background":
                    self._close_window()
                elif message == "device_change":
                    self._device_changed()
                elif isinstance(message, tuple) and message[0] == "update_found":
                    self._on_update_found(message[1], message[2])
                elif isinstance(message, tuple) and message[0] == "update_progress":
                    self._on_update_progress(message[1], message[2])
                elif isinstance(message, tuple) and message[0] == "update_ready":
                    self._on_update_ready(message[1])
                    return
                elif isinstance(message, tuple) and message[0] == "update_error":
                    self._on_update_error(message[1])
                else:
                    self._found(message[1])
        except Empty:
            pass
        self.after(200 if self.background else 60, self._poll)

    def _device_changed(self):
        if self.power_paused:
            return
        if self.scan_active:
            self.scan_again = True
            return
        if self.scan_timer:
            self.after_cancel(self.scan_timer)
        self.scan_timer = self.after(330, self._scan)

    def _check_updates_bg(self, manual=False):
        def worker():
            try:
                info = check_for_update(APP_VERSION)
                self.messages.put(("update_found", info, manual))
            except Exception:
                if manual:
                    self.messages.put(("update_found", None, True))
        Thread(target=worker, daemon=True).start()

    def _on_update_found(self, info, manual):
        if info is not None:
            self.available_update = info
            if self.ui_ready:
                self._build(animate=False)
        elif manual:
            messagebox.showinfo(APP_NAME, f"У вас установлена актуальная версия v{APP_VERSION}.", parent=self)

    def _start_update(self):
        if self.updating or self.available_update is None:
            return
        self.updating = True
        info = self.available_update
        if self.update_button and self.update_button.winfo_exists():
            self.update_button.set_primary(True, "Загрузка 0%…")

        def worker():
            try:
                path = download_update(
                    info,
                    on_progress=lambda done, total: self.messages.put(("update_progress", done, total)),
                )
                self.messages.put(("update_ready", path))
            except Exception as exc:
                self.messages.put(("update_error", str(exc)))

        Thread(target=worker, daemon=True).start()

    def _on_update_progress(self, done, total):
        if self.update_button and self.update_button.winfo_exists():
            pct = int(done * 100 / total) if total > 0 else 0
            self.update_button.set_primary(True, f"Загрузка {pct}%…")

    def _on_update_ready(self, path):
        launch_installer_and_reopen(path)
        self._quit()

    def _on_update_error(self, message):
        self.updating = False
        if self.update_button and self.update_button.winfo_exists() and self.available_update:
            self.update_button.set_primary(True, f"⬇  Загрузить обновление v{self.available_update.version}")
        messagebox.showerror(APP_NAME, f"Не удалось загрузить обновление:\n{message}", parent=self)

    def _focused_device(self):
        return next((item for item in self.candidates if item.driver_id == self.focus_id), self.remembered_focus)

    def _remember_focus(self, item):
        self.focus_id = item.driver_id if item else None
        self.config_data["focused_device"] = self.focus_id
        if item is None:
            self.remembered_focus = None
            self.config_data.pop("focused_device_info", None)
            return
        self.config_data["focused_device_info"] = {"name": item.display_name, "role": item.role}
        self.remembered_focus = DeviceCandidate(item.driver_id, item.display_name, "Ожидание подключения",
                                                None, role=item.role, can_sync=False, available=False)

    def _found(self, candidates):
        self.scan_active = self.scan_manual = False
        if self.scan_timer:
            self.after_cancel(self.scan_timer)
        healthy = bool(self.kb and self.kb.connected and self.applied)
        slow = 15000 if any(not item.available for item in self.candidates) else 30000
        interval = (slow if healthy else 8000) if self.background else (8000 if healthy else 3000)
        self.scan_timer = self.after(330 if self.scan_again else interval, self._scan)
        self.scan_again = False
        if self.power_paused:
            return
        if candidates is None:
            self._update_devices()
            self._status()
            return
        self.candidates = candidates
        known = {item.driver_id: item for item in candidates}
        if self.remembered_focus is None and self.focus_id in known:
            self._remember_focus(known[self.focus_id])
            self._save()
        saved_id = self.config_data.get("selected")
        shared = known.get(SHARED_ID)
        if self.sync_enabled is None and self._individual_devices():
            previously_grouped = bool(saved_id and saved_id.startswith("desk:"))
            self.sync_enabled = previously_grouped or (not saved_id and shared is not None and len(shared.connection_key) >= 2)
            self.config_data["sync_enabled"] = bool(self.sync_enabled)
            if previously_grouped and saved_id in self.devices and SHARED_ID not in self.devices:
                self.devices[SHARED_ID] = self.devices[saved_id].copy()
            self._save()
        next_device = shared if self.sync_enabled else known.get(saved_id)
        if not next_device and not saved_id:
            next_device = next((item for item in self._individual_devices() if item.driver_factory), None)
        if next_device and next_device.available and next_device.driver_factory:
            if (self.candidate is None or self.candidate.driver_id != next_device.driver_id or
                    self.candidate.connection_key != next_device.connection_key or not self.kb.connected or
                    (self.light["kind"] == "software" and not self.light["disabled"] and not self.engine.running)):
                self._attach(next_device)
        elif self.kb and self.kb.connected:
            self.engine.stop()
            self.kb.disconnect()
            self.applied = False
        self._update_devices()
        self._status()

    def _individual_devices(self):
        devices = [item for item in self.candidates if item.role not in {"desk", "sync"}]
        if self.remembered_focus and all(item.driver_id != self.focus_id for item in devices):
            devices.append(self.remembered_focus)
        return devices

    def _update_devices(self):
        if not self.ui_ready or self.page != "lighting" or not hasattr(self, "device_list") or not self.device_list.winfo_exists():
            return
        physical = self._individual_devices()
        connected = sum(item.available for item in physical)
        self.device_count.configure(text=str(connected) if physical else "")
        self.scan_button.set_busy(self.scan_active and (self.scan_manual or not physical))
        focused = self._focused_device() or (self.candidate if not self.sync_enabled else None)
        selected = focused.driver_id if focused else None
        shared = next((item for item in self.candidates if item.driver_id == SHARED_ID), None)
        count = len(shared.connection_key) if shared else 0
        description = f"Устройств в группе: {count}" if self.sync_enabled else "Одна сцена для всех"
        if count < 2 and not self.sync_enabled:
            description = "Нужно два RGB-устройства"
        self.sync_caption.configure(text=description)
        self.sync_switch.enabled = count >= 2 or bool(self.sync_enabled)
        self.sync_switch.set_switch(bool(self.sync_enabled))
        signature = (selected, tuple((item.driver_id, item.display_name, item.detail, item.available) for item in physical),
                     not physical and self.scan_active)
        if signature == self.sidebar_signature:
            return
        self.sidebar_signature = signature
        position = self.device_rail.yview()[0]
        for child in self.device_list.winfo_children():
            child.destroy()
        if not physical:
            name = "Поиск подключений…" if self.scan_active else "Устройства не найдены"
            self._label(self.device_list, name, 10, muted=True).pack(fill="x", padx=8, pady=15)
        for item in physical:
            card = DeviceCard(self.device_list, item, item.driver_id == selected,
                              lambda choice=item: self._pick_device(choice), self.palette, lambda: self.motion)
            card.pack(fill="x", pady=(0, 7))
            card.bind("<MouseWheel>", self._scroll_devices)
        self.device_rail.yview_moveto(position if physical else 0)

    def _pick_device(self, item):
        self._remember_focus(item)
        if not self.sync_enabled and item.driver_factory:
            self._attach(item)
        else:
            self._page()
        self._save()
        self._update_devices()

    def _show_overview(self):
        self._remember_focus(None)
        self._save()
        self._page(animate=True)

    def _set_sync(self, enabled):
        shared = next((item for item in self.candidates if item.driver_id == SHARED_ID), None)
        if enabled and (shared is None or len(shared.connection_key) < 2):
            return False
        previous = self.candidate
        focused = self._focused_device()
        self.sync_enabled = self.config_data["sync_enabled"] = enabled
        if enabled:
            if previous and previous.role not in {"desk", "sync"}:
                self.config_data["individual_device"] = previous.driver_id
            self._remember_focus(None)
            target = shared
        else:
            physical = [item for item in self._individual_devices() if item.driver_factory]
            remembered = self.config_data.get("individual_device")
            target = (focused if focused and focused.driver_factory else
                      next((item for item in physical if item.driver_id == remembered), None))
            if target is None:
                target = next(iter(physical), None)
            self._remember_focus(target)
        if target is not None:
            self._attach(target)
        else:
            self.config_data.pop("selected", None)
            if self.kb:
                self.engine.stop()
                self.kb.disconnect()
            self.candidate = self.kb = self.engine = self.mouse = self.mouse_dpi = None
            self.light = DEFAULT_LIGHT.copy()
            self._page()
        self._save()
        return True

    def _attach(self, candidate):
        self._flush_light_changes()
        if self.kb:
            self.engine.stop()
            self.kb.disconnect()
        self.candidate = candidate
        self.kb = candidate.driver_factory()
        pointer = self.kb if candidate.role == "mouse" else getattr(self.kb, "mouse", None)
        self.mouse = pointer if hasattr(pointer, "get_dpi") else None
        self.engine = EffectEngine(self.kb)
        self.engine.set_background(self.background)
        self.applied = self.manual_mode = False
        saved = self.devices.get(candidate.driver_id)
        self.light = {**DEFAULT_LIGHT, "keys": {}, **(saved or {})}
        if saved is None and candidate.driver_id.startswith("dp_kd87a:"):
            self._migrate_kd87a()
        if saved is None and candidate.role in {"desk", "sync"}:
            self.light.update(effect="desk_wave", color1=[90, 57, 255], color2=[0, 242, 199])
        choices = self._supported_kinds()
        if self.light["kind"] not in choices:
            self.light["kind"] = choices[0]
        if self.kb.supports_hardware_modes:
            ids = [mode.mode_id for mode in self.kb.hardware_modes]
            if self.light["mode"] not in ids:
                self.light["mode"] = ids[0]
        if self.light["kind"] == "software" and self.light["effect"] not in self._available_effects():
            self.light["effect"] = DEFAULT_LIGHT["effect"]
        changed_device = self.config_data.get("selected") != candidate.driver_id
        self.config_data["selected"] = candidate.driver_id
        if saved is None or changed_device:
            self._persist_light()
        if candidate.available:
            self.kb.connect()
        self.mouse_dpi = self.mouse.get_dpi() if self.mouse else None
        self._apply_lights(reenter=True)
        if self.page == "lighting" or self.mouse:
            self._page()

    def _migrate_kd87a(self):
        legacy = self.config_data.pop("legacy_light", None)
        def address_colors(colors):
            return {str(key.addr): colors[key.name] for key in self.kb.keys if key.name in colors}
        if legacy is not None:
            self.light.update(legacy)
            self.light["keys"] = address_colors(legacy.get("keys", {}))
        profiles_path = APP_DIR / "profiles.json"
        if not profiles_path.is_file():
            profiles_path = RESOURCE_DIR / "profiles.json"
        self.light["profiles"] = {
            name: address_colors(colors) for name, colors in read_object(profiles_path).items()
            if isinstance(colors, dict)
        }

    def preview_detail(self):
        focused = self._focused_device()
        if focused and not focused.available:
            return "Ожидание подключения"
        if self.sync_enabled and focused:
            return focused.display_name
        if self.kb and self.kb.driver_name == "OpenRGB SDK":
            return f"{len(self.kb.keys)} LED · OpenRGB"
        return "Без устройства" if not self.kb else self.kb.driver_name

    def preview_content(self):
        focused = self._focused_device()
        if focused:
            if focused.available and self.kb:
                if self.sync_enabled:
                    keys = getattr(self.kb, "preview_parts", {}).get(focused.driver_id)
                else:
                    keys = self.kb.keys if self.candidate.driver_id == focused.driver_id and self.kb.connected else None
                if keys is not None:
                    return focused.role, keys, False
            return focused.role, self.offline_preview.get(focused.role, self.demo_keys), True
        return self.device_role, self.kb.keys if self.kb else self.demo_keys, False

    @property
    def device_role(self):
        return self.candidate.role if self.candidate else "keyboard"

    def _status(self):
        if not self.ui_ready or not hasattr(self, "footer"):
            return
        if self.saving_error:
            label = "Параметры не удалось сохранить"
        elif self.kb and self.kb.connected and self.applied:
            label = f"●  Подключено   ·   {self.candidate.detail}"
        elif self.candidate:
            label = "○  Ожидание устройства · подключение восстановится автоматически"
        elif self.candidates:
            label = "○  Выберите устройство из списка"
        else:
            label = "○  Подключите совместимое устройство или запустите сервер OpenRGB"
        self.footer.configure(text=label)

    def _save(self):
        try:
            save_settings(self.config_data)
            self.saving_error = False
        except OSError:
            self.saving_error = True
        self._status()

    def _show(self):
        if not self.ui_ready:
            self._build()
        if not self.update_checked:
            self.update_checked = True
            self.after(1500, self._check_updates_bg)
        self.tray.set_visible(True)
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.after(60, lambda: self.attributes("-topmost", False) if self.winfo_exists() else None)

    def _window_visibility(self, event):
        if event.widget != self:
            return
        self.background = self.state() != "normal"
        if self.engine:
            self.engine.set_background(self.background)

    def _release_ui(self):
        if not self.ui_ready:
            return
        self.ui_ready = False
        if self.page_motion:
            self.after_cancel(self.page_motion)
            self.page_motion = None
        for child in self.winfo_children():
            child.destroy()
        self.effect_tiles.clear()
        self.color_buttons.clear()
        self.stage = self.body = self.footer = self.preview = None
        self.device_list = self.device_rail = self.device_count = None
        self.sync_caption = self.sync_switch = self.scan_button = None
        self.power_button = self.rainbow_button = self.update_button = None

    def _system_power(self, event):
        if event == "close_app":
            self._quit()
            return
        if event == "resume":
            if self.power_paused:
                self.power_paused = False
                self._scan()
            return
        if self.power_paused:
            return
        self.power_paused = True
        self._flush_light_changes()
        if self.kb:
            self.engine.stop()
            self.kb.blackout()
            self.kb.disconnect()
            self.applied = False

    def _close_window(self):
        self._flush_light_changes(apply=True)
        self.withdraw()
        self._release_ui()
        self.tray.set_visible(self.config_data.get("minimize_to_tray", True))

    def _flush_light_changes(self, apply=False):
        dirty = self.apply_job is not None or self.save_job is not None
        if self.apply_job:
            self.after_cancel(self.apply_job)
            self.apply_job = None
            if apply:
                self._apply_lights()
        if self.save_job:
            self.after_cancel(self.save_job)
            self.save_job = None
        if dirty or self.saving_error:
            self._persist_light()

    def _quit(self):
        if self.closing:
            return
        self.closing = True
        self._flush_light_changes(apply=True)
        if self.engine:
            self.engine.stop()
            self.kb.disconnect()
        self.tray.stop()
        self.destroy()


def main():
    if "--boot-restore" in sys.argv:
        index = sys.argv.index("--boot-restore")
        path = Path(sys.argv[index+1]) if index+1 < len(sys.argv) else CONFIG_PATH
        restore_before_sign_in(path)
        return

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateEventW.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.SetEvent.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.CreateEventW(None, False, False, "Local\\LumaKeys.ShowWindow")
    existing = ctypes.get_last_error() == 183
    minimized = "--minimized" in sys.argv
    if handle and existing:
        if not minimized:
            kernel.SetEvent(handle)
        kernel.CloseHandle(handle)
        return
    try:
        with desktop_control(CONFIG_PATH):
            app = LumaKeys(minimized)
            if handle:
                app.open_requested = lambda: kernel.WaitForSingleObject(handle, 0) == 0
            app.mainloop()
    finally:
        if handle:
            kernel.CloseHandle(handle)


if __name__ == "__main__":
    main()
