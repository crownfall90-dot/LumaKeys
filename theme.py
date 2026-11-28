"""
Темы оформления и нативные эффекты окна Windows 11 (Mica / Acrylic / скругление углов).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class ThemePalette:
    id: str
    name: str
    desc: str
    is_dark: bool
    use_glass: bool
    alpha: float
    bg_main: str
    bg_sidebar: str
    bg_card: str
    bg_elev: str
    bg_hover: str
    border: str
    fg_text: str
    fg_muted: str
    canvas_bg: str


THEMES: Dict[str, ThemePalette] = {
    "glass": ThemePalette(
        id="glass",
        name="Матовое стекло",
        desc="Эффект матового стекла Windows 11 (Acrylic/Mica)",
        is_dark=True,
        use_glass=True,
        alpha=0.94,
        bg_main="#0D0F17",
        bg_sidebar="#121520",
        bg_card="#171B28",
        bg_elev="#202536",
        bg_hover="#2A3147",
        border="#2B3247",
        fg_text="#F4F6FB",
        fg_muted="#8E96B0",
        canvas_bg="#090B11",
    ),
    "obsidian": ThemePalette(
        id="obsidian",
        name="Обсидиан",
        desc="Строгая глубокая тёмная тема",
        is_dark=True,
        use_glass=False,
        alpha=1.0,
        bg_main="#0A0A0F",
        bg_sidebar="#101018",
        bg_card="#161621",
        bg_elev="#20202F",
        bg_hover="#2A2A3D",
        border="#28283B",
        fg_text="#F4F4F8",
        fg_muted="#8C8CA3",
        canvas_bg="#07070B",
    ),
    "midnight": ThemePalette(
        id="midnight",
        name="Полночь",
        desc="Глубокий сине-графитовый градиент",
        is_dark=True,
        use_glass=False,
        alpha=0.98,
        bg_main="#080D1A",
        bg_sidebar="#0D1426",
        bg_card="#121B33",
        bg_elev="#1A2645",
        bg_hover="#233359",
        border="#233154",
        fg_text="#EEF2FF",
        fg_muted="#8898C0",
        canvas_bg="#050914",
    ),
    "light": ThemePalette(
        id="light",
        name="Светлая",
        desc="Чистый минималистичный светлый стиль",
        is_dark=False,
        use_glass=False,
        alpha=0.99,
        bg_main="#F3F4F8",
        bg_sidebar="#EAECEF",
        bg_card="#FFFFFF",
        bg_elev="#F0F2F7",
        bg_hover="#E3E6EF",
        border="#DCDFE8",
        fg_text="#151722",
        fg_muted="#6B7280",
        canvas_bg="#E6E9F0",
    ),
}

ACCENT_PRESETS: List[Tuple[str, str, str]] = [
    ("Индиго", "#7C5CFF", "#9278FF"),
    ("Циан", "#00B8E6", "#29CCFF"),
    ("Изумруд", "#10B981", "#34D399"),
    ("Коралл", "#FF5C77", "#FF7A90"),
    ("Янтарь", "#F59E0B", "#FBBF24"),
    ("Маджента", "#EC4899", "#F472B6"),
]


def soft_accent_bg(accent_hex: str, is_dark: bool) -> str:
    """Вычисляет мягкий оттенок акцента для выделенных плиток."""
    h = accent_hex.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    if is_dark:
        base = (20, 20, 30)
        mix = 0.24
    else:
        base = (255, 255, 255)
        mix = 0.16
    nr = int(base[0] * (1 - mix) + r * mix)
    ng = int(base[1] * (1 - mix) + g * mix)
    nb = int(base[2] * (1 - mix) + b * mix)
    return f"#{nr:02x}{ng:02x}{nb:02x}"


def apply_window_backdrop(tk_window: object, is_dark: bool = True, use_glass: bool = True) -> None:
    """Включает тёмную рамку, скруглённые углы и Mica/Acrylic на Windows 11."""
    if sys.platform != "win32":
        return
    try:
        tk_window.update_idletasks()  # type: ignore[attr-defined]
        get_parent = ctypes.windll.user32.GetParent
        get_parent.argtypes = (wintypes.HWND,)
        get_parent.restype = wintypes.HWND
        hwnd = get_parent(tk_window.winfo_id())  # type: ignore[attr-defined]
        if not hwnd:
            hwnd = tk_window.winfo_id()  # type: ignore[attr-defined]
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)

        dark_val = ctypes.c_int(1 if is_dark else 0)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))

        round_val = ctypes.c_int(2)  # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(round_val), ctypes.sizeof(round_val))

        # 38 = DWMWA_SYSTEMBACKDROP_TYPE (2=Mica, 3=Acrylic, 1=None)
        backdrop_val = ctypes.c_int(3 if use_glass else 1)
        dwm.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(backdrop_val), ctypes.sizeof(backdrop_val))
    except Exception:
        pass
