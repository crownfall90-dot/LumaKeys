"""
Драйвер для клавиатуры Dark Project KD87A (VID: 0x0416, PID: 0xC345).
"""

from __future__ import annotations

import threading
from typing import List, Optional

from drivers.base import BaseKeyboardDriver, KeyDef, ModeDef, RGB
from drivers.win32_hid import close_hid, enumerate_hid_devices, open_hid_rw, write_hid_report

VID = 0x0416
PID = 0xC345
TARGET_USAGE_PAGE = 0xFF1B
TARGET_USAGE = 0x0091
REPORT_SIZE = 64

REACTIVE_IDS = {6, 7, 8, 11, 12, 13, 16}

KD87A_MODES: List[ModeDef] = [
    ModeDef(1, "Плавная смена с затуханием"),
    ModeDef(2, "Радуга"),
    ModeDef(3, "Плавный перелив цветов"),
    ModeDef(4, "Круговая волна"),
    ModeDef(5, "Спектр / Хаос"),
    ModeDef(6, "Реакция на нажатие (цвет)", "при нажатии"),
    ModeDef(7, "Реакция на нажатие (строка)", "при нажатии"),
    ModeDef(8, "Реакция на нажатие (волна)", "при нажатии"),
    ModeDef(9, "Случайные цвета"),
    ModeDef(10, "Ручной (по клавишам)", "ручной"),
    ModeDef(11, "Нажатие + затухание", "при нажатии"),
    ModeDef(12, "Эквалайзер 1", "при нажатии"),
    ModeDef(13, "Эквалайзер 2", "при нажатии"),
    ModeDef(14, "Диагональная волна"),
    ModeDef(15, "Бегущие линии"),
    ModeDef(16, "Расходящийся круг", "при нажатии"),
]


def build_kd87a_keymap() -> List[KeyDef]:
    raw = [
        ("ESC", 7, 0, 0.0, 1.0), ("F1", 13, 0, 2.0, 1.0), ("F2", 16, 0, 3.0, 1.0),
        ("F3", 19, 0, 4.0, 1.0), ("F4", 22, 0, 5.0, 1.0), ("F5", 28, 0, 6.5, 1.0),
        ("F6", 31, 0, 7.5, 1.0), ("F7", 34, 0, 8.5, 1.0), ("F8", 37, 0, 9.5, 1.0),
        ("F9", 40, 0, 11.0, 1.0), ("F10", 43, 0, 12.0, 1.0), ("F11", 46, 0, 13.0, 1.0),
        ("F12", 49, 0, 14.0, 1.0), ("PRT", 52, 0, 15.25, 1.0), ("SCR", 55, 0, 16.25, 1.0),
        ("PAUSE", 58, 0, 17.25, 1.0),

        ("~", 83, 1, 0.0, 1.0), ("1", 86, 1, 1.0, 1.0), ("2", 89, 1, 2.0, 1.0),
        ("3", 92, 1, 3.0, 1.0), ("4", 95, 1, 4.0, 1.0), ("5", 98, 1, 5.0, 1.0),
        ("6", 101, 1, 6.0, 1.0), ("7", 104, 1, 7.0, 1.0), ("8", 107, 1, 8.0, 1.0),
        ("9", 110, 1, 9.0, 1.0), ("0", 113, 1, 10.0, 1.0), ("-", 116, 1, 11.0, 1.0),
        ("=", 119, 1, 12.0, 1.0), ("BACK", 135, 1, 13.0, 2.0), ("INS", 138, 1, 15.25, 1.0),
        ("HOME", 141, 1, 16.25, 1.0), ("PGUP", 144, 1, 17.25, 1.0),

        ("TAB", 159, 2, 0.0, 1.5), ("Q", 162, 2, 1.5, 1.0), ("W", 165, 2, 2.5, 1.0),
        ("E", 168, 2, 3.5, 1.0), ("R", 171, 2, 4.5, 1.0), ("T", 174, 2, 5.5, 1.0),
        ("Y", 177, 2, 6.5, 1.0), ("U", 180, 2, 7.5, 1.0), ("I", 183, 2, 8.5, 1.0),
        ("O", 186, 2, 9.5, 1.0), ("P", 199, 2, 10.5, 1.0), ("[", 202, 2, 11.5, 1.0),
        ("]", 205, 2, 12.5, 1.0), ("\\", 211, 2, 13.5, 1.5), ("DEL", 214, 2, 15.25, 1.0),
        ("END", 217, 2, 16.25, 1.0), ("PGDN", 220, 2, 17.25, 1.0),

        ("CAPS", 235, 3, 0.0, 1.75), ("A", 241, 3, 1.75, 1.0), ("S", 244, 3, 2.75, 1.0),
        ("D", 247, 3, 3.75, 1.0), ("F", 250, 3, 4.75, 1.0), ("G", 263, 3, 5.75, 1.0),
        ("H", 266, 3, 6.75, 1.0), ("J", 269, 3, 7.75, 1.0), ("K", 272, 3, 8.75, 1.0),
        ("L", 275, 3, 9.75, 1.0), (";", 278, 3, 10.75, 1.0), ("'", 281, 3, 11.75, 1.0),
        ("ENTER", 287, 3, 12.75, 2.25),

        ("LSHIFT", 311, 4, 0.0, 2.25), ("Z", 327, 4, 2.25, 1.0), ("X", 330, 4, 3.25, 1.0),
        ("C", 333, 4, 4.25, 1.0), ("V", 336, 4, 5.25, 1.0), ("B", 339, 4, 6.25, 1.0),
        ("N", 342, 4, 7.25, 1.0), ("M", 345, 4, 8.25, 1.0), (",", 348, 4, 9.25, 1.0),
        (".", 351, 4, 10.25, 1.0), ("/", 354, 4, 11.25, 1.0), ("RSHIFT", 363, 4, 12.25, 2.75),
        ("UP", 369, 4, 16.25, 1.0),

        ("LCTRL", 397, 5, 0.0, 1.25), ("WIN", 400, 5, 1.25, 1.25), ("LALT", 403, 5, 2.5, 1.25),
        ("SPACE", 415, 5, 3.75, 6.25), ("RALT", 427, 5, 10.0, 1.25), ("FN", 430, 5, 11.25, 1.25),
        ("MENU", 433, 5, 12.5, 1.25), ("RCTRL", 436, 5, 13.75, 1.25), ("LEFT", 442, 5, 15.25, 1.0),
        ("DOWN", 455, 5, 16.25, 1.0), ("RIGHT", 458, 5, 17.25, 1.0),
    ]
    return [KeyDef(name=n, addr=a, row=r, col=c, width=w) for (n, a, r, c, w) in raw]


class DarkProjectKD87ADriver(BaseKeyboardDriver):
    driver_name = "Dark Project HID"
    device_name = "Dark Project KD87A (0416:C345)"
    supports_hardware_modes = True
    supports_per_key = True
    supports_rainbow_flag = True
    max_brightness = 4
    max_speed = 6

    def __init__(self, path: Optional[str] = None) -> None:
        super().__init__()
        self._path = path
        self._handle: Optional[int] = None
        self._lock = threading.Lock()
        self.keys = build_kd87a_keymap()
        self.hardware_modes = list(KD87A_MODES)
        self._rgb_buffer = self._create_rgb_template()

    @staticmethod
    def _create_rgb_template() -> bytearray:
        buf = bytearray(7 * 64 + 12)
        for chunk_idx in range(7):
            offset = chunk_idx * 64
            buf[offset : offset + 6] = bytes([0x01, 0x0F, 0x00, 0x00, chunk_idx, 0x36])
        offset = 7 * 64
        buf[offset : offset + 6] = bytes([0x01, 0x0F, 0x00, 0x00, 0x07, 0x12])
        return buf

    @property
    def connected(self) -> bool:
        return self._handle is not None

    def connect(self) -> bool:
        with self._lock:
            self._close_unlocked()
            target_path = self._path
            if not target_path:
                found = enumerate_hid_devices(vid=VID, pid=PID, usage_page=TARGET_USAGE_PAGE, usage=TARGET_USAGE)
                if not found:
                    return False
                target_path = found[0].path
            h = open_hid_rw(target_path)
            if h is None:
                return False
            self._handle = h
            self._path = target_path
            return True

    def disconnect(self) -> None:
        with self._lock:
            self._close_unlocked()

    def _close_unlocked(self) -> None:
        close_hid(self._handle)
        self._handle = None

    def set_hardware_mode(
        self,
        mode: int = 10,
        brightness: int = 4,
        speed: int = 3,
        color: RGB = (124, 92, 255),
        rainbow: bool = False,
    ) -> bool:
        mode = max(1, min(16, int(mode)))
        brightness = max(1, min(4, int(brightness)))
        speed = max(1, min(6, int(speed)))
        r, g, b = (max(0, min(255, int(c))) for c in color)

        pkt = bytearray(REPORT_SIZE)
        pkt[0] = 0x01
        pkt[1] = 0x07
        pkt[6] = mode
        pkt[7] = brightness
        pkt[8] = speed
        pkt[9] = 0xFF
        pkt[12] = r
        pkt[13] = g
        pkt[14] = b
        pkt[16] = 0x01 if rainbow else 0x00

        with self._lock:
            ok = write_hid_report(self._handle, bytes(pkt), REPORT_SIZE)
            if not ok:
                self._close_unlocked()
            return ok

    def enter_per_key_mode(self) -> bool:
        return self.set_hardware_mode(mode=10, brightness=4, speed=3, color=(124, 92, 255), rainbow=False)

    def push_keys(self) -> bool:
        buf = self._rgb_buffer
        for k in self.keys:
            idx = k.addr - 1
            buf[idx] = k.r
            buf[idx + 1] = k.g
            buf[idx + 2] = k.b

        with self._lock:
            if self._handle is None:
                return False
            for chunk_idx in range(8):
                start = chunk_idx * 64
                end = min(start + 64, len(buf))
                if not write_hid_report(self._handle, bytes(buf[start:end]), REPORT_SIZE):
                    self._close_unlocked()
                    return False
            return True
