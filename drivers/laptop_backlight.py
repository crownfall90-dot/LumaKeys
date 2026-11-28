"""WMI brightness-modulation driver for single-color (white) laptop keyboard backlights."""
from __future__ import annotations

import subprocess
from functools import lru_cache
from threading import Event, Thread
import time

from drivers.base import BaseKeyboardDriver, DeviceCandidate, KeyDef

_NO_WINDOW = 0x08000000


def rgb_to_level(r: int, g: int, b: int, max_level: int = 3) -> int:
    """Convert RGB color to discrete backlight brightness level 0..max_level."""
    lum = (0.299 * max(0, min(255, r)) + 0.587 * max(0, min(255, g)) + 0.114 * max(0, min(255, b))) / 255.0
    if lum <= 0.04:
        return 0
    return max(1, min(max_level, round(lum * max_level)))


def _run_ps(script: str, timeout: float = 1.5) -> str:
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_NO_WINDOW,
        )
        return res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


@lru_cache(maxsize=1)
def _detect_laptop_backend() -> tuple[str, int] | None:
    """Detect supported laptop keyboard backlight WMI interface."""
    probe = (
        "$cls = Get-CimClass -Namespace root/wmi -ErrorAction SilentlyContinue | "
        "Select-Object -ExpandProperty CimClassName; "
        "if ($cls -contains 'AsusAtkWmi_WMNB') { 'asus:3' } "
        "elseif ($cls -contains 'LENOVO_GAMEZONE_DATA') { 'lenovo:2' }"
    )
    out = _run_ps(probe, timeout=2.0)
    if ":" in out:
        vendor, levels = out.splitlines()[0].split(":", 1)
        try:
            return vendor.strip(), int(levels.strip())
        except ValueError:
            pass
    return None


def _apply_wmi_level(vendor: str, level: int) -> bool:
    if vendor == "asus":
        cmd = (
            f"$o = Get-WmiObject -Namespace root/wmi -Class AsusAtkWmi_WMNB -ErrorAction SilentlyContinue; "
            f"if ($o) {{ $o.DEVS(0x00050021, {int(level)}) | Out-Null; 'ok' }}"
        )
        return _run_ps(cmd, timeout=1.0) == "ok"
    if vendor == "lenovo":
        cmd = (
            f"$o = Get-WmiObject -Namespace root/wmi -Class LENOVO_GAMEZONE_DATA -ErrorAction SilentlyContinue; "
            f"if ($o) {{ $o.SetKeyboardLightStatus({int(level)}) | Out-Null; 'ok' }}"
        )
        return _run_ps(cmd, timeout=1.0) == "ok"
    return False


class LaptopBacklightDriver(BaseKeyboardDriver):
    driver_name = "Laptop WMI"
    supports_hardware_modes = False
    supports_rainbow_flag = False

    def __init__(self, vendor: str, max_level: int = 3):
        super().__init__()
        self.vendor = vendor
        self.max_level = max(1, max_level)
        self.device_name = f"Клавиатура ноутбука ({vendor.upper()})"
        self.keys = [KeyDef("Подсветка", 0, 2, 1.0, 4.0)]
        self._connected = False
        self._pending_level: int | None = None
        self._last_level: int | None = None
        self._wake = Event()
        self._stop = Event()
        self._thread: Thread | None = None

    @property
    def connected(self) -> bool:
        return self._connected

    def connect(self) -> bool:
        self.disconnect()
        self._connected = True
        self._last_level = None
        self._pending_level = None
        self._stop.clear()
        self._wake.clear()
        self._thread = Thread(target=self._worker, daemon=True)
        self._thread.start()
        return True

    def disconnect(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
        self._connected = False
        self._last_level = None
        self._pending_level = None

    def _worker(self) -> None:
        next_write = 0.0
        while not self._stop.is_set():
            self._wake.wait()
            self._wake.clear()
            if self._stop.wait(max(0.0, next_write - time.monotonic())):
                break
            lvl = self._pending_level
            if lvl is None or lvl == self._last_level:
                continue
            if _apply_wmi_level(self.vendor, lvl):
                self._last_level = lvl
            next_write = time.monotonic() + 0.33

    def push_keys(self) -> bool:
        if not self._connected or not self.keys:
            return False
        avg_r = sum(k.r for k in self.keys) / len(self.keys)
        avg_g = sum(k.g for k in self.keys) / len(self.keys)
        avg_b = sum(k.b for k in self.keys) / len(self.keys)
        level = rgb_to_level(int(avg_r), int(avg_g), int(avg_b), self.max_level)
        if level != self._pending_level:
            self._pending_level = level
            self._wake.set()
        return True


def discover_laptop_backlight():
    detected = _detect_laptop_backend()
    if not detected:
        return []
    vendor, max_level = detected
    return [DeviceCandidate(
        f"laptop_wmi:{vendor}",
        f"Клавиатура ноутбука ({vendor.upper()})",
        "Монохромная подсветка · эффекты яркости",
        lambda v=vendor, m=max_level: LaptopBacklightDriver(v, m),
        connection_key=f"wmi:{vendor}",
        role="keyboard",
    )]
