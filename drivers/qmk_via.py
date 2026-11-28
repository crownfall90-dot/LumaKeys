"""QMK/VIA keyboards exposing the standard RGB Matrix or RGB Light channel."""
from __future__ import annotations

import colorsys

import hid

from drivers.base import BaseKeyboardDriver, ModeDef
from drivers.win32_hid import enumerate_hid_devices

_USAGE_PAGE = 0xFF60
_USAGE = 0x61
_GET_VERSION, _SET, _GET = 1, 7, 8
_BRIGHTNESS, _EFFECT, _SPEED, _COLOR = 1, 2, 3, 4
_CACHE = {}


def _exchange(device, *command, match=None):
    packet = bytes((0, *command)).ljust(33, b"\x00")
    if device.write(packet) != len(packet):
        raise OSError("VIA write failed")
    reply = bytes(device.read(32, 160))
    expected = bytes(command[:match] if match is not None else command)
    if len(reply) != 32 or not reply.startswith(expected):
        raise OSError("VIA command was not acknowledged")
    return reply


class QMKViaDriver(BaseKeyboardDriver):
    driver_name = "QMK / VIA"
    supports_per_key = False
    supports_rainbow_flag = False

    def __init__(self, path, label, channel, current_mode):
        super().__init__()
        self.path = path
        self.device_name = label
        self.channel = channel
        self.device = None
        # Effect numbers beyond solid depend on the firmware's enabled effects.
        self.hardware_modes = [ModeDef(1, "Сплошной цвет")]
        if current_mode > 1:
            self.hardware_modes.append(ModeDef(current_mode, "Эффект из памяти клавиатуры"))

    @property
    def connected(self):
        return self.device is not None

    def connect(self):
        self.disconnect()
        device = hid.device()
        try:
            device.open_path(self.path.encode())
            _exchange(device, _GET, self.channel, _EFFECT)
        except OSError:
            device.close()
            return False
        self.device = device
        return True

    def disconnect(self):
        if self.device is not None:
            self.device.close()
            self.device = None

    def set_hardware_mode(self, mode=1, brightness=4, speed=3, color=(124, 92, 255), rainbow=False):
        if self.device is None:
            return False
        hue, saturation, value = colorsys.rgb_to_hsv(*(c / 255 for c in color))
        level = round(max(0, min(3, brightness - 1)) * 85 * value)
        try:
            _exchange(self.device, _SET, self.channel, _EFFECT, mode if brightness > 1 else 0, match=3)
            _exchange(self.device, _SET, self.channel, _BRIGHTNESS, level, match=3)
            _exchange(self.device, _SET, self.channel, _SPEED, round((speed - 1) * 51), match=3)
            _exchange(self.device, _SET, self.channel, _COLOR, round(hue * 255), round(saturation * 255), match=3)
            return True
        except OSError:
            self.disconnect()
            return False


def find_qmk_via_devices():
    devices = [item for item in enumerate_hid_devices(usage_page=_USAGE_PAGE, usage=_USAGE)
               if item.in_len == item.out_len == 33]
    paths = {item.path for item in devices}
    for old in _CACHE.keys() - paths:
        del _CACHE[old]
    for item in devices:
        if item.path not in _CACHE:
            device = hid.device()
            try:
                device.open_path(item.path.encode())
                version = _exchange(device, _GET_VERSION)
                if int.from_bytes(version[1:3], "big") < 11:
                    continue
                for channel in (3, 2):
                    try:
                        reply = _exchange(device, _GET, channel, _EFFECT, 255, match=3)
                        if reply[3] != 255:
                            _CACHE[item.path] = channel, reply[3]
                            break
                    except OSError:
                        continue
            except OSError:
                continue
            finally:
                device.close()
        if item.path in _CACHE:
            channel, mode = _CACHE[item.path]
            label = item.product or f"VIA {item.vid:04X}:{item.pid:04X}"
            yield item.path, label, channel, mode
