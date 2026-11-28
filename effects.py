"""
Движок программных RGB-эффектов для Dark Project KD87A.
Включает: радужную волну, конфетти, реактивную волну, амбилайт экрана,
живой огонь, градиент, дыхание, северное сияние, искры, кибер-дождь,
сканер, вихрь, перелив, кибер-мигалку, радужное мерцание и статичный цвет.
"""

from __future__ import annotations

import colorsys
import ctypes
import ctypes.wintypes as wt
import math
import random
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from drivers.base import BaseKeyboardDriver, RGB

SOFTWARE_EFFECTS: List[Tuple[str, str]] = [
    ("desk_wave", "Световой мост"),
    ("rainbow_wave", "Радужная волна"),
    ("confetti", "Конфетти"),
    ("reactive_ripple", "Реактивная волна (нажатия)"),
    ("ambilight", "Амбилайт экрана"),
    ("fire", "Живой огонь"),
    ("lava_lamp", "Лава-лампа"),
    ("plasma", "Неоновая плазма"),
    ("aurora", "Северное сияние"),
    ("ocean_tide", "Океанский прилив"),
    ("sunset", "Кибер-закат"),
    ("meteor_shower", "Метеорный поток"),
    ("spiral_vortex", "Неоновый вихрь"),
    ("knight_rider", "Сканер (Knight Rider)"),
    ("heartbeat", "Пульс сердца"),
    ("color_cycle", "Плавный перелив"),
    ("gradient", "Двухцветный градиент"),
    ("breathing", "Дыхание"),
    ("cyber_police", "Неоновая мигалка"),
    ("sparkle", "Искры (Звёздное небо)"),
    ("twinkle_rainbow", "Радужное мерцание"),
    ("cyber_rain", "Кибер-дождь (Матрица)"),
    ("static", "Статичный цвет"),
]

# Соответствие имён клавиш KD87A виртуальным кодам клавиш Windows (VK_*)
KEY_TO_VK: Dict[str, int] = {
    "ESC": 0x1B,
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73,
    "F5": 0x74, "F6": 0x75, "F7": 0x76, "F8": 0x77,
    "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "PRT": 0x2C, "SCR": 0x91, "PAUSE": 0x13,
    "~": 0xC0,
    "1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34, "5": 0x35,
    "6": 0x36, "7": 0x37, "8": 0x38, "9": 0x39, "0": 0x30,
    "-": 0xBD, "=": 0xBB, "BACK": 0x08,
    "INS": 0x2D, "HOME": 0x24, "PGUP": 0x21,
    "TAB": 0x09,
    "Q": 0x51, "W": 0x57, "E": 0x45, "R": 0x52, "T": 0x54,
    "Y": 0x59, "U": 0x55, "I": 0x49, "O": 0x4F, "P": 0x50,
    "[": 0xDB, "]": 0xDD, "\\": 0xDC,
    "DEL": 0x2E, "END": 0x23, "PGDN": 0x22,
    "CAPS": 0x14,
    "A": 0x41, "S": 0x53, "D": 0x44, "F": 0x46, "G": 0x47,
    "H": 0x48, "J": 0x4A, "K": 0x4B, "L": 0x4C,
    ";": 0xBA, "'": 0xDE, "ENTER": 0x0D,
    "LSHIFT": 0xA0,
    "Z": 0x5A, "X": 0x58, "C": 0x43, "V": 0x56, "B": 0x42,
    "N": 0x4E, "M": 0x4D, ",": 0xBC, ".": 0xBE, "/": 0xBF,
    "RSHIFT": 0xA1, "UP": 0x26,
    "LCTRL": 0xA2, "WIN": 0x5B, "LALT": 0xA4, "SPACE": 0x20,
    "RALT": 0xA5, "MENU": 0x5D, "RCTRL": 0xA3,
    "LEFT": 0x25, "DOWN": 0x28, "RIGHT": 0x27,
}

_user32 = ctypes.windll.user32
_gdi32 = ctypes.windll.gdi32

_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class _ScreenSampler:
    """Сверхбыстрый захват экрана в сетку 19x6 через Win32 GDI StretchBlt."""

    W = 19
    H = 6

    def __init__(self) -> None:
        self._buf = (ctypes.c_ubyte * (self.W * self.H * 4))()
        self._bmi = _BITMAPINFOHEADER()
        self._bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        self._bmi.biWidth = self.W
        self._bmi.biHeight = -self.H
        self._bmi.biPlanes = 1
        self._bmi.biBitCount = 32
        self._bmi.biCompression = 0

    def sample(self) -> Optional[List[RGB]]:
        hdc_screen = _user32.GetDC(0)
        if not hdc_screen:
            return None
        hdc_mem = 0
        hbmp = 0
        old_obj = 0
        try:
            sw = _user32.GetSystemMetrics(0)
            sh = _user32.GetSystemMetrics(1)
            if sw <= 0 or sh <= 0:
                return None
            hdc_mem = _gdi32.CreateCompatibleDC(hdc_screen)
            hbmp = _gdi32.CreateCompatibleBitmap(hdc_screen, self.W, self.H)
            if not hdc_mem or not hbmp:
                return None
            old_obj = _gdi32.SelectObject(hdc_mem, hbmp)
            _gdi32.SetStretchBltMode(hdc_mem, 4)
            ok = _gdi32.StretchBlt(hdc_mem, 0, 0, self.W, self.H, hdc_screen, 0, 0, sw, sh, 0x00CC0020)
            if not ok:
                return None
            res = _gdi32.GetDIBits(hdc_mem, hbmp, 0, self.H, self._buf, ctypes.byref(self._bmi), 0)
            if res == 0:
                return None
            pixels: List[RGB] = []
            raw = self._buf
            for i in range(0, self.W * self.H * 4, 4):
                pixels.append((raw[i + 2], raw[i + 1], raw[i]))
            return pixels
        except Exception:
            return None
        finally:
            if old_obj and hdc_mem:
                _gdi32.SelectObject(hdc_mem, old_obj)
            if hbmp:
                _gdi32.DeleteObject(hbmp)
            if hdc_mem:
                _gdi32.DeleteDC(hdc_mem)
            _user32.ReleaseDC(0, hdc_screen)


def _hsv_to_rgb255(h: float, s: float, v: float) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return int(r * 255), int(g * 255), int(b * 255)


def _lerp_rgb(c1: RGB, c2: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _scale_rgb(c: RGB, factor: float) -> RGB:
    return (
        max(0, min(255, int(c[0] * factor))),
        max(0, min(255, int(c[1] * factor))),
        max(0, min(255, int(c[2] * factor))),
    )


def sample_palette(palette: List[RGB], t: float, cyclic: bool = True) -> RGB:
    """Interpolate smoothly across all N colors in the palette (1..7)."""
    n = len(palette)
    if n == 0:
        return (124, 92, 255)
    if n == 1:
        return palette[0]
    if cyclic:
        pos = (t % 1.0) * n
        idx = int(pos) % n
        frac = pos - int(pos)
        return _lerp_rgb(palette[idx], palette[(idx + 1) % n], frac)
    t_clamped = max(0.0, min(1.0, t))
    pos = t_clamped * (n - 1)
    idx = min(n - 2, int(pos))
    frac = pos - idx
    return _lerp_rgb(palette[idx], palette[idx + 1], frac)


class EffectEngine:
    """Управляет фоновым рендерингом программных эффектов."""

    def __init__(self, kb: BaseKeyboardDriver, on_frame: Optional[Callable[[], None]] = None) -> None:
        self.kb = kb
        self.on_frame = on_frame
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._background = False

        self.effect_id: str = "rainbow_wave"
        self.speed: float = 1.0
        self.brightness: float = 1.0
        self.offset_x: float = 0.0
        self.offset_y: float = 0.0
        self.direction: int = 1
        self.color1: RGB = (124, 92, 255)
        self.color2: RGB = (0, 229, 255)
        self.palette: List[RGB] = [(124, 92, 255), (0, 229, 255)]

        self._rain_drops: Dict[int, float] = {}
        self._ripples: List[Tuple[float, float, float]] = []
        self._sampler = None
        self._screen_pixels = None
        self._screen_sample_at = -math.inf
        self._fire_heat: List[List[float]] = [[0.0] * 19 for _ in range(7)]
        self._init_key_buffers()

    def _init_key_buffers(self) -> None:
        n = max(1, len(self.kb.keys))
        self._desk_width = max((key.col + key.width for key in self.kb.keys), default=1)
        self._sparkle_levels: List[float] = [0.0] * n
        self._sparkle_colors: List[RGB] = [(255, 255, 255)] * n
        self._confetti_levels: List[float] = [0.0] * n
        self._confetti_colors: List[RGB] = [_hsv_to_rgb255(random.random(), 1.0, 1.0) for _ in range(n)]
        self._prev_pressed: List[bool] = [False] * n
        self._key_glow: List[float] = [0.0] * n
        self._ambi_smooth: List[Tuple[float, float, float]] = [(0.0, 0.0, 0.0)] * n

    def set_driver(self, kb: BaseKeyboardDriver) -> None:
        was_running = self.running
        self.stop()
        with self._lock:
            self.kb = kb
            self._init_key_buffers()
        if was_running and kb.supports_per_key:
            self.start()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def set_background(self, background: bool) -> None:
        with self._lock:
            if self._background == background:
                return
            self._background = background
        self._wake_event.set()

    def configure(
        self,
        effect_id: Optional[str] = None,
        speed: Optional[float] = None,
        brightness: Optional[float] = None,
        color1: Optional[RGB] = None,
        color2: Optional[RGB] = None,
        offset_x: Optional[float] = None,
        offset_y: Optional[float] = None,
        direction: Optional[int] = None,
        palette: Optional[List[RGB]] = None,
    ) -> None:
        with self._lock:
            if effect_id is not None:
                self.effect_id = effect_id
            if speed is not None:
                self.speed = max(0.1, min(4.0, float(speed)))
            if brightness is not None:
                self.brightness = max(0.0, min(1.0, float(brightness)))
            if palette is not None and len(palette) >= 1:
                self.palette = [tuple(c) for c in palette[:7]]  # type: ignore[misc]
                self.color1 = self.palette[0]
                self.color2 = self.palette[1] if len(self.palette) > 1 else self.palette[0]
            else:
                if color1 is not None:
                    self.color1 = color1
                    if self.palette:
                        self.palette[0] = color1
                if color2 is not None:
                    self.color2 = color2
                    if len(self.palette) > 1:
                        self.palette[1] = color2
            if offset_x is not None:
                self.offset_x = max(-1.0, min(1.0, float(offset_x)))
            if offset_y is not None:
                self.offset_y = max(-1.0, min(1.0, float(offset_y)))
            if direction is not None:
                self.direction = -1 if int(direction) < 0 else 1
        self._wake_event.set()

    def start(self) -> bool:
        if self.running:
            return True
        if not self.kb.supports_per_key or not self.kb.keys or not self.kb.connected:
            return False
        if not self.kb.enter_per_key_mode():
            return False
        self._stop_event.clear()
        self._wake_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def _loop(self) -> None:
        t0 = time.monotonic()
        last_t = t0
        previous_effect = None
        previous_frame = None
        while True:
            self._wake_event.clear()
            if self._stop_event.is_set() or not self.kb.connected:
                break
            now = time.monotonic()
            dt = min(0.1, now - last_t)
            last_t = now
            elapsed = now - t0

            with self._lock:
                eff, spd, br = self.effect_id, self.speed, self.brightness
                c1, c2, background = self.color1, self.color2, self._background
                ox, oy, direction = self.offset_x, self.offset_y, self.direction
                pal = list(self.palette) if self.palette else [c1, c2]
            if eff != previous_effect:
                self._screen_sample_at = -math.inf
                self._screen_pixels = None
                previous_effect = eff
            if br == 0:
                self.kb.fill_all(0, 0, 0)
            else:
                self._render_frame(eff, elapsed, dt, spd, br, c1, c2, ox=ox, oy=oy, direction=direction, pal=pal)
            frame = bytes(channel for key in self.kb.keys for channel in (key.r, key.g, key.b))
            if frame != previous_frame:
                if not self.kb.push_keys():
                    break
                previous_frame = frame
                if self.on_frame:
                    try:
                        self.on_frame()
                    except Exception:
                        pass

            if eff == "static" or br == 0:
                self._wake_event.wait()
            else:
                period = 1 / 18 if background and eff != "reactive_ripple" else 0.032
                self._wake_event.wait(period)

    def _render_frame(
        self,
        eff: str,
        elapsed: float,
        dt: float,
        spd: float,
        br: float,
        c1: RGB,
        c2: RGB,
        ox: float = 0.0,
        oy: float = 0.0,
        direction: int = 1,
        pal: Optional[List[RGB]] = None,
    ) -> None:
        keys = self.kb.keys
        pal = pal if pal and len(pal) >= 1 else [c1, c2]
        t_dir = elapsed * spd * (-1 if direction < 0 else 1)
        shift_x = ox * max(9.0, self._desk_width * 0.5)
        shift_y = oy * 2.5

        if eff == "static":
            col = _scale_rgb(c1, br)
            for k in keys:
                k.set_rgb(*col)

        elif eff == "desk_wave":
            phase = (t_dir * 0.32) % 1.0
            for key in keys:
                x = (key.col + key.width / 2 - shift_x) / self._desk_width
                y_tilt = (key.row - shift_y) * 0.025
                sweep = 0.5 + 0.5 * math.cos((x + y_tilt - phase) * math.tau)
                color = sample_palette(pal, (x + y_tilt - phase) % 1.0, cyclic=True)
                key.set_rgb(*_scale_rgb(color, br * (0.42 + 0.58 * sweep)))

        elif eff == "rainbow_wave":
            phase = t_dir * 0.25
            for k in keys:
                hue = ((k.col - shift_x) / 18.5 + (k.row - shift_y) * 0.04 - phase) % 1.0
                k.set_rgb(*_hsv_to_rgb255(hue, 1.0, br))

        elif eff == "confetti":
            decay = dt * (1.2 * spd)
            spawn_chance = min(0.55, dt * 11.0 * spd)
            for i, k in enumerate(keys):
                self._confetti_levels[i] = max(0.0, self._confetti_levels[i] - decay)
                if random.random() < spawn_chance * 0.16:
                    self._confetti_levels[i] = 1.0
                    self._confetti_colors[i] = _hsv_to_rgb255(random.random(), random.uniform(0.85, 1.0), 1.0)
                lvl = self._confetti_levels[i]
                k.set_rgb(*_scale_rgb(self._confetti_colors[i], lvl * br))

        elif eff == "spiral_vortex":
            cx, cy = 9.0 + shift_x, 2.5 + shift_y
            phase = t_dir * 1.8
            for k in keys:
                dx = (k.col + k.width * 0.5) - cx
                dy = (k.row - cy) * 1.4
                angle = math.atan2(dy, dx) / (2.0 * math.pi)
                dist = math.hypot(dx, dy) * 0.045
                hue = (angle + dist - phase * 0.2) % 1.0
                k.set_rgb(*_hsv_to_rgb255(hue, 1.0, br))

        elif eff == "knight_rider":
            half = max(9.0, self._desk_width * 0.5)
            pos = half + shift_x + half * math.sin(t_dir * 2.2)
            for k in keys:
                kx = k.col + k.width * 0.5
                dist = abs(kx - pos)
                intensity = max(0.0, 1.0 - dist / 3.2) ** 1.6
                base = _scale_rgb(c2, 0.08)
                beam = _scale_rgb(c1, intensity)
                rgb = (
                    min(255, base[0] + beam[0]),
                    min(255, base[1] + beam[1]),
                    min(255, base[2] + beam[2]),
                )
                k.set_rgb(*_scale_rgb(rgb, br))

        elif eff == "color_cycle":
            hue = (t_dir * 0.12) % 1.0
            col = _hsv_to_rgb255(hue, 1.0, br)
            for k in keys:
                k.set_rgb(*col)

        elif eff == "cyber_police":
            phase = (t_dir * 2.6) % len(pal)
            active_zone = int(phase) % len(pal)
            sub = phase - int(phase)
            flash = 1.0 if (sub < 0.22 or (0.35 < sub < 0.57)) else 0.14
            width = max(1.0, self._desk_width)
            for k in keys:
                x_norm = max(0.0, min(0.999, (k.col + k.width * 0.5 - shift_x) / width))
                zone = int(x_norm * len(pal)) % len(pal)
                col = _scale_rgb(pal[zone], (flash if zone == active_zone else 0.09) * br)
                k.set_rgb(*col)

        elif eff == "twinkle_rainbow":
            for i, k in enumerate(keys):
                hue = ((i * 0.6180339887) + elapsed * spd * 0.15) % 1.0
                twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(elapsed * spd * 3.0 + i * 1.7))
                k.set_rgb(*_hsv_to_rgb255(hue, 0.95, twinkle * br))

        elif eff == "reactive_ripple":
            for i, k in enumerate(keys):
                vk = KEY_TO_VK.get(k.name.upper())
                pressed = bool(vk and (_user32.GetAsyncKeyState(vk) & 0x8000))
                if pressed and not self._prev_pressed[i]:
                    cx = k.col + k.width * 0.5
                    cy = float(k.row)
                    self._ripples.append((cx, cy, elapsed))
                    if len(self._ripples) > 12:
                        self._ripples.pop(0)
                if pressed:
                    self._key_glow[i] = 1.0
                else:
                    self._key_glow[i] = max(0.0, self._key_glow[i] - dt * 2.2 * spd)
                self._prev_pressed[i] = pressed

            max_age = 1.6 / max(0.4, spd)
            self._ripples = [rp for rp in self._ripples if (elapsed - rp[2]) < max_age]

            wave_speed = 9.0 * spd
            for i, k in enumerate(keys):
                kx = k.col + k.width * 0.5
                ky = float(k.row)
                wave_val = 0.0
                for rx, ry, birth in self._ripples:
                    age = elapsed - birth
                    radius = age * wave_speed
                    dist = math.hypot(kx - rx, (ky - ry) * 1.15)
                    band = max(0.0, 1.0 - abs(dist - radius) / 1.8)
                    fade = max(0.0, 1.0 - age / max_age)
                    wave_val = max(wave_val, band * fade)

                base = _scale_rgb(c1, 0.06)
                glow = _scale_rgb(c1, self._key_glow[i])
                ripple = _scale_rgb(c2, wave_val)
                r = min(255, base[0] + glow[0] + ripple[0])
                g = min(255, base[1] + glow[1] + ripple[1])
                b = min(255, base[2] + glow[2] + ripple[2])
                k.set_rgb(*_scale_rgb((r, g, b), br))

        elif eff == "ambilight":
            if self._sampler is None:
                self._sampler = _ScreenSampler()
            if elapsed - self._screen_sample_at >= 1 / 8:
                self._screen_pixels = self._sampler.sample()
                self._screen_sample_at = elapsed
            pixels = self._screen_pixels
            if pixels is not None:
                alpha = min(1.0, dt * 8.0 * spd)
                for i, k in enumerate(keys):
                    sx = max(0, min(18, int(round(k.col))))
                    sy = max(0, min(5, k.row))
                    tr, tg, tb = pixels[sy * 19 + sx]
                    sr, sg, sb = self._ambi_smooth[i]
                    sr += (tr - sr) * alpha
                    sg += (tg - sg) * alpha
                    sb += (tb - sb) * alpha
                    self._ambi_smooth[i] = (sr, sg, sb)
                    k.set_rgb(*_scale_rgb((int(sr), int(sg), int(sb)), br))
            else:
                col = _scale_rgb(c1, 0.25 * br)
                for k in keys:
                    k.set_rgb(*col)

        elif eff == "fire":
            for col_i in range(19):
                self._fire_heat[6][col_i] = random.uniform(0.55, 1.0)
            for row_i in range(5, -1, -1):
                for col_i in range(19):
                    below = self._fire_heat[row_i + 1][col_i]
                    left = self._fire_heat[row_i + 1][max(0, col_i - 1)]
                    right = self._fire_heat[row_i + 1][min(18, col_i + 1)]
                    cool = random.uniform(0.04, 0.20) / max(0.5, spd * 0.8)
                    val = max(0.0, (below * 0.55 + left * 0.22 + right * 0.23) - cool)
                    self._fire_heat[row_i][col_i] = val

            for k in keys:
                cx = max(0, min(18, int(round(k.col))))
                heat = max(0.0, min(1.0, self._fire_heat[min(5, k.row)][cx]))
                if heat < 0.35:
                    rgb = _lerp_rgb((15, 0, 0), (220, 35, 0), heat / 0.35)
                elif heat < 0.72:
                    rgb = _lerp_rgb((220, 35, 0), (255, 175, 0), (heat - 0.35) / 0.37)
                else:
                    rgb = _lerp_rgb((255, 175, 0), (255, 255, 190), (heat - 0.72) / 0.28)
                k.set_rgb(*_scale_rgb(rgb, br))

        elif eff == "gradient":
            phase = t_dir * 0.14
            for k in keys:
                t = ((k.col - shift_x) / max(1.0, self._desk_width) + (k.row - shift_y) * 0.04 - phase) % 1.0
                rgb = sample_palette(pal, t, cyclic=True)
                k.set_rgb(*_scale_rgb(rgb, br))

        elif eff == "breathing":
            pulse = 0.5 - 0.5 * math.cos(elapsed * spd * 2.2)
            cycle = (elapsed * spd * 0.35) % max(1, len(pal))
            idx = int(cycle) % len(pal)
            col = _scale_rgb(pal[idx], (0.06 + 0.94 * pulse) * br)
            for k in keys:
                k.set_rgb(*col)

        elif eff == "aurora":
            phase = t_dir * 0.55
            for k in keys:
                v = 0.5 + 0.5 * math.sin((k.col - shift_x) * 0.35 + phase + math.sin((k.row - shift_y) * 0.7 - phase * 0.6))
                hue = 0.42 + 0.32 * v
                k.set_rgb(*_hsv_to_rgb255(hue, 0.92, br * (0.45 + 0.55 * v)))

        elif eff == "sparkle":
            decay = dt * (1.5 * spd)
            spawn_chance = min(0.35, dt * 6.0 * spd)
            for i, k in enumerate(keys):
                self._sparkle_levels[i] = max(0.0, self._sparkle_levels[i] - decay)
                if random.random() < spawn_chance * 0.12:
                    self._sparkle_levels[i] = 1.0
                    self._sparkle_colors[i] = random.choice(pal)
                lvl = self._sparkle_levels[i]
                base = _scale_rgb(c1, 0.06 * br)
                spark = _scale_rgb(self._sparkle_colors[i], lvl * br)
                k.set_rgb(
                    min(255, base[0] + spark[0]),
                    min(255, base[1] + spark[1]),
                    min(255, base[2] + spark[2]),
                )

        elif eff == "cyber_rain":
            col_count = max(19, int(math.ceil(self._desk_width)) + 1)
            for col_idx in range(col_count):
                if col_idx not in self._rain_drops:
                    if random.random() < dt * 1.4 * spd:
                        self._rain_drops[col_idx] = -0.5
                else:
                    self._rain_drops[col_idx] += dt * (4.5 * spd)
                    if self._rain_drops[col_idx] > 7.5:
                        del self._rain_drops[col_idx]

            for k in keys:
                col_idx = int(round(k.col))
                drop_y = self._rain_drops.get(col_idx)
                if drop_y is None:
                    k.set_rgb(*_scale_rgb(c1, 0.04 * br))
                else:
                    dist = drop_y - k.row
                    if 0.0 <= dist < 0.7:
                        head = _lerp_rgb(c1, (255, 255, 255), 0.5)
                        k.set_rgb(*_scale_rgb(head, br))
                    elif 0.7 <= dist < 3.2:
                        fade = max(0.0, 1.0 - (dist - 0.7) / 2.5)
                        k.set_rgb(*_scale_rgb(c1, fade * br))
                    else:
                        k.set_rgb(*_scale_rgb(c1, 0.04 * br))

        elif eff == "lava_lamp":
            t = t_dir * 0.45
            for k in keys:
                x = (k.col + k.width * 0.5 - shift_x) * 0.28
                y = (k.row - shift_y) * 0.55
                v1 = math.sin(x + t) + math.cos(y - t * 0.7)
                v2 = math.sin((x - y) * 0.7 + t * 1.1)
                mix_v = 0.5 + 0.5 * math.sin((v1 + v2) * 0.9)
                rgb = sample_palette(pal, mix_v, cyclic=False)
                k.set_rgb(*_scale_rgb(rgb, br * (0.4 + 0.6 * mix_v)))

        elif eff == "plasma":
            t = t_dir * 1.3
            for k in keys:
                x = (k.col + k.width * 0.5 - shift_x) * 0.25
                y = (k.row - shift_y) * 0.4
                v = (
                    math.sin(x + t)
                    + math.sin(y - t * 0.8)
                    + math.sin((x + y) * 0.7 + t * 0.6)
                    + math.sin(math.hypot(x - 2.5, y - 1.2) - t)
                ) * 0.25
                hue = (0.5 + 0.5 * v + t_dir * 0.08) % 1.0
                k.set_rgb(*_hsv_to_rgb255(hue, 0.95, br))

        elif eff == "ocean_tide":
            t = t_dir * 0.9
            for k in keys:
                x = (k.col + k.width * 0.5 - shift_x) / max(1.0, self._desk_width)
                wave = 0.5 + 0.5 * math.sin(x * math.tau * 1.3 - t + (k.row - shift_y) * 0.25)
                if wave > 0.86:
                    foam = (wave - 0.86) / 0.14
                    rgb = _lerp_rgb(pal[-1], (235, 250, 255), foam * 0.75)
                else:
                    rgb = sample_palette(pal, wave / 0.86, cyclic=False)
                k.set_rgb(*_scale_rgb(rgb, br * (0.35 + 0.65 * wave)))

        elif eff == "sunset":
            t = t_dir * 0.35
            for k in keys:
                y_norm = max(0.0, min(1.0, (k.row - shift_y + 0.3 * math.sin((k.col - shift_x) * 0.25 + t)) / 5.0))
                rgb = sample_palette(pal, y_norm, cyclic=False)
                k.set_rgb(*_scale_rgb(rgb, br))

        elif eff == "meteor_shower":
            span = max(18.0, self._desk_width) + 8.0
            head1 = (t_dir * 11.0 + shift_x) % span - 4.0
            head2 = (t_dir * 11.0 + shift_x + span * 0.5) % span - 4.0
            for k in keys:
                kx = k.col + k.width * 0.5
                glow = 0.0
                for head in (head1, head2):
                    d = (head - kx) if direction >= 0 else (kx - head)
                    if 0.0 <= d <= 6.5:
                        glow = max(glow, (1.0 - d / 6.5) ** 1.8)
                base = _scale_rgb(c2, 0.08)
                tail = _lerp_rgb(c1, (255, 255, 255), glow * 0.55)
                beam = _scale_rgb(tail, glow)
                rgb = (
                    min(255, base[0] + beam[0]),
                    min(255, base[1] + beam[1]),
                    min(255, base[2] + beam[2]),
                )
                k.set_rgb(*_scale_rgb(rgb, br))

        elif eff == "heartbeat":
            cycle = (elapsed * spd * 0.85) % 1.0
            beat1 = math.exp(-((cycle - 0.16) / 0.065) ** 2)
            beat2 = 0.72 * math.exp(-((cycle - 0.33) / 0.075) ** 2)
            pulse = min(1.0, max(beat1, beat2))
            rgb = _lerp_rgb(_scale_rgb(c2, 0.18), c1, pulse)
            col = _scale_rgb(rgb, br * (0.35 + 0.65 * pulse))
            for k in keys:
                k.set_rgb(*col)
