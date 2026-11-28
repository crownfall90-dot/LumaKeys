"""Discover peripherals and the combinations that support a shared LED frame."""
from drivers.base import DeviceCandidate
from drivers.dark_project_kd87a import DarkProjectKD87ADriver, PID, TARGET_USAGE, TARGET_USAGE_PAGE, VID
from drivers.desk import desk_candidate, sync_all_candidate
from drivers.openrgb_client import discover_openrgb_devices
from drivers.qmk_via import QMKViaDriver, find_qmk_via_devices
from drivers.ultimate2 import discover_ultimate2
from drivers.viper_mini import discover_viper_mini
from drivers.win32_hid import enumerate_hid_devices


def discover_usb_keyboards():
    candidates = [
        DeviceCandidate(f"dp_kd87a:{item.path}", "Dark Project KD87A", "Прямое подключение USB",
                        lambda path=item.path: DarkProjectKD87ADriver(path),
                        connection_key=item.path)
        for item in enumerate_hid_devices(vid=VID, pid=PID, usage_page=TARGET_USAGE_PAGE, usage=TARGET_USAGE)
    ]
    candidates.extend(
        DeviceCandidate(f"qmk_via:{path}", f"{label} · VIA", "QMK RGB Matrix / RGB Light",
                        lambda p=path, n=label, c=channel, m=current: QMKViaDriver(p, n, c, m),
                        can_sync=False)
        for path, label, channel, current in find_qmk_via_devices()
    )
    return candidates


def discover_devices():
    native_mice = discover_viper_mini()
    native_pads = discover_ultimate2()
    openrgb = [item for item in discover_openrgb_devices()
               if not (native_mice and item.display_name == "Razer Viper Mini · OpenRGB")]
    devices = discover_usb_keyboards() + native_mice + native_pads + openrgb
    syncable = [item for item in devices if item.can_sync]
    mice = [item for item in syncable if item.role == "mouse"]
    keyboards = [item for item in syncable if item.role == "keyboard"]
    has_extra = any(item.role in {"pc", "gamepad"} for item in syncable)
    combos = [desk_candidate(keyboard, mouse) for keyboard in keyboards for mouse in mice]
    if len(syncable) >= 2 and (has_extra or len(syncable) > 2 or not combos):
        combos.append(sync_all_candidate(syncable))
    return devices + combos
