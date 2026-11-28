"""OpenRGB localhost SDK client for keyboards and mice with direct LED control."""
from __future__ import annotations

import hashlib
import socket
import struct

from drivers.base import BaseKeyboardDriver, DeviceCandidate, KeyDef

_ADDRESS = ("127.0.0.1", 6742)
_HEADER = struct.Struct("<4sIII")
_COUNT, _DATA, _CLIENT_NAME = 0, 1, 50
_UPDATE_LEDS, _CUSTOM_MODE = 1050, 1100
_PROTOCOL = 3
_KEYBOARD = 5
_MOUSE = 6
_GAMEPAD = 10
_VIRTUAL = 13


def _read(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise ConnectionError("OpenRGB closed the socket")
        data.extend(part)
    return data


def _send(sock, device, command, payload=b""):
    sock.sendall(_HEADER.pack(b"ORGB", device, command, len(payload)) + payload)


def _receive(sock, device, command):
    for _ in range(10):
        magic, index, packet, length = _HEADER.unpack(_read(sock, _HEADER.size))
        if magic != b"ORGB" or length > 4_000_000:
            raise ValueError("Invalid OpenRGB packet")
        body = _read(sock, length)
        if index == device and packet == command:
            return body
    raise ValueError("OpenRGB response missing")


class _Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, count):
        end = self.pos + count
        if end > len(self.data):
            raise ValueError("Incomplete controller data")
        value = self.data[self.pos:end]
        self.pos = end
        return value

    def word(self):
        return int.from_bytes(self.take(2), "little")

    def uint(self):
        return int.from_bytes(self.take(4), "little")

    def string(self):
        return self.take(self.word()).rstrip(b"\x00").decode("utf-8", errors="replace")


def _parse_controller(data):
    r = _Reader(data)
    r.uint()
    device_type = r.uint()
    name, vendor, _, _, serial, location = [r.string() for _ in range(6)]
    count = r.word()
    r.uint()  # active mode
    modes = {}
    for _ in range(count):
        mode_name = r.string()
        r.take(44)  # value through direction, eleven uint32 fields
        color_mode = r.uint()
        r.take(r.word() * 4)
        modes.setdefault(mode_name, []).append(color_mode)

    # The SDK's custom-mode command tries Direct, Custom and Static in that order.
    selected = next((mode for name in ("Direct", "Custom", "Static")
                     for mode in modes.get(name, ()) if mode in (1, 2)), None)
    positions = {}
    offset = 0
    for _ in range(r.word()):
        r.string()
        r.take(12)
        count = r.uint()
        matrix = r.take(r.word())
        if len(matrix) >= 8:
            height, width = struct.unpack_from("<II", matrix)
            if height * width == (len(matrix) - 8) // 4 and 0 < width <= 100 and height <= 20:
                for cell, (index,) in enumerate(struct.iter_unpack("<I", matrix[8:])):
                    if index < count:
                        positions[offset + index] = divmod(cell, width)
        offset += count
    names = []
    for _ in range(r.word()):
        names.append(r.string())
        r.uint()
    return device_type, name, (vendor, serial, location), selected in (1, 2), names, positions


def _layout(names, positions):
    columns = max(12, (len(names) + 5) // 6)
    if len(positions) != len(names):
        positions = {i: divmod(i, columns) for i in range(len(names))}
    keys = []
    for index, label in enumerate(names):
        row, col = positions[index]
        name = label.removeprefix("Key: ").strip() or str(index + 1)
        keys.append(KeyDef(name=name, addr=index, row=row, col=col))
    return keys


def _open(timeout):
    sock = socket.create_connection(_ADDRESS, timeout=timeout)
    sock.settimeout(timeout)
    try:
        _send(sock, 0, _CLIENT_NAME, b"LumaKeys\x00")
    except OSError:
        sock.close()
        raise
    return sock


class OpenRGBDriver(BaseKeyboardDriver):
    driver_name = "OpenRGB SDK"
    supports_hardware_modes = False
    supports_rainbow_flag = False

    def __init__(self, index, name, names, positions):
        super().__init__()
        self.index = index
        self.device_name = name
        self.keys = _layout(names, positions)
        self._sock = None

    @property
    def connected(self):
        return self._sock is not None

    def connect(self):
        self.disconnect()
        try:
            self._sock = _open(0.6)
        except OSError:
            return False
        return True

    def disconnect(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def _write(self, command, payload=b""):
        if self._sock is None:
            return False
        try:
            _send(self._sock, self.index, command, payload)
        except OSError:
            self.disconnect()
            return False
        return True

    def enter_per_key_mode(self):
        return self._write(_CUSTOM_MODE)

    def push_keys(self):
        colors = bytes(channel for key in self.keys for channel in (key.r, key.g, key.b, 0))
        return self._write(_UPDATE_LEDS, struct.pack("<IH", 6 + len(colors), len(self.keys)) + colors)


def discover_openrgb_devices():
    found = []
    identities = {}
    try:
        with _open(0.15) as sock:
            _send(sock, 0, _COUNT)
            count, = struct.unpack("<I", _receive(sock, 0, _COUNT))
            for index in range(min(count, 128)):
                _send(sock, index, _DATA, struct.pack("<I", _PROTOCOL))
                try:
                    device_type, name, identity, direct, names, positions = _parse_controller(
                        _receive(sock, index, _DATA))
                except (ValueError, struct.error):
                    continue
                if device_type == _VIRTUAL or not direct or not names:
                    continue
                digest = hashlib.sha256(repr((name, identity)).encode()).hexdigest()[:24]
                ordinal = identities.get(digest, 0)
                identities[digest] = ordinal + 1
                if device_type == _MOUSE:
                    role = "mouse"
                elif device_type == _KEYBOARD:
                    role = "keyboard"
                elif device_type == _GAMEPAD:
                    role = "gamepad"
                else:
                    role = "pc"
                found.append(DeviceCandidate(
                    f"openrgb:{digest}:{ordinal}", f"{name} · OpenRGB", f"{len(names)} LED · OpenRGB SDK",
                    lambda i=index, n=name, keys=names, p=positions: OpenRGBDriver(i, n, keys, p),
                    connection_key=index,
                    role=role,
                ))
    except (OSError, ValueError, struct.error):
        pass
    return found

