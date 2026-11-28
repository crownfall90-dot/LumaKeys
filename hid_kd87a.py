"""
Драйвер HID для клавиатуры Dark Project KD87A (VID: 0x0416, PID: 0xC345).
Работает напрямую через Windows API (setupapi.dll, hid.dll, kernel32.dll)
без сторонних зависимостей.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
from dataclasses import dataclass
from typing import List, Optional, Tuple

VID = 0x0416
PID = 0xC345
TARGET_USAGE_PAGE = 0xFF1B
TARGET_USAGE = 0x0091
REPORT_SIZE = 64

# Режимы аппаратной подсветки (1..16)
HARDWARE_MODES: List[Tuple[int, str]] = [
    (1, "Плавная смена с затуханием"),
    (2, "Радуга"),
    (3, "Плавный перелив цветов"),
    (4, "Круговая волна"),
    (5, "Спектр / Хаос"),
    (6, "Реакция на нажатие (цвет)"),
    (7, "Реакция на нажатие (строка)"),
    (8, "Реакция на нажатие (волна)"),
    (9, "Случайные цвета"),
    (10, "Ручной (по клавишам)"),
    (11, "Нажатие + затухание"),
    (12, "Эквалайзер 1"),
    (13, "Эквалайзер 2"),
    (14, "Диагональная волна"),
    (15, "Бегущие линии"),
    (16, "Расходящийся круг"),
]

BRIGHTNESS_LABELS: List[Tuple[int, str]] = [
    (1, "Выкл"),
    (2, "Низкая"),
    (3, "Средняя"),
    (4, "Высокая"),
]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("InterfaceClassGuid", _GUID),
        ("Flags", wt.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


class _HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wt.USHORT),
        ("UsagePage", wt.USHORT),
        ("InputReportByteLength", wt.USHORT),
        ("OutputReportByteLength", wt.USHORT),
        ("FeatureReportByteLength", wt.USHORT),
        ("Reserved", wt.USHORT * 17),
        ("NumberLinkCollectionNodes", wt.USHORT),
        ("NumberInputButtonCaps", wt.USHORT),
        ("NumberInputValueCaps", wt.USHORT),
        ("NumberInputDataIndices", wt.USHORT),
        ("NumberOutputButtonCaps", wt.USHORT),
        ("NumberOutputValueCaps", wt.USHORT),
        ("NumberOutputDataIndices", wt.USHORT),
        ("NumberFeatureButtonCaps", wt.USHORT),
        ("NumberFeatureValueCaps", wt.USHORT),
        ("NumberFeatureDataIndices", wt.USHORT),
    ]


_hid = ctypes.windll.hid
_setupapi = ctypes.windll.setupapi
_kernel32 = ctypes.windll.kernel32

_setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(_GUID),
    wt.DWORD,
    ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
]
_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
    ctypes.c_void_p,
    wt.DWORD,
    ctypes.POINTER(wt.DWORD),
    ctypes.c_void_p,
]
_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

_kernel32.CreateFileW.restype = ctypes.c_void_p
_kernel32.CreateFileW.argtypes = [
    wt.LPCWSTR,
    wt.DWORD,
    wt.DWORD,
    ctypes.c_void_p,
    wt.DWORD,
    wt.DWORD,
    ctypes.c_void_p,
]
_kernel32.WriteFile.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wt.DWORD,
    ctypes.POINTER(wt.DWORD),
    ctypes.c_void_p,
]
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

_hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]

_INVALID_HANDLE = ctypes.c_void_p(-1).value
_GENERIC_READ_WRITE = 0xC0000000
_FILE_SHARE_RW = 0x03
_OPEN_EXISTING = 3


@dataclass
class KeyDef:
    name: str
    addr: int  # 1-based byte index from protocol; R = addr-1, G = addr, B = addr+1
    row: int
    col: float
    width: float = 1.0
    r: int = 0
    g: int = 0
    b: int = 0

    def set_rgb(self, r: int, g: int, b: int) -> None:
        self.r = max(0, min(255, int(r)))
        self.g = max(0, min(255, int(g)))
        self.b = max(0, min(255, int(b)))


def build_keymap() -> List[KeyDef]:
    """Возвращает 87 клавиш Dark Project KD87A с адресами и координатами раскладки."""
    # (name, addr, row, col, width)
    raw = [
        # Row 0: Function row
        ("ESC", 7, 0, 0.0, 1.0),
        ("F1", 13, 0, 2.0, 1.0),
        ("F2", 16, 0, 3.0, 1.0),
        ("F3", 19, 0, 4.0, 1.0),
        ("F4", 22, 0, 5.0, 1.0),
        ("F5", 28, 0, 6.5, 1.0),
        ("F6", 31, 0, 7.5, 1.0),
        ("F7", 34, 0, 8.5, 1.0),
        ("F8", 37, 0, 9.5, 1.0),
        ("F9", 40, 0, 11.0, 1.0),
        ("F10", 43, 0, 12.0, 1.0),
        ("F11", 46, 0, 13.0, 1.0),
        ("F12", 49, 0, 14.0, 1.0),
        ("PRT", 52, 0, 15.25, 1.0),
        ("SCR", 55, 0, 16.25, 1.0),
        ("PAUSE", 58, 0, 17.25, 1.0),

        # Row 1: Numbers
        ("~", 83, 1, 0.0, 1.0),
        ("1", 86, 1, 1.0, 1.0),
        ("2", 89, 1, 2.0, 1.0),
        ("3", 92, 1, 3.0, 1.0),
        ("4", 95, 1, 4.0, 1.0),
        ("5", 98, 1, 5.0, 1.0),
        ("6", 101, 1, 6.0, 1.0),
        ("7", 104, 1, 7.0, 1.0),
        ("8", 107, 1, 8.0, 1.0),
        ("9", 110, 1, 9.0, 1.0),
        ("0", 113, 1, 10.0, 1.0),
        ("-", 116, 1, 11.0, 1.0),
        ("=", 119, 1, 12.0, 1.0),
        ("BACK", 135, 1, 13.0, 2.0),
        ("INS", 138, 1, 15.25, 1.0),
        ("HOME", 141, 1, 16.25, 1.0),
        ("PGUP", 144, 1, 17.25, 1.0),

        # Row 2: QWERTY
        ("TAB", 159, 2, 0.0, 1.5),
        ("Q", 162, 2, 1.5, 1.0),
        ("W", 165, 2, 2.5, 1.0),
        ("E", 168, 2, 3.5, 1.0),
        ("R", 171, 2, 4.5, 1.0),
        ("T", 174, 2, 5.5, 1.0),
        ("Y", 177, 2, 6.5, 1.0),
        ("U", 180, 2, 7.5, 1.0),
        ("I", 183, 2, 8.5, 1.0),
        ("O", 186, 2, 9.5, 1.0),
        ("P", 199, 2, 10.5, 1.0),
        ("[", 202, 2, 11.5, 1.0),
        ("]", 205, 2, 12.5, 1.0),
        ("\\", 211, 2, 13.5, 1.5),
        ("DEL", 214, 2, 15.25, 1.0),
        ("END", 217, 2, 16.25, 1.0),
        ("PGDN", 220, 2, 17.25, 1.0),

        # Row 3: ASDF
        ("CAPS", 235, 3, 0.0, 1.75),
        ("A", 241, 3, 1.75, 1.0),
        ("S", 244, 3, 2.75, 1.0),
        ("D", 247, 3, 3.75, 1.0),
        ("F", 250, 3, 4.75, 1.0),
        ("G", 263, 3, 5.75, 1.0),
        ("H", 266, 3, 6.75, 1.0),
        ("J", 269, 3, 7.75, 1.0),
        ("K", 272, 3, 8.75, 1.0),
        ("L", 275, 3, 9.75, 1.0),
        (";", 278, 3, 10.75, 1.0),
        ("'", 281, 3, 11.75, 1.0),
        ("ENTER", 287, 3, 12.75, 2.25),

        # Row 4: ZXCV
        ("LSHIFT", 311, 4, 0.0, 2.25),
        ("Z", 327, 4, 2.25, 1.0),
        ("X", 330, 4, 3.25, 1.0),
        ("C", 333, 4, 4.25, 1.0),
        ("V", 336, 4, 5.25, 1.0),
        ("B", 339, 4, 6.25, 1.0),
        ("N", 342, 4, 7.25, 1.0),
        ("M", 345, 4, 8.25, 1.0),
        (",", 348, 4, 9.25, 1.0),
        (".", 351, 4, 10.25, 1.0),
        ("/", 354, 4, 11.25, 1.0),
        ("RSHIFT", 363, 4, 12.25, 2.75),
        ("UP", 369, 4, 16.25, 1.0),

        # Row 5: Bottom
        ("LCTRL", 397, 5, 0.0, 1.25),
        ("WIN", 400, 5, 1.25, 1.25),
        ("LALT", 403, 5, 2.5, 1.25),
        ("SPACE", 415, 5, 3.75, 6.25),
        ("RALT", 427, 5, 10.0, 1.25),
        ("FN", 430, 5, 11.25, 1.25),
        ("MENU", 433, 5, 12.5, 1.25),
        ("RCTRL", 436, 5, 13.75, 1.25),
        ("LEFT", 442, 5, 15.25, 1.0),
        ("DOWN", 455, 5, 16.25, 1.0),
        ("RIGHT", 458, 5, 17.25, 1.0),
    ]
    return [KeyDef(name=n, addr=a, row=r, col=c, width=w) for (n, a, r, c, w) in raw]


def find_kd87a_hid_path(vid: int = VID, pid: int = PID) -> Optional[str]:
    """Ищет путь HID-интерфейса клавиатуры с UsagePage 0xFF1B и Usage 0x0091."""
    needle = f"vid_{vid:04x}&pid_{pid:04x}"
    guid = _GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(guid))
    info = _setupapi.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)
    if not info or info == _INVALID_HANDLE:
        return None

    try:
        data = _SP_DEVICE_INTERFACE_DATA()
        data.cbSize = ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA)
        idx = 0
        ptr_size = ctypes.sizeof(ctypes.c_void_p)
        detail_cb_size = 8 if ptr_size == 8 else 6

        while _setupapi.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(guid), idx, ctypes.byref(data)):
            idx += 1
            req = wt.DWORD(0)
            _setupapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(data), None, 0, ctypes.byref(req), None)
            if req.value == 0:
                continue
            buf = ctypes.create_string_buffer(req.value)
            ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0] = detail_cb_size
            if not _setupapi.SetupDiGetDeviceInterfaceDetailW(
                info, ctypes.byref(data), buf, req.value, ctypes.byref(req), None
            ):
                continue

            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            if needle not in path.lower():
                continue

            h = _kernel32.CreateFileW(path, 0, _FILE_SHARE_RW, None, _OPEN_EXISTING, 0, None)
            if h is None or h == _INVALID_HANDLE:
                continue
            try:
                pp = ctypes.c_void_p()
                if _hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
                    try:
                        caps = _HIDP_CAPS()
                        _hid.HidP_GetCaps(pp, ctypes.byref(caps))
                        if caps.UsagePage == TARGET_USAGE_PAGE and caps.Usage == TARGET_USAGE:
                            return path
                    finally:
                        _hid.HidD_FreePreparsedData(pp)
            finally:
                _kernel32.CloseHandle(h)
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(info)

    return None


class KD87AKeyboard:
    """Контроллер подсветки Dark Project KD87A."""

    def __init__(self) -> None:
        self._handle: Optional[int] = None
        self._lock = threading.Lock()
        self.keys: List[KeyDef] = build_keymap()
        self._rgb_buffer = self._create_rgb_template()
        self.device_path: Optional[str] = None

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
            path = find_kd87a_hid_path()
            if not path:
                return False
            h = _kernel32.CreateFileW(path, _GENERIC_READ_WRITE, _FILE_SHARE_RW, None, _OPEN_EXISTING, 0, None)
            if h is None or h == _INVALID_HANDLE:
                return False
            self._handle = h
            self.device_path = path
            return True

    def disconnect(self) -> None:
        with self._lock:
            self._close_unlocked()

    def _close_unlocked(self) -> None:
        if self._handle is not None:
            _kernel32.CloseHandle(self._handle)
            self._handle = None
            self.device_path = None

    def _write_report(self, data: bytes) -> bool:
        """Отправляет один 64-байтный HID Output Report (дополняя нулями при необходимости)."""
        if self._handle is None:
            return False
        if len(data) < REPORT_SIZE:
            padded = data + b"\x00" * (REPORT_SIZE - len(data))
        elif len(data) > REPORT_SIZE:
            padded = data[:REPORT_SIZE]
        else:
            padded = data

        written = wt.DWORD(0)
        ok = _kernel32.WriteFile(self._handle, padded, REPORT_SIZE, ctypes.byref(written), None)
        if not ok or written.value != REPORT_SIZE:
            self._close_unlocked()
            return False
        return True

    def set_hardware_mode(
        self,
        mode: int = 10,
        brightness: int = 4,
        speed: int = 3,
        color: Tuple[int, int, int] = (255, 0, 128),
        rainbow: bool = False,
    ) -> bool:
        """Отправляет пакет конфигурации аппаратного режима (64 байта)."""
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
            return self._write_report(bytes(pkt))

    def push_keys(self) -> bool:
        """Отправляет текущие цвета всех 87 клавиш (8 HID-отчетов по 64 байта)."""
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
                if not self._write_report(bytes(buf[start:end])):
                    return False
            return True

    def fill_all(self, r: int, g: int, b: int) -> None:
        for k in self.keys:
            k.set_rgb(r, g, b)
