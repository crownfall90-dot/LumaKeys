"""
Базовые классы и структуры данных для универсальных драйверов клавиатур.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Tuple

RGB = Tuple[int, int, int]


@dataclass
class KeyDef:
    name: str
    addr: int          # Индекс клавиши/LED (для протокола драйвера)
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


@dataclass
class ModeDef:
    mode_id: int
    name: str
    badge: str = ""


@dataclass
class DeviceCandidate:
    driver_id: str
    display_name: str
    detail: str
    driver_factory: Callable[[], BaseKeyboardDriver] | None
    connection_key: int | str | tuple = 0
    role: str = "keyboard"
    can_sync: bool = True
    available: bool = True


class BaseKeyboardDriver:
    """Единый интерфейс управления подсветкой для любой клавиатуры."""

    driver_name: str = "Generic"
    device_name: str = "Keyboard"
    supports_hardware_modes: bool = True
    supports_per_key: bool = True
    supports_rainbow_flag: bool = True
    max_brightness: int = 4
    max_speed: int = 6

    def __init__(self) -> None:
        self.keys: List[KeyDef] = []
        self.hardware_modes: List[ModeDef] = []
        self.brightness_labels: List[Tuple[int, str]] = [
            (1, "Выкл"),
            (2, "Низкая"),
            (3, "Средняя"),
            (4, "Высокая"),
        ]

    @property
    def connected(self) -> bool:
        return False

    def connect(self) -> bool:
        raise NotImplementedError

    def disconnect(self) -> None:
        raise NotImplementedError

    def set_hardware_mode(
        self,
        mode: int = 1,
        brightness: int = 4,
        speed: int = 3,
        color: RGB = (124, 92, 255),
        rainbow: bool = False,
    ) -> bool:
        raise NotImplementedError

    def enter_per_key_mode(self) -> bool:
        """Переключает клавиатуру в режим программного/по-клавишного управления."""
        return True

    def push_keys(self) -> bool:
        """Отправляет текущие цвета self.keys на устройство."""
        return False

    def fill_all(self, r: int, g: int, b: int) -> None:
        for k in self.keys:
            k.set_rgb(r, g, b)

    def blackout(self) -> bool:
        if not self.connected:
            return False
        if self.supports_hardware_modes:
            return self.set_hardware_mode(mode=1, brightness=1, color=(0, 0, 0))
        if not self.supports_per_key or not self.enter_per_key_mode():
            return False
        self.fill_all(0, 0, 0)
        return self.push_keys()
