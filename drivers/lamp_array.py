"""Universal HID LampArray driver (USB-IF Usage Page 0x0059 / Windows Dynamic Lighting)."""
from __future__ import annotations

import struct

import hid

from drivers.base import BaseKeyboardDriver, DeviceCandidate, KeyDef
from drivers.win32_hid import enumerate_hid_devices

_LAMP_ARRAY_PAGE = 0x0059
_LAMP_ARRAY_USAGE = 0x0001

_REPORT_ATTRIBUTES = 0x01
_REPORT_MULTI_UPDATE = 0x03
_REPORT_RANGE_UPDATE = 0x04
_REPORT_AUTONOMOUS = 0x05

_FLAG_UPDATE_COMPLETE = 0x01


def build_lamp_range_packet(start: int, end: int, r: int, g: int, b: int, intensity: int = 255, complete: bool = True) -> bytes:
    """Build a HID LampRangeUpdateReport (Report ID 0x04)."""
    flags = _FLAG_UPDATE_COMPLETE if complete else 0
    return struct.pack(
        "<BBHHBBBB",
        _REPORT_RANGE_UPDATE,
        flags,
        start,
        end,
        max(0, min(255, r)),
        max(0, min(255, g)),
        max(0, min(255, b)),
        max(0, min(255, intensity)),
    )


def build_lamp_multi_packet(items: list[tuple[int, int, int, int]], complete: bool = True) -> bytes:
    """Build a HID LampMultiUpdateReport (Report ID 0x03) for up to 8 lamps."""
    batch = items[:8]
    count = len(batch)
    flags = _FLAG_UPDATE_COMPLETE if complete else 0
    ids = [lamp_id for lamp_id, _, _, _ in batch] + [0] * (8 - count)
    colors = b"".join(
        struct.pack("<BBBB", max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), 255)
        for _, r, g, b in batch
    ) + b"\x00\x00\x00\x00" * (8 - count)
    return struct.pack("<BBB8H", _REPORT_MULTI_UPDATE, count, flags, *ids) + colors


class LampArrayDriver(BaseKeyboardDriver):
    driver_name = "HID LampArray"
    supports_hardware_modes = False
    supports_rainbow_flag = False

    def __init__(self, path: str, name: str, lamp_count: int = 1, kind: int = 1):
        super().__init__()
        self.path = path
        self.device_name = name
        self.lamp_count = max(1, min(512, lamp_count))
        self.kind = kind
        cols = max(1, min(16, self.lamp_count))
        self.keys = [
            KeyDef(f"LED {i + 1}", i, i // cols, float(i % cols))
            for i in range(self.lamp_count)
        ]
        self.device = None

    @property
    def connected(self) -> bool:
        return self.device is not None

    def connect(self) -> bool:
        self.disconnect()
        dev = hid.device()
        try:
            dev.open_path(self.path.encode())
            dev.set_nonblocking(1)
            self.device = dev
            try:
                dev.send_feature_report(bytes([_REPORT_AUTONOMOUS, 0x00]))
            except OSError:
                pass
        except OSError:
            try:
                dev.close()
            except OSError:
                pass
            self.device = None
            return False
        return True

    def disconnect(self) -> None:
        if self.device is not None:
            try:
                self.device.send_feature_report(bytes([_REPORT_AUTONOMOUS, 0x01]))
            except OSError:
                pass
            try:
                self.device.close()
            except OSError:
                pass
            self.device = None

    def enter_per_key_mode(self) -> bool:
        if self.device is None:
            return False
        try:
            self.device.send_feature_report(bytes([_REPORT_AUTONOMOUS, 0x00]))
        except OSError:
            pass
        return True

    def _send_report(self, payload: bytes) -> bool:
        if self.device is None:
            return False
        try:
            self.device.send_feature_report(payload)
            return True
        except OSError:
            try:
                self.device.write(payload)
                return True
            except OSError:
                self.disconnect()
                return False

    def push_keys(self) -> bool:
        if self.device is None or not self.keys:
            return False
        first = (self.keys[0].r, self.keys[0].g, self.keys[0].b)
        if all((k.r, k.g, k.b) == first for k in self.keys):
            pkt = build_lamp_range_packet(0, len(self.keys) - 1, *first, complete=True)
            return self._send_report(pkt)
        total = len(self.keys)
        for offset in range(0, total, 8):
            chunk = [(k.addr, k.r, k.g, k.b) for k in self.keys[offset:offset + 8]]
            is_last = offset + 8 >= total
            if not self._send_report(build_lamp_multi_packet(chunk, complete=is_last)):
                return False
        return True


def _probe_lamp_array(path: str) -> tuple[int, int]:
    dev = hid.device()
    try:
        dev.open_path(path.encode())
        raw = bytes(dev.get_feature_report(_REPORT_ATTRIBUTES, 32))
        if len(raw) >= 3:
            count = struct.unpack_from("<H", raw, 1)[0]
            kind = struct.unpack_from("<I", raw, 15)[0] if len(raw) >= 19 else 1
            return max(1, count), kind
    except OSError:
        pass
    finally:
        try:
            dev.close()
        except OSError:
            pass
    return 0, 1


def _role_from_kind(kind: int) -> str:
    # HID LampArrayKind: 1=Keyboard, 2=Mouse, 3=GameController, 4=Peripheral, 5=Scene, 6=Notification, 7=Chassis
    if kind == 1:
        return "keyboard"
    if kind == 2:
        return "mouse"
    if kind == 3:
        return "gamepad"
    return "pc"


def discover_lamp_array():
    found = []
    seen = set()
    for item in enumerate_hid_devices(usage_page=_LAMP_ARRAY_PAGE, usage=_LAMP_ARRAY_USAGE):
        if item.path in seen:
            continue
        seen.add(item.path)
        count, kind = _probe_lamp_array(item.path)
        if count <= 0:
            continue
        name = item.product.strip() or f"LampArray ({item.vid:04X}:{item.pid:04X})"
        found.append(DeviceCandidate(
            f"lamparray:{item.vid:04x}:{item.pid:04x}:{item.path}",
            f"{name} · Dynamic Lighting",
            f"{count} LED · Windows HID LampArray",
            lambda p=item.path, n=name, c=count, k=kind: LampArrayDriver(p, n, c, k),
            connection_key=item.path,
            role=_role_from_kind(kind),
        ))
    return found
