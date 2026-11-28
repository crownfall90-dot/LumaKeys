"""Discover keyboards backed by the supported lighting protocols."""
from drivers.base import DeviceCandidate
from drivers.dark_project_kd87a import DarkProjectKD87ADriver, PID, TARGET_USAGE, TARGET_USAGE_PAGE, VID
from drivers.openrgb_client import discover_openrgb_keyboards
from drivers.qmk_via import QMKViaDriver, find_qmk_via_devices
from drivers.win32_hid import enumerate_hid_devices


def discover_usb_keyboards():
    candidates = [
        DeviceCandidate(f"dp_kd87a:{item.path}", "Dark Project KD87A", "Прямое подключение USB",
                        lambda path=item.path: DarkProjectKD87ADriver(path))
        for item in enumerate_hid_devices(vid=VID, pid=PID, usage_page=TARGET_USAGE_PAGE, usage=TARGET_USAGE)
    ]
    candidates.extend(
        DeviceCandidate(f"qmk_via:{path}", f"{label} · VIA", "QMK RGB Matrix / RGB Light",
                        lambda p=path, n=label, c=channel, m=current: QMKViaDriver(p, n, c, m))
        for path, label, channel, current in find_qmk_via_devices()
    )
    return candidates


def discover_keyboards():
    return discover_usb_keyboards() + discover_openrgb_keyboards()
