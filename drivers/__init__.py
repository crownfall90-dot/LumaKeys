"""Discover peripherals and the combinations that support a shared LED frame."""
from drivers.base import DeviceCandidate
from drivers.dark_project_kd87a import DarkProjectKD87ADriver, PID, TARGET_USAGE, TARGET_USAGE_PAGE, VID
from drivers.desk import desk_candidate, sync_all_candidate
from drivers.dualsense import discover_sony_gamepads
from drivers.lamp_array import discover_lamp_array
from drivers.laptop_backlight import discover_laptop_backlight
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
    native_kb = discover_usb_keyboards()
    native_mice = discover_viper_mini()
    native_pads = discover_ultimate2() + discover_sony_gamepads()
    lamp_array = discover_lamp_array()
    laptop = discover_laptop_backlight()
    native_labels = {item.display_name.split(" · ", 1)[0].casefold()
                     for item in native_kb + native_mice + native_pads + lamp_array + laptop}
    openrgb = [item for item in discover_openrgb_devices()
               if item.display_name.split(" · ", 1)[0].casefold() not in native_labels]
    devices = native_kb + native_mice + native_pads + openrgb + lamp_array + laptop
    syncable = [item for item in devices if item.can_sync]
    mice = [item for item in syncable if item.role == "mouse"]
    keyboards = [item for item in syncable if item.role == "keyboard"]
    has_extra = any(item.role in {"pc", "gamepad"} for item in syncable)
    combos = [desk_candidate(keyboard, mouse) for keyboard in keyboards for mouse in mice]
    if len(syncable) >= 2 and (has_extra or len(syncable) > 2 or not combos):
        combos.append(sync_all_candidate(syncable))
    if syncable:
        combos.append(sync_all_candidate(syncable, shared=True))
    return devices + combos


def _hid_channel_label(path: str) -> str:
    low = path.lower()
    if "bthenum" in low or "bthle" in low:
        return "Bluetooth"
    return "USB / 2.4G"


def discover_visible_devices():
    devices = discover_devices()
    physical = [item for item in devices if item.role not in {"desk", "sync"}]
    supported = " ".join(item.driver_id.casefold() for item in physical)
    labels = {item.display_name.split(" · ")[0].casefold() for item in physical}
    roles = {2: "mouse", 4: "gamepad", 5: "gamepad", 6: "keyboard"}
    extra = {}
    for item in enumerate_hid_devices(usage_page=1):
        product = item.product.strip()
        vid_pid = f"vid_{item.vid:04x}&pid_{item.pid:04x}"
        if not product or item.usage not in roles or vid_pid in supported or product.casefold() in labels:
            continue
        key = f"hid:{vid_pid}:{product}"
        # Composite peripherals can expose a mouse emulation interface.
        if key in extra and item.usage != 6:
            continue
        channel = _hid_channel_label(item.path)
        extra[key] = DeviceCandidate(key, product, f"{channel} · без RGB-драйвера",
                                     None, role=roles[item.usage], can_sync=False)
    controllable = [d for d in devices if d.role not in {"desk", "sync"} and d.can_sync]
    asleep = [d for d in devices if d.role not in {"desk", "sync"} and not d.can_sync]
    combos = [d for d in devices if d.role in {"desk", "sync"}]
    return controllable + asleep + list(extra.values()) + combos
