"""USB/2.4G HID RGB lighting driver for 8BitDo Ultimate 2 controllers."""
from __future__ import annotations

import struct
from threading import Event, Lock, Thread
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
_CMD_GET_THEME = 0x41
_COMMIT_SUB = 0x123
_QUERY_PAD = b"\x81\x04\x21\x01\x00\x00\x06"
_ANSWER_PAD = b"\x02\x04\x04\x00\x21\x01"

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


def _build_packet(cmd: int, sub: int = 0, data: bytes = b"", total: int = 0, offset: int = 0, length: int | None = None, with_crc: bool = True) -> bytes:
    length = len(data) if length is None else length
    padded = data.ljust(length, b"\x00")
    crc = _crc16(padded) if with_crc else 0
    header = struct.pack("<HHHHII", cmd, sub, length, crc, total, offset)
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
        self._slot = 0
        self._last_rgb = None
        self._pending_pair = None
        self._worker_wake = Event()
        self._worker_stop = Event()
        self._worker_thread: Thread | None = None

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
                self.device.write(_QUERY_PAD.ljust(_REPORT_SIZE, b"\x00"))
                deadline = time.monotonic() + 0.25
                pad_online = False
                while time.monotonic() < deadline:
                    raw = bytes(self.device.read(_REPORT_SIZE, 50))
                    if raw and len(raw) >= 6 and raw[:6] == _ANSWER_PAD:
                        pad_online = True
                        break
                    time.sleep(0.01)
                if not pad_online:
                    self.disconnect()
                    return False
            self._ensure_slot0()
            self._slot = 0
            self._worker_stop.clear()
            self._worker_wake.clear()
            self._worker_thread = Thread(target=self._push_worker, daemon=True)
            self._worker_thread.start()
        except OSError:
            dev.close()
            self.device = None
            return False
        return True

    def disconnect(self) -> None:
        self._worker_stop.set()
        self._worker_wake.set()
        if self._worker_thread is not None:
            self._worker_thread.join(timeout=0.5)
            self._worker_thread = None
        if self.device is not None:
            try:
                self.device.close()
            except OSError:
                pass
            self.device = None
        self._last_rgb = None
        self._pending_pair = None

    def _ensure_slot0(self) -> None:
        res = self._exchange(_build_packet(_CMD_READ, 0, total=_CFG_SIZE, offset=0, length=44), _CMD_READ, timeout_ms=300)
        if not res or len(res[1]) < 20:
            return
        slot_flag = struct.unpack_from("<I", res[1], 0)[0]
        cur_slot = struct.unpack_from("<H", res[1], 18)[0]
        if slot_flag != _SLOT_FLAG or cur_slot != 0:
            hdr = bytearray(res[1])
            struct.pack_into("<I", hdr, 0, _SLOT_FLAG)
            struct.pack_into("<H", hdr, 18, 0)
            self._exchange(_build_packet(_CMD_REPORT, 0, with_crc=False), _CMD_REPORT, timeout_ms=200)
            try:
                self._exchange(_build_packet(_CMD_WRITE, 0, data=bytes(hdr), total=_CFG_SIZE, offset=0), _CMD_WRITE, timeout_ms=350)
                self._exchange(_build_packet(_CMD_COMMIT, _COMMIT_SUB, with_crc=False), _CMD_COMMIT, timeout_ms=2500)
            finally:
                self._exchange(_build_packet(_CMD_REPORT, 1, with_crc=False), _CMD_REPORT, timeout_ms=200)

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
        slot = self._slot
        packed_rgb = (color[0] << 16) | (color[1] << 8) | color[2]
        self._exchange(_build_packet(_CMD_REPORT, 0, with_crc=False), _CMD_REPORT, timeout_ms=200)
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
            return self._exchange(_build_packet(_CMD_COMMIT, _COMMIT_SUB, with_crc=False), _CMD_COMMIT, timeout_ms=2500) is not None
        finally:
            self._exchange(_build_packet(_CMD_REPORT, 1, with_crc=False), _CMD_REPORT, timeout_ms=200)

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

    def _write_ram_rings(self, left: tuple[int, int, int], right: tuple[int, int, int]) -> bool:
        if self.device is None:
            return False
        if left == (0, 0, 0) and right == (0, 0, 0):
            return self._exchange(_build_packet(_CMD_SET_THEME, 5), _CMD_SET_THEME, timeout_ms=200) is not None
        left_px = struct.pack("<I", (left[0] << 16) | (left[1] << 8) | left[2]) * 12
        right_px = struct.pack("<I", (right[0] << 16) | (right[1] << 8) | right[2]) * 12
        data = struct.pack("<I", _SLOT_FLAG) + left_px + right_px
        self._exchange(_build_packet(_CMD_REPORT, 0, with_crc=False), _CMD_REPORT, timeout_ms=100)
        try:
            if not self._write_chunks(1292 + 100 * self._slot, data):
                return False
            return self._exchange(_build_packet(_CMD_SET_THEME, 4), _CMD_SET_THEME, timeout_ms=200) is not None
        finally:
            self._exchange(_build_packet(_CMD_REPORT, 1, with_crc=False), _CMD_REPORT, timeout_ms=100)

    def _push_worker(self) -> None:
        while not self._worker_stop.is_set():
            self._worker_wake.wait()
            self._worker_wake.clear()
            if self._worker_stop.is_set():
                break
            pair = self._pending_pair
            if pair is None or pair == self._last_rgb:
                continue
            with self.lock:
                if self.device is None:
                    continue
                try:
                    ok = self._write_ram_rings(pair[0], pair[1])
                except OSError:
                    self.device = None
                    continue
                if ok:
                    self._last_rgb = pair

    def push_keys(self) -> bool:
        if self.device is None:
            return False
        left = (self.keys[0].r, self.keys[0].g, self.keys[0].b)
        right = (self.keys[1].r, self.keys[1].g, self.keys[1].b) if len(self.keys) > 1 else left
        self._pending_pair = (left, right)
        self._worker_wake.set()
        return True

    def blackout(self) -> bool:
        self._pending_pair = None
        with self.lock:
            if self.device is None:
                return False
            try:
                ok = self._apply_theme_and_color(5, (0, 0, 0))
            except OSError:
                self.disconnect()
                return False
            if ok:
                self._last_rgb = ((0, 0, 0), (0, 0, 0))
            return ok


def _dongle_pad_awake(path: str) -> bool:
    dev = hid.device()
    try:
        dev.open_path(path.encode())
        dev.set_nonblocking(0)
        dev.write(_QUERY_PAD.ljust(_REPORT_SIZE, b"\x00"))
        deadline = time.monotonic() + 0.15
        while time.monotonic() < deadline:
            raw = bytes(dev.read(_REPORT_SIZE, 50))
            if raw and len(raw) >= 6 and raw[:6] == _ANSWER_PAD:
                return True
            time.sleep(0.01)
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
                available=awake,
            ))
            if pid == PID_DONGLE:
                found.append(DeviceCandidate(
                    f"8bitdo_receiver:{item.path}",
                    "8BitDo · USB-приёмник",
                    "USB · док-станция / адаптер 2.4G",
                    None,
                    connection_key=item.path,
                    role="receiver",
                    can_sync=False,
                ))
    return found
