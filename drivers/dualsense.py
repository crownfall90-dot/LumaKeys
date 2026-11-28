"""USB and Bluetooth HID RGB lightbar driver for Sony DualSense and DualShock 4."""
from __future__ import annotations

import struct
import zlib

import hid

from drivers.base import BaseKeyboardDriver, DeviceCandidate, KeyDef
from drivers.win32_hid import enumerate_hid_devices

SONY_VID = 0x054C
DUALSENSE_PIDS = {0x0CE6: "Sony DualSense", 0x0DF2: "Sony DualSense Edge"}
DUALSHOCK4_PIDS = {0x05C4: "Sony DualShock 4", 0x09CC: "Sony DualShock 4 v2"}


def build_dualsense_report(r: int, g: int, b: int, bluetooth: bool = False) -> bytes:
    """Build HID output report for DualSense lightbar (USB or Bluetooth)."""
    r, g, b = max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))
    if bluetooth:
        buf = bytearray(78)
        buf[0] = 0x31
        buf[1] = 0x02
        buf[3] = 0x04  # valid_flag1: lightbar control
        buf[45] = 0x02
        buf[46] = r
        buf[47] = g
        buf[48] = b
        crc = zlib.crc32(b"\xa2" + bytes(buf[:74])) & 0xFFFFFFFF
        struct.pack_into("<I", buf, 74, crc)
        return bytes(buf)
    buf = bytearray(48)
    buf[0] = 0x02
    buf[2] = 0x04  # valid_flag1: lightbar control
    buf[44] = 0x02
    buf[45] = r
    buf[46] = g
    buf[47] = b
    return bytes(buf)


def build_dualshock4_report(r: int, g: int, b: int, bluetooth: bool = False) -> bytes:
    """Build HID output report for DualShock 4 lightbar (USB or Bluetooth)."""
    r, g, b = max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))
    if bluetooth:
        buf = bytearray(78)
        buf[0] = 0x11
        buf[1] = 0xC0
        buf[3] = 0x07
        buf[8] = r
        buf[9] = g
        buf[10] = b
        crc = zlib.crc32(b"\xa2" + bytes(buf[:74])) & 0xFFFFFFFF
        struct.pack_into("<I", buf, 74, crc)
        return bytes(buf)
    buf = bytearray(32)
    buf[0] = 0x05
    buf[1] = 0x07
    buf[6] = r
    buf[7] = g
    buf[8] = b
    return bytes(buf)


class SonyGamepadDriver(BaseKeyboardDriver):
    driver_name = "Sony HID"
    supports_hardware_modes = False
    supports_rainbow_flag = False

    def __init__(self, path: str, name: str, is_dualsense: bool = True, bluetooth: bool = False):
        super().__init__()
        self.path = path
        self.device_name = name
        self.is_dualsense = is_dualsense
        self.bluetooth = bluetooth
        self.keys = [KeyDef("Световая панель", 0, 2, 1.0, 2.0)]
        self.device = None
        self._last_rgb: tuple[int, int, int] | None = None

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
            self._last_rgb = None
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
                self.device.close()
            except OSError:
                pass
            self.device = None
        self._last_rgb = None

    def push_keys(self) -> bool:
        if self.device is None or not self.keys:
            return False
        rgb = (self.keys[0].r, self.keys[0].g, self.keys[0].b)
        if rgb == self._last_rgb:
            return True
        if self.is_dualsense:
            pkt = build_dualsense_report(*rgb, bluetooth=self.bluetooth)
        else:
            pkt = build_dualshock4_report(*rgb, bluetooth=self.bluetooth)
        try:
            self.device.write(pkt)
            self._last_rgb = rgb
            return True
        except OSError:
            self.disconnect()
            return False


def discover_sony_gamepads():
    found = []
    seen = set()
    all_pids = {**DUALSENSE_PIDS, **DUALSHOCK4_PIDS}
    for pid, name in all_pids.items():
        is_ds = pid in DUALSENSE_PIDS
        for item in enumerate_hid_devices(vid=SONY_VID, pid=pid, usage_page=1, usage=5):
            if item.path in seen or item.out_len < 32:
                continue
            seen.add(item.path)
            is_bt = item.out_len >= 78 or "bthenum" in item.path.lower()
            conn = "Bluetooth" if is_bt else "USB"
            found.append(DeviceCandidate(
                f"sony:{pid:04x}:{item.path}",
                name,
                f"{conn} · Lightbar RGB",
                lambda p=item.path, n=name, ds=is_ds, bt=is_bt: SonyGamepadDriver(p, n, ds, bt),
                connection_key=item.path,
                role="gamepad",
            ))
    return found
