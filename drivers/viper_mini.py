"""USB HID lighting and sensitivity for the wired Razer Viper Mini (1532:008A)."""
from functools import reduce
from operator import xor
from threading import Lock
import time

import hid

from drivers.base import BaseKeyboardDriver, DeviceCandidate, KeyDef
from drivers.win32_hid import enumerate_hid_devices

VID = 0x1532
PID = 0x008A
_REPORT_SIZE = 91


def _report(transaction, category, command, size, payload=b""):
    # Windows HID includes a leading zero report ID before the Razer payload.
    frame = bytearray(_REPORT_SIZE)
    frame[2] = transaction
    frame[6:9] = bytes((size, category, command))
    frame[9:9+len(payload)] = payload
    frame[89] = reduce(xor, frame[3:89], 0)
    return frame


class ViperMiniDriver(BaseKeyboardDriver):
    driver_name = "Razer USB HID"
    device_name = "Razer Viper Mini"
    supports_hardware_modes = False
    supports_rainbow_flag = False
    dpi_presets = (400, 800, 1200, 1600, 2400, 3200, 6400, 8500)

    def __init__(self, path):
        super().__init__()
        self.keys = [KeyDef("Подсветка", 0, 3, 1.25)]
        self.path = path
        self.device = None
        self.lock = Lock()
        self.last_color = None

    @property
    def connected(self):
        return self.device is not None

    def connect(self):
        self.disconnect()
        device = hid.device()
        try:
            device.open_path(self.path.encode())
        except OSError:
            device.close()
            return False
        self.device = device
        return True

    def disconnect(self):
        if self.device is not None:
            self.device.close()
            self.device = None
        self.last_color = None

    def _send(self, frame):
        if self.device is None or self.device.send_feature_report(frame) != len(frame):
            raise OSError("Razer feature report failed")

    def _exchange(self, frame):
        self._send(frame)
        time.sleep(.012)
        result = bytes(self.device.get_feature_report(0, _REPORT_SIZE))
        if len(result) != _REPORT_SIZE or result[1] != 2 or result[7:9] != frame[7:9]:
            raise OSError("Razer command was not acknowledged")
        return result

    def enter_per_key_mode(self):
        with self.lock:
            try:
                self._exchange(_report(0x3F, 0x0F, 0x02, 12, b"\x00\x00\x08"))
            except OSError:
                self.disconnect()
                return False
            self.last_color = None
            return True

    def push_keys(self):
        with self.lock:
            led = self.keys[0]
            color = bytes((led.r, led.g, led.b))
            if self.device is None:
                return False
            if color == self.last_color:
                return True
            try:
                self._send(_report(0x3F, 0x0F, 0x03, 0x47, bytes(5) + color))
            except OSError:
                self.disconnect()
                return False
            self.last_color = color
            return True

    def get_dpi(self):
        with self.lock:
            try:
                result = self._exchange(_report(0xFF, 0x04, 0x85, 7))
            except OSError:
                return None
            return int.from_bytes(result[10:12], "big")

    def set_dpi(self, value):
        if not 100 <= value <= 8500:
            return False
        pair = value.to_bytes(2, "big") * 2
        with self.lock:
            try:
                self._exchange(_report(0xFF, 0x04, 0x05, 7, b"\x01" + pair + bytes(2)))
            except OSError:
                return False
            return True


def discover_viper_mini():
    return [
        DeviceCandidate(f"viper_mini:{item.path}", "Razer Viper Mini", "USB · подсветка и DPI",
                        lambda path=item.path: ViperMiniDriver(path),
                        connection_key=item.path, role="mouse")
        for item in enumerate_hid_devices(vid=VID, pid=PID, usage_page=1, usage=2)
        if item.feat_len == _REPORT_SIZE
    ]
