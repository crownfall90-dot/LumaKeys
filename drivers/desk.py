"""Send one animation frame to multiple peripherals using their own drivers."""
from dataclasses import replace
from hashlib import sha256

from drivers.base import BaseKeyboardDriver, DeviceCandidate


class DeskDriver(BaseKeyboardDriver):
    driver_name = "Синхронизация"
    supports_hardware_modes = False
    supports_rainbow_flag = False

    def __init__(self, keyboard_or_drivers, mouse=None, roles=None):
        super().__init__()
        if mouse is not None:
            drivers = [keyboard_or_drivers, mouse]
            roles = roles or ("keyboard", "mouse")
        else:
            drivers = list(keyboard_or_drivers)
            roles = roles or tuple("keyboard" if i == 0 else "pc" for i in range(len(drivers)))

        self.drivers = drivers
        self.device_name = " + ".join(d.device_name for d in drivers)
        self.keyboard_keys = []
        self.mouse_keys = []
        self.gamepad_keys = []
        self.extra_keys = []
        self.mouse = next((d for d in drivers if hasattr(d, "get_dpi")), None)

        parts = []
        keys = []
        col_offset = 0.0
        for driver, role in zip(drivers, roles):
            shifted = [
                replace(key, addr=len(keys) + i, col=col_offset + key.col)
                for i, key in enumerate(driver.keys)
            ]
            keys.extend(shifted)
            parts.append((driver, shifted))
            if role == "keyboard" and not self.keyboard_keys:
                self.keyboard_keys = shifted
            elif role == "mouse" and not self.mouse_keys:
                self.mouse_keys = shifted
            elif role == "gamepad" and not self.gamepad_keys:
                self.gamepad_keys = shifted
            else:
                self.extra_keys.extend(shifted)
            width = max((key.col + key.width for key in driver.keys), default=1.0)
            col_offset += width + 3.0

        self.keys = keys
        self.parts = tuple(parts)

    @property
    def connected(self):
        return any(driver.connected for driver in self.drivers)

    def connect(self):
        any_ok = False
        for driver in self.drivers:
            if driver.connect():
                any_ok = True
        return any_ok

    def disconnect(self):
        for driver in self.drivers:
            driver.disconnect()

    def enter_per_key_mode(self):
        active = [driver for driver in self.drivers if driver.connected]
        return bool(active) and all([driver.enter_per_key_mode() for driver in active])

    def push_keys(self):
        results = []
        for driver, leds in self.parts:
            if not driver.connected:
                continue
            for zone, led in zip(driver.keys, leds):
                zone.set_rgb(led.r, led.g, led.b)
            results.append(driver.push_keys())
        return bool(results) and all(results)

    def blackout(self):
        active = [driver for driver in self.drivers if driver.connected]
        return bool(active) and all([driver.blackout() for driver in active])


def desk_candidate(keyboard, mouse):
    digest = sha256(f"{keyboard.driver_id}\n{mouse.driver_id}".encode()).hexdigest()[:24]
    return DeviceCandidate(
        f"desk:{digest}", f"{keyboard.display_name} + {mouse.display_name}",
        "Один профиль для клавиатуры и мыши",
        lambda: DeskDriver(keyboard.driver_factory(), mouse.driver_factory()),
        connection_key=(keyboard.connection_key, mouse.connection_key),
        role="desk",
    )


def sync_all_candidate(devices, shared=False):
    joined_ids = "\n".join(item.driver_id for item in devices)
    digest = sha256(joined_ids.encode()).hexdigest()[:24]
    roles = tuple(item.role for item in devices)
    return DeviceCandidate(
        "desk:shared" if shared else f"desk:all:{digest}",
        f"Все устройства ({len(devices)}) · Синхронизация",
        "Общий эффект и палитра для клавиатуры, мыши и ПК",
        lambda devs=devices, r=roles: _group_driver(devs, r),
        connection_key=(tuple((item.driver_id, item.connection_key) for item in devices) if shared else
                        tuple(item.connection_key for item in devices)),
        role="sync",
    )


def _group_driver(devices, roles):
    driver = DeskDriver([item.driver_factory() for item in devices], roles=roles)
    driver.preview_parts = {item.driver_id: leds for item, (_, leds) in zip(devices, driver.parts)}
    return driver
