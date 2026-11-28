"""Restore keyboard lighting from a scheduled task before Windows sign-in."""
from __future__ import annotations

from contextlib import contextmanager
import msvcrt
from pathlib import Path
from threading import Event
import time

from drivers import discover_devices, discover_usb_keyboards
from effects import EffectEngine
from settings import DEFAULT_LIGHT, read_object, rgb
from tray import PowerRequests, TrayIcon


@contextmanager
def _lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _gui_running(folder):
    with _lock(folder / "gui.lock") as idle:
        return not idle


@contextmanager
def desktop_control(config_path):
    folder = config_path.parent
    with _lock(folder / "gui.lock") as gui:
        if not gui:
            raise RuntimeError("LumaKeys is already running in another Windows session.")
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            with _lock(folder / "boot.lock") as ready:
                if ready:
                    break
            time.sleep(0.08)
        yield


def _apply(driver, engine, light):
    kind = light["kind"]
    if light["disabled"]:
        return driver.blackout()
    if kind == "hardware":
        return driver.set_hardware_mode(light["mode"], light["hw_brightness"], light["hw_speed"],
                                        rgb(light["hw_color"]), light["rainbow"])
    if not driver.supports_per_key:
        return False
    if kind == "perkey":
        if not driver.enter_per_key_mode():
            return False
        for key in driver.keys:
            key.set_rgb(*rgb(light["keys"].get(str(key.addr), [0, 0, 0])))
        return driver.push_keys()
    effect = light["effect"]
    if effect == "reactive_ripple" or effect == "ambilight":
        effect = "static"
    engine.configure(effect, light["speed"], light["brightness"], rgb(light["color1"]), rgb(light["color2"]))
    return engine.start()


def restore_before_sign_in(config_path: Path):
    data = read_object(config_path)
    selected = data.get("selected", "")
    saved = data.get("devices", {}).get(selected)
    if not data.get("autostart", True) or not saved:
        return
    discover = discover_usb_keyboards if selected.startswith(("dp_kd87a:", "qmk_via:")) else discover_devices
    light = {**DEFAULT_LIGHT, **saved}
    folder = config_path.parent
    with _lock(folder / "boot.lock") as boot:
        if not boot:
            return
        power = PowerRequests()
        changed = Event()
        window = TrayIcon("LumaKeys", None, lambda: None, [], on_power=power.notify, show_icon=False,
                          on_device_change=changed.set)
        window.start()
        driver = engine = None
        connection_key = None
        paused = stopped = animated = False
        next_scan = 0.0
        initial_deadline = time.monotonic() + 8

        def release():
            nonlocal driver, engine
            if driver is not None:
                engine.stop()
                driver.disconnect()
                driver = engine = None

        def on_power(event):
            nonlocal paused, stopped, next_scan
            if event == "resume":
                paused = False
                next_scan = 0.0
                return
            paused = True
            stopped = event in {"shutdown", "close_app"}
            if driver:
                engine.stop()
                if event != "close_app":
                    driver.blackout()
                release()

        try:
            while not stopped and not _gui_running(folder):
                power.dispatch(on_power)
                now = time.monotonic()
                if changed.is_set():
                    changed.clear()
                    next_scan = min(next_scan, now + .25)
                if driver and (not driver.connected or (animated and not engine.running)):
                    release()
                if not paused and now >= next_scan:
                    retry = .35 if now < initial_deadline else 2
                    next_scan = now + (retry if driver is None else 15)
                    candidate = next((item for item in discover() if item.driver_id == selected), None)
                    if candidate is None:
                        release()
                    elif candidate.driver_factory:
                        if driver is not None and connection_key != candidate.connection_key:
                            release()
                        if driver is None:
                            connection_key = candidate.connection_key
                            driver = candidate.driver_factory()
                            engine = EffectEngine(driver)
                            engine.set_background(True)
                            if driver.connect() and not _gui_running(folder) and _apply(driver, engine, light):
                                animated = engine.running
                            else:
                                release()
                time.sleep(.15)
        finally:
            release()
            window.stop()
