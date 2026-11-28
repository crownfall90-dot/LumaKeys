"""Send one animation frame to a keyboard and a mouse using their own drivers."""
from dataclasses import replace
from hashlib import sha256

from drivers.base import BaseKeyboardDriver, DeviceCandidate


class DeskDriver(BaseKeyboardDriver):
    driver_name = "Синхронизация"
    supports_hardware_modes = False
    supports_rainbow_flag = False

    def __init__(self, keyboard, mouse):
        super().__init__()
        self.keyboard = keyboard
        self.mouse = mouse
        self.device_name = f"{keyboard.device_name} + {mouse.device_name}"
        self.keyboard_keys = [replace(key, addr=i) for i, key in enumerate(keyboard.keys)]
        right = max(key.col + key.width for key in self.keyboard_keys)
        self.mouse_keys = [
            replace(key, addr=len(self.keyboard_keys)+i, col=right+3+key.col)
            for i, key in enumerate(mouse.keys)
        ]
        self.keys = self.keyboard_keys + self.mouse_keys
        self.parts = ((keyboard, self.keyboard_keys), (mouse, self.mouse_keys))

    @property
    def connected(self):
        return self.keyboard.connected and self.mouse.connected

    def connect(self):
        if self.keyboard.connect() and self.mouse.connect():
            return True
        self.disconnect()
        return False

    def disconnect(self):
        for driver, _ in self.parts:
            driver.disconnect()

    def enter_per_key_mode(self):
        return all([driver.enter_per_key_mode() for driver, _ in self.parts])

    def push_keys(self):
        results = []
        for driver, leds in self.parts:
            for zone, led in zip(driver.keys, leds):
                zone.set_rgb(led.r, led.g, led.b)
            results.append(driver.push_keys())
        return all(results)

    def blackout(self):
        return all([driver.blackout() for driver, _ in self.parts])


def desk_candidate(keyboard, mouse):
    digest = sha256(f"{keyboard.driver_id}\n{mouse.driver_id}".encode()).hexdigest()[:24]
    return DeviceCandidate(
        f"desk:{digest}", f"{keyboard.display_name} + {mouse.display_name}",
        "Один профиль для клавиатуры и мыши",
        lambda: DeskDriver(keyboard.driver_factory(), mouse.driver_factory()),
        connection_key=(keyboard.connection_key, mouse.connection_key),
        role="desk",
    )
