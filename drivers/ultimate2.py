"""USB/2.4G HID RGB lighting driver for 8BitDo Ultimate 2 controllers."""
from __future__ import annotations

import struct
from threading import Lock
import time

import hid

from drivers.base import BaseKeyboardDriver, DeviceCandidate, KeyDef, ModeDef
from drivers.win32_hid import enumerate_hid_devices

VID = 0x2DC8
PID_DONGLE = 0x6013
PID_WIRED = 0x310B
PID_BT = 0x6012

_REPORT_SIZE = 64
_CFG_SIZE = 1592
_SLOT_FLAG = 0x20200911
_CMD_WRITE = 1
_CMD_READ = 2
_CMD_COMMIT = 6
_CMD_REPORT = 7
_CMD_SET_THEME = 0x40
_CMD_DONGLE_CONN = 0x0120
_COMMIT_SUB = 0x123

ULTIMATE2_MODES = [
    ModeDef(4, "Свой цвет (кольца)"),
    ModeDef(2, "Динамическая подсветка"),
    ModeDef(3, "Огненное колесо"),
]


def _crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if (crc ^ byte) & 1 else 0)
            byte >>= 1
    return crc


def _build_packet(cmd: int, sub: int = 0, data: bytes = b"", total: int = 0, offset: int = 0, length: int | None = None) -> bytes:
    length = len(data) if length is None else length
    padded = data.ljust(length, b"\x00")
    header = struct.pack("<HHHHII", cmd, sub, length, _crc16(padded), total, offset)
    return (b"\x81\x04" + header + padded).ljust(_REPORT_SIZE, b"\x00")


def _parse_reply(report: bytes, cmd: int):
    if len(report) >= 18 and report[0] == 2 and report[1] == 4 and struct.unpack_from("<HH", report, 2) == (4, cmd):
        n = struct.unpack_from("<H", report, 6)[0]
        return n, report[18:18 + n]
    return None


class Ultimate2Driver(BaseKeyboardDriver):
    driver_name = "8BitDo HID"
    device_name = "8BitDo Ultimate 2"
    supports_hardware_modes = True
    supports_per_key = True
    supports_rainbow_flag = False
    max_brightness = 4
    max_speed = 15

    def __init__(self, path: str, pid: int = PID_DONGLE):
        super().__init__()
        self.path = path
        self.pid = pid
        self.keys = [
            KeyDef("Левый стик", 0, 2, 0.0, 1.4),
            KeyDef("Правый стик", 1, 2, 2.0, 1.4),
        ]
        self.hardware_modes = list(ULTIMATE2_MODES)
        self.device = None
        self.lock = Lock()
        self._last_rgb = None
        self._last_commit = 0.0

    @property
    def connected(self) -> bool:
        return self.device is not None

    def _exchange(self, packet: bytes, cmd: int, timeout_ms: int = 350):
        if self.device is None:
            return None
        self.device.write(packet)
        deadline = time.monotonic() + timeout_ms / 1000.0
        while time.monotonic() < deadline:
            raw = bytes(self.device.read(_REPORT_SIZE, 100))
            if not raw:
                continue
            parsed = _parse_reply(raw, cmd)
            if parsed is not None:
                return parsed
        return None

    def connect(self) -> bool:
        self.disconnect()
        dev = hid.device()
        try:
            dev.open_path(self.path.encode())
            dev.set_nonblocking(0)
            self.device = dev
            if self.pid == PID_DONGLE:
                res = self._exchange(_build_packet(_CMD_DONGLE_CONN), _CMD_DONGLE_CONN, timeout_ms=250)
                if not res or not res[1] or res[1][0] != 1:
                    self.disconnect()
                    return False
        except OSError:
            dev.close()
            self.device = None
            return False
        return True

    def disconnect(self) -> None:
        if self.device is not None:
            try:
                self.device.close()
            except OSError:
                pass
            self.device = None
        self._last_rgb = None

    def _active_slot(self) -> int:
        res = self._exchange(_build_packet(_CMD_READ, 0, total=_CFG_SIZE, offset=0, length=20), _CMD_READ, timeout_ms=300)
        if res and len(res[1]) >= 20:
            slot = struct.unpack_from("<H", res[1], 18)[0]
            if 0 <= slot <= 2:
                return slot
        return 0

    def _write_chunks(self, offset: int, payload: bytes) -> bool:
        pos = 0
        while pos < len(payload):
            chunk = payload[pos:pos + 44]
            if not self._exchange(
                _build_packet(_CMD_WRITE, 0, data=chunk, total=_CFG_SIZE, offset=offset + pos),
                _CMD_WRITE,
                timeout_ms=350,
            ):
                return False
            pos += len(chunk)
        return True

    def _apply_theme_and_color(self, theme: int, color: tuple[int, int, int], speed: int = 8) -> bool:
        if self.device is None:
            return False
        if theme == 5:
            return self._exchange(_build_packet(_CMD_SET_THEME, 5), _CMD_SET_THEME, timeout_ms=350) is not None
        slot = self._active_slot()
        packed_rgb = (color[0] << 16) | (color[1] << 8) | color[2]
        self._exchange(_build_packet(_CMD_REPORT, 0), _CMD_REPORT, timeout_ms=200)
        try:
            if theme == 2:
                data = struct.pack("<III", _SLOT_FLAG, packed_rgb, 0)
                ok = self._write_chunks(1208 + 12 * slot, data)
            elif theme == 3:
                spd = max(1, min(15, int(speed)))
                data = struct.pack("<IIII", _SLOT_FLAG, packed_rgb, 0, spd)
                ok = self._write_chunks(1244 + 16 * slot, data)
            else:
                theme = 4
                data = struct.pack("<I", _SLOT_FLAG) + struct.pack("<I", packed_rgb) * 24
                ok = self._write_chunks(1292 + 100 * slot, data)
            if not ok:
                return False
            if self._exchange(_build_packet(_CMD_SET_THEME, theme), _CMD_SET_THEME, timeout_ms=350) is None:
                return False
            return self._exchange(_build_packet(_CMD_COMMIT, _COMMIT_SUB), _CMD_COMMIT, timeout_ms=2500) is not None
        finally:
            self._exchange(_build_packet(_CMD_REPORT, 1), _CMD_REPORT, timeout_ms=200)

    def set_hardware_mode(self, mode=4, brightness=4, speed=8, color=(124, 92, 255), rainbow=False) -> bool:
        scale = max(0.0, min(1.0, (brightness - 1) / max(1, self.max_brightness - 1)))
        scaled = (int(color[0] * scale), int(color[1] * scale), int(color[2] * scale))
        with self.lock:
            try:
                theme = 5 if brightness <= 1 else mode
                return self._apply_theme_and_color(theme, scaled, speed=speed)
            except OSError:
                self.disconnect()
                return False

    def push_keys(self) -> bool:
        with self.lock:
            if self.device is None:
                return False
            n = max(1, len(self.keys))
            avg = (
                sum(k.r for k in self.keys) // n,
                sum(k.g for k in self.keys) // n,
                sum(k.b for k in self.keys) // n,
            )
            if avg == self._last_rgb:
                return True
            now = time.monotonic()
            # Avoid wearing controller flash during high-FPS software animations.
            if self._last_rgb is not None and (now - self._last_commit) < 1.5:
                return True
            try:
                theme = 5 if avg == (0, 0, 0) else 4
                ok = self._apply_theme_and_color(theme, avg)
            except OSError:
                self.disconnect()
                return False
            if ok:
                self._last_rgb = avg
                self._last_commit = time.monotonic()
            return ok

    def blackout(self) -> bool:
        with self.lock:
            if self.device is None:
                return False
            try:
                ok = self._apply_theme_and_color(5, (0, 0, 0))
            except OSError:
                self.disconnect()
                return False
            if ok:
                self._last_rgb = (0, 0, 0)
            return ok


def _dongle_pad_awake(path: str) -> bool:
    dev = hid.device()
    try:
        dev.open_path(path.encode())
        dev.set_nonblocking(0)
        dev.write(_build_packet(_CMD_DONGLE_CONN))
        deadline = time.monotonic() + 0.12
        while time.monotonic() < deadline:
            raw = bytes(dev.read(_REPORT_SIZE, 40))
            if not raw:
                continue
            parsed = _parse_reply(raw, _CMD_DONGLE_CONN)
            if parsed is not None:
                return bool(parsed[1] and parsed[1][0] == 1)
    except OSError:
        pass
    finally:
        try:
            dev.close()
        except OSError:
            pass
    return False


def discover_ultimate2():
    targets = (
        (PID_DONGLE, 0xFFA0, "2.4G"),
        (PID_WIRED, 0xFF7A, "USB"),
        (PID_BT, 0xFFA0, "Bluetooth"),
    )
    found = []
    seen = set()
    for pid, page, conn in targets:
        for item in enumerate_hid_devices(vid=VID, pid=pid, usage_page=page, usage=1):
            if item.path in seen or item.out_len < _REPORT_SIZE:
                continue
            seen.add(item.path)
            awake = True if pid != PID_DONGLE else _dongle_pad_awake(item.path)
            detail = f"{conn} · RGB Fire Ring" if awake else f"{conn} · адаптер (включите геймпад)"
            found.append(DeviceCandidate(
                f"8bitdo_u2:{item.path}",
                "8BitDo Ultimate 2",
                detail,
                lambda p=item.path, product_id=pid: Ultimate2Driver(p, product_id),
                connection_key=item.path,
                role="gamepad",
                can_sync=awake,
            ))
    return found
