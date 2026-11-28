"""Unit tests for LumaKeys drivers, effects engine, and settings."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import drivers
from drivers.base import BaseKeyboardDriver, DeviceCandidate, KeyDef
from drivers.dark_project_kd87a import build_kd87a_keymap
from drivers.desk import DeskDriver
from drivers.dualsense import build_dualshock4_report, build_dualsense_report
from drivers.lamp_array import build_lamp_multi_packet, build_lamp_range_packet
from drivers.laptop_backlight import rgb_to_level
from drivers.ultimate2 import PID_DONGLE, Ultimate2Driver, _build_packet, _crc16, discover_ultimate2
from drivers.viper_mini import ViperMiniDriver, _REPORT_SIZE, _report
from effects import EffectEngine, SOFTWARE_EFFECTS, sample_palette
from main import LumaKeys
from settings import DEFAULT_LIGHT, load_settings, remember_effect_palette, save_settings, select_effect_palette
from updater import parse_version


class TestBackgroundLighting(unittest.TestCase):
    def test_sleeping_selected_gamepad_keeps_its_preview_in_a_group(self):
        pad = DeviceCandidate("8bitdo_u2:pad", "Gamepad", "Sleeping", None, role="gamepad", available=False)
        layout = [KeyDef("Ring", 0, 0, 0)]
        app = SimpleNamespace(
            _focused_device=lambda: pad, sync_enabled=True,
            kb=SimpleNamespace(preview_parts={"keyboard": [KeyDef("A", 1, 0, 0)]}),
            offline_preview={"gamepad": layout}, demo_keys=[],
        )
        self.assertEqual(LumaKeys.preview_content(app), ("gamepad", layout, True))

    def test_dock_is_listed_even_when_gamepad_sleeps(self):
        usb = SimpleNamespace(path="dock", out_len=64)
        with patch("drivers.ultimate2.enumerate_hid_devices",
                   side_effect=lambda **filters: [usb] if filters["pid"] == PID_DONGLE else []), \
             patch("drivers.ultimate2._dongle_pad_awake", return_value=False):
            found = discover_ultimate2()
        self.assertEqual(len(found), 1)
        pad = found[0]
        self.assertEqual(pad.role, "gamepad")
        self.assertFalse(pad.available)
        self.assertFalse(pad.can_sync)
        self.assertIsNotNone(pad.driver_factory)

    def test_static_effect_sleeps_and_applies_color_changes(self):
        driver = _DummyDriver("Keyboard", [KeyDef("A", 1, 0, 0)])
        driver.connect()
        frames = []
        ready = Event()
        engine = EffectEngine(driver, on_frame=ready.set)
        original_push = driver.push_keys

        def push():
            frames.append((driver.keys[0].r, driver.keys[0].g, driver.keys[0].b))
            return original_push()

        driver.push_keys = push
        engine.configure(effect_id="static", color1=(10, 20, 30))
        try:
            self.assertTrue(engine.start())
            self.assertTrue(ready.wait(1))
            time.sleep(0.12)
            self.assertEqual(frames, [(10, 20, 30)])
            ready.clear()
            engine.configure(color1=(11, 21, 31))
            self.assertTrue(ready.wait(1))
            self.assertEqual(frames[-1], (11, 21, 31))
        finally:
            engine.stop()

    def test_screen_capture_reuses_sample_for_adjacent_frames(self):
        driver = _DummyDriver("Keyboard", [KeyDef("A", 1, 0, 0)])
        engine = EffectEngine(driver)
        with patch("effects._ScreenSampler") as sampler:
            sampler.return_value.sample.return_value = [(0, 0, 0)] * (19 * 6)
            for elapsed in (0, 0.032, 0.064, 0.096, 0.128):
                engine._render_frame("ambilight", elapsed, 0.032, 1.0, 1.0, (10, 20, 30), (0, 0, 0))
            self.assertEqual(sampler.return_value.sample.call_count, 2)

    def test_closing_window_flushes_and_leaves_effect_running(self):
        for visible in (False, True):
            with self.subTest(tray_visible=visible):
                app = SimpleNamespace(
                    apply_job="apply", save_job="save", saving_error=False,
                    config_data={"minimize_to_tray": visible}, after_cancel=Mock(),
                    _apply_lights=Mock(), _persist_light=Mock(), withdraw=Mock(),
                    engine=Mock(), tray=Mock(), _release_ui=Mock(),
                )
                app._flush_light_changes = lambda apply: LumaKeys._flush_light_changes(app, apply)
                LumaKeys._close_window(app)
                self.assertIsNone(app.apply_job)
                self.assertIsNone(app.save_job)
                app._apply_lights.assert_called_once()
                app._persist_light.assert_called_once()
                app.withdraw.assert_called_once()
                app._release_ui.assert_called_once()
                app.tray.set_visible.assert_called_once_with(visible)
                app.engine.stop.assert_not_called()
                app.tray.stop.assert_not_called()

    def test_palettes_remain_independent_across_effects_and_restart(self):
        light = {**DEFAULT_LIGHT, "color1": [1, 2, 3]}
        select_effect_palette(light, "effect", "breathing")
        self.assertEqual(light["color1"], DEFAULT_LIGHT["color1"])
        light["color1"] = [20, 45, 186]
        light["color2"] = [55, 72, 89]
        remember_effect_palette(light)
        select_effect_palette(light, "kind", "hardware")
        light["hw_color"] = [255, 120, 34]
        light["rainbow"] = False
        select_effect_palette(light, "kind", "software")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            save_settings({"devices": {"desk:shared": light}}, path=path)
            saved = load_settings(path=path)["devices"]["desk:shared"]
        self.assertEqual((saved["color1"], saved["color2"]), ([20, 45, 186], [55, 72, 89]))
        select_effect_palette(saved, "effect", DEFAULT_LIGHT["effect"])
        self.assertEqual(saved["color1"], [1, 2, 3])
        select_effect_palette(saved, "kind", "hardware")
        self.assertEqual((saved["hw_color"], saved["rainbow"]), ([255, 120, 34], False))


class _DummyDriver(BaseKeyboardDriver):
    supports_hardware_modes = False
    supports_rainbow_flag = False

    def __init__(self, name: str, keys: list[KeyDef]):
        super().__init__()
        self.device_name = name
        self.keys = keys
        self._connected = False
        self.pushed = 0
        self.entered = 0

    @property
    def connected(self) -> bool:
        return self._connected

    def connect(self) -> bool:
        self._connected = True
        return True

    def disconnect(self) -> None:
        self._connected = False

    def enter_per_key_mode(self) -> bool:
        self.entered += 1
        return True

    def push_keys(self) -> bool:
        self.pushed += 1
        return True


class ViperMiniTests(unittest.TestCase):
    def test_report_checksum_and_length(self):
        frame = _report(0x3F, 0x0F, 0x03, 0x47, bytes(5) + bytes((10, 20, 30)))
        self.assertEqual(len(frame), _REPORT_SIZE)
        self.assertEqual(frame[0], 0)
        self.assertEqual(frame[2], 0x3F)
        self.assertEqual(frame[6:9], bytes((0x47, 0x0F, 0x03)))
        self.assertEqual(frame[14:17], bytes((10, 20, 30)))
        xor_sum = 0
        for b in frame[3:89]:
            xor_sum ^= b
        self.assertEqual(frame[89], xor_sum)

    def test_dpi_validation_and_packet(self):
        drv = ViperMiniDriver("dummy-path")
        self.assertFalse(drv.set_dpi(50))
        self.assertFalse(drv.set_dpi(9000))

        ack = bytearray(_REPORT_SIZE)
        ack[1] = 2
        ack[7:9] = b"\x04\x05"

        class _FakeHid:
            def __init__(self):
                self.sent = []

            def send_feature_report(self, data):
                self.sent.append(bytes(data))
                return len(data)

            def get_feature_report(self, _rid, _size):
                return bytes(ack)

            def close(self):
                pass

        fake = _FakeHid()
        drv.device = fake
        self.assertTrue(drv.set_dpi(1600))
        self.assertEqual(len(fake.sent), 1)
        self.assertEqual(fake.sent[0][9:14], b"\x01" + (1600).to_bytes(2, "big") * 2)

        ack_dpi = bytearray(_REPORT_SIZE)
        ack_dpi[1] = 2
        ack_dpi[7:9] = b"\x04\x85"
        ack_dpi[10:12] = (800).to_bytes(2, "big")
        fake.get_feature_report = lambda _r, _s: bytes(ack_dpi)
        self.assertEqual(drv.get_dpi(), 800)


class DeskAndDiscoveryTests(unittest.TestCase):
    def test_desk_driver_syncs_frames_and_blackout(self):
        kb = _DummyDriver("KD87A", [KeyDef("ESC", 7, 0, 0.0), KeyDef("A", 241, 3, 1.75)])
        mouse = _DummyDriver("Viper Mini", [KeyDef("Подсветка", 0, 3, 0.0, 1.25)])
        desk = DeskDriver(kb, mouse)

        self.assertTrue(desk.connect())
        self.assertTrue(desk.connected)
        self.assertEqual(len(desk.keys), 3)
        self.assertGreater(desk.mouse_keys[0].col, desk.keyboard_keys[-1].col)

        self.assertTrue(desk.enter_per_key_mode())
        desk.keys[0].set_rgb(10, 20, 30)
        desk.keys[2].set_rgb(200, 100, 50)
        self.assertTrue(desk.push_keys())
        self.assertEqual((kb.keys[0].r, kb.keys[0].g, kb.keys[0].b), (10, 20, 30))
        self.assertEqual((mouse.keys[0].r, mouse.keys[0].g, mouse.keys[0].b), (200, 100, 50))

        self.assertTrue(desk.blackout())
        self.assertEqual((mouse.keys[0].r, mouse.keys[0].g, mouse.keys[0].b), (0, 0, 0))
        desk.disconnect()
        self.assertFalse(desk.connected)

    def test_discovery_deduplicates_openrgb_viper_and_creates_desk(self):
        kb_cand = DeviceCandidate("dp_kd87a:kb1", "Dark Project KD87A", "USB", lambda: None, connection_key="kb1")
        native_mouse = DeviceCandidate("viper_mini:m1", "Razer Viper Mini", "USB", lambda: None, connection_key="m1", role="mouse")
        pc_fans = DeviceCandidate("openrgb:fan:0", "ARGB Fans · OpenRGB", "OpenRGB", lambda: None, connection_key=1, role="pc")
        dup_openrgb = DeviceCandidate("openrgb:abc:0", "Razer Viper Mini · OpenRGB", "OpenRGB", lambda: None, connection_key=0, role="mouse")

        with patch("drivers.discover_usb_keyboards", return_value=[kb_cand]), \
             patch("drivers.discover_viper_mini", return_value=[native_mouse]), \
             patch("drivers.discover_ultimate2", return_value=[]), \
             patch("drivers.discover_sony_gamepads", return_value=[]), \
             patch("drivers.discover_lamp_array", return_value=[]), \
             patch("drivers.discover_laptop_backlight", return_value=[]), \
             patch("drivers.discover_openrgb_devices", return_value=[dup_openrgb, pc_fans]):
            found = drivers.discover_devices()

        ids = [item.driver_id for item in found]
        self.assertIn("dp_kd87a:kb1", ids)
        self.assertIn("viper_mini:m1", ids)
        self.assertIn("openrgb:fan:0", ids)
        self.assertNotIn("openrgb:abc:0", ids)
        desk_items = [item for item in found if item.role == "desk"]
        sync_items = [item for item in found if item.role == "sync" and item.driver_id != "desk:shared"]
        shared = next(item for item in found if item.driver_id == "desk:shared")
        self.assertEqual(len(desk_items), 1)
        self.assertEqual(len(sync_items), 1)
        self.assertEqual(desk_items[0].connection_key, ("kb1", "m1"))
        self.assertEqual(sync_items[0].connection_key, ("kb1", "m1", 1))
        self.assertEqual(shared.connection_key, ((kb_cand.driver_id, "kb1"),
                                                 (native_mouse.driver_id, "m1"),
                                                 (pc_fans.driver_id, 1)))

    def test_shared_scene_keeps_its_profile_when_lamp_array_unplugs(self):
        kb = DeviceCandidate("dp_kd87a:kb", "Keyboard", "USB", lambda: None, connection_key="kb")
        lamp = DeviceCandidate("lamp_array:lamp", "Lamp", "HID", lambda: None, connection_key="lamp", role="pc")
        with patch("drivers.discover_usb_keyboards", return_value=[kb]), \
             patch("drivers.discover_viper_mini", return_value=[]), \
             patch("drivers.discover_ultimate2", return_value=[]), \
             patch("drivers.discover_sony_gamepads", return_value=[]), \
             patch("drivers.discover_laptop_backlight", return_value=[]), \
             patch("drivers.discover_openrgb_devices", return_value=[]), \
             patch("drivers.discover_lamp_array", side_effect=[[lamp], []]):
            full = next(item for item in drivers.discover_devices() if item.driver_id == "desk:shared")
            remaining = next(item for item in drivers.discover_devices() if item.driver_id == "desk:shared")
        self.assertEqual(full.driver_id, remaining.driver_id)
        self.assertEqual(len(full.connection_key), 2)
        self.assertEqual(remaining.connection_key, ((kb.driver_id, "kb"),))

    def test_multi_device_sync_driver_updates_all_parts(self):
        kb = _DummyDriver("KD87A", [KeyDef("ESC", 7, 0, 0.0)])
        mouse = _DummyDriver("Viper Mini", [KeyDef("Подсветка", 0, 3, 0.0, 1.25)])
        fans = _DummyDriver("ARGB Fans", [KeyDef("Fan 1", 0, 0, 0.0), KeyDef("Fan 2", 1, 0, 1.0)])
        sync = DeskDriver([kb, mouse, fans], roles=("keyboard", "mouse", "pc"))
        self.assertTrue(sync.connect())
        self.assertEqual(len(sync.keys), 4)
        self.assertEqual(len(sync.extra_keys), 2)
        for k in sync.keys:
            k.set_rgb(12, 34, 56)
        self.assertTrue(sync.push_keys())
        self.assertEqual((fans.keys[1].r, fans.keys[1].g, fans.keys[1].b), (12, 34, 56))

    def test_ultimate2_packet_crc_and_driver(self):
        payload = b"\x11\x09\x20\x20\xff\x00\x00\x00"
        pkt = _build_packet(1, 0, data=payload, total=1592, offset=1208)
        self.assertEqual(len(pkt), 64)
        self.assertEqual(pkt[:2], b"\x81\x04")
        crc_le = int.from_bytes(pkt[8:10], "little")
        self.assertEqual(crc_le, _crc16(payload))
        pkt_no_crc = _build_packet(6, 0x123, with_crc=False)
        self.assertEqual(int.from_bytes(pkt_no_crc[8:10], "little"), 0)
        drv = Ultimate2Driver("dummy-pad")
        self.assertEqual(len(drv.keys), 2)
        self.assertFalse(drv.connected)

    def test_universal_drivers_packets_and_luminance(self):
        rng_pkt = build_lamp_range_packet(0, 15, 255, 128, 64)
        self.assertEqual(rng_pkt[0], 0x04)
        self.assertEqual(rng_pkt[6:9], bytes((255, 128, 64)))

        multi_pkt = build_lamp_multi_packet([(0, 10, 20, 30), (1, 40, 50, 60)])
        self.assertEqual(multi_pkt[0:2], bytes((0x03, 2)))
        self.assertEqual(len(multi_pkt), 51)

        ds_usb = build_dualsense_report(100, 150, 200, bluetooth=False)
        self.assertEqual(len(ds_usb), 48)
        self.assertEqual(ds_usb[45:48], bytes((100, 150, 200)))

        ds_bt = build_dualsense_report(100, 150, 200, bluetooth=True)
        self.assertEqual(len(ds_bt), 78)
        self.assertEqual(ds_bt[46:49], bytes((100, 150, 200)))

        ds4_usb = build_dualshock4_report(10, 20, 30, bluetooth=False)
        self.assertEqual(len(ds4_usb), 32)
        self.assertEqual(ds4_usb[6:9], bytes((10, 20, 30)))

        self.assertEqual(rgb_to_level(0, 0, 0, max_level=3), 0)
        self.assertEqual(rgb_to_level(255, 255, 255, max_level=3), 3)
        self.assertGreaterEqual(rgb_to_level(80, 80, 80, max_level=3), 1)


class EffectsTests(unittest.TestCase):
    def test_all_effects_render_for_keyboard_mouse_and_desk(self):
        kb = _DummyDriver("KD87A", build_kd87a_keymap())
        mouse = _DummyDriver("Viper Mini", [KeyDef("Подсветка", 0, 3, 0.0, 1.25)])
        desk = DeskDriver(
            _DummyDriver("KD87A", build_kd87a_keymap()),
            _DummyDriver("Viper Mini", [KeyDef("Подсветка", 0, 3, 0.0, 1.25)]),
        )
        for drv in (kb, mouse, desk):
            engine = EffectEngine(drv)
            for eff_id, _ in SOFTWARE_EFFECTS:
                if eff_id == "ambilight":
                    continue
                engine._render_frame(eff_id, 1.25, 0.032, 1.2, 0.9, (124, 92, 255), (0, 229, 255))
                for key in drv.keys:
                    for ch in (key.r, key.g, key.b):
                        self.assertGreaterEqual(ch, 0)
                        self.assertLessEqual(ch, 255)

    def test_effect_offsets_and_direction_shift_output(self):
        kb = _DummyDriver("KD87A", build_kd87a_keymap())
        engine = EffectEngine(kb)
        engine._render_frame("rainbow_wave", 1.0, 0.032, 1.0, 1.0, (124, 92, 255), (0, 229, 255), ox=0.0, oy=0.0, direction=1)
        center = [(k.r, k.g, k.b) for k in kb.keys]
        engine._render_frame("rainbow_wave", 1.0, 0.032, 1.0, 1.0, (124, 92, 255), (0, 229, 255), ox=0.5, oy=0.5, direction=-1)
        shifted = [(k.r, k.g, k.b) for k in kb.keys]
        self.assertNotEqual(center, shifted)

        pal7 = [(255, 0, 0), (255, 128, 0), (255, 255, 0), (0, 255, 0), (0, 255, 255), (0, 0, 255), (255, 0, 255)]
        sampled = {sample_palette(pal7, i / 7.0, cyclic=True) for i in range(7)}
        self.assertEqual(sampled, set(pal7))
        engine._render_frame("gradient", 0.0, 0.032, 1.0, 1.0, pal7[0], pal7[1], pal=pal7)
        unique_colors = {(k.r, k.g, k.b) for k in kb.keys}
        self.assertGreaterEqual(len(unique_colors), 7)


class SettingsTests(unittest.TestCase):
    def test_legacy_migration_and_save_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / "config.json"
            target = root / "settings.json"
            legacy.write_text(json.dumps({
                "last_tab": "hw",
                "sw_effect": "breathing",
                "sw_bright": 0.8,
                "minimize_to_tray": False,
            }), encoding="utf-8")

            migrated = load_settings(path=target, legacy=legacy)
            self.assertEqual(migrated["legacy_light"]["kind"], "hardware")
            self.assertEqual(migrated["legacy_light"]["effect"], "breathing")
            self.assertFalse(migrated["minimize_to_tray"])

            save_settings({"selected": "viper_mini:1", "theme": "glass"}, path=target)
            loaded = load_settings(path=target, legacy=legacy)
            self.assertEqual(loaded["selected"], "viper_mini:1")


class UpdaterAndFallbackTests(unittest.TestCase):
    def test_parse_version_comparison(self):
        self.assertGreater(parse_version("v1.2.0"), parse_version("1.1.2"))
        self.assertEqual(parse_version("v1.1.2"), parse_version("1.1.2"))

    def test_desk_driver_continues_when_optional_device_offline(self):
        kb = _DummyDriver("KD87A", [KeyDef("ESC", 7, 0, 0.0)])
        offline = _DummyDriver("OfflinePad", [KeyDef("L", 0, 0, 0.0)])
        offline.connect = lambda: False
        sync = DeskDriver([kb, offline], roles=("keyboard", "gamepad"))
        self.assertTrue(sync.connect())
        self.assertTrue(sync.connected)
        sync.keys[0].set_rgb(10, 20, 30)
        self.assertTrue(sync.push_keys())
        self.assertEqual((kb.keys[0].r, kb.keys[0].g, kb.keys[0].b), (10, 20, 30))


if __name__ == "__main__":
    unittest.main()
