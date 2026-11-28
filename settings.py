"""Portable settings and migration from DarkProjectRGB."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

APP_NAME = "Luma"
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", APP_DIR)) / "LumaKeys"
CONFIG_PATH = DATA_DIR / "settings.json"

DEFAULT_LIGHT = {
    "kind": "software", "effect": "rainbow_wave", "brightness": 1.0, "speed": 1.0,
    "offset_x": 0.0, "offset_y": 0.0, "direction": 1,
    "color1": [124, 92, 255], "color2": [0, 229, 255],
    "palette": [[124, 92, 255], [0, 229, 255]],
    "mode": 2, "hw_brightness": 4, "hw_speed": 3, "hw_color": [124, 92, 255],
    "rainbow": True, "keys": {}, "disabled": False,
}

_PALETTE_FIELDS = {
    "software": ("effect", ("color1", "color2", "palette")),
    "hardware": ("mode", ("hw_color", "rainbow")),
}


def _clone_value(val):
    if isinstance(val, (list, tuple)):
        return [list(item) if isinstance(item, (list, tuple)) else item for item in val]
    return val


def remember_effect_palette(light):
    info = _PALETTE_FIELDS.get(light["kind"])
    if info is None:
        return
    selector, fields = info
    name = f"{light['kind']}:{light[selector]}"
    light.setdefault("effect_palettes", {})[name] = {
        field: _clone_value(light.get(field, DEFAULT_LIGHT[field]))
        for field in fields
    }


def select_effect_palette(light, setting, value):
    if light[setting] == value:
        return
    remember_effect_palette(light)
    light[setting] = value
    info = _PALETTE_FIELDS.get(light["kind"])
    if info is None:
        return
    selector, fields = info
    name = f"{light['kind']}:{light[selector]}"
    saved = light.get("effect_palettes", {}).get(name, {})
    for field in fields:
        if field == "palette" and "palette" not in saved:
            light["palette"] = [list(light["color1"]), list(light["color2"])]
        else:
            light[field] = _clone_value(saved.get(field, DEFAULT_LIGHT[field]))


def read_object(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_settings(path=CONFIG_PATH, legacy=APP_DIR / "config.json"):
    if path.exists():
        return read_object(path)
    old = read_object(legacy)
    if not old:
        return {}
    mapping = {
        "last_tab": "kind", "sw_effect": "effect", "sw_bright": "brightness", "sw_speed": "speed",
        "sw_color1": "color1", "sw_color2": "color2", "hw_mode": "mode", "hw_bright": "hw_brightness",
        "hw_speed": "hw_speed", "hw_color": "hw_color", "hw_rainbow": "rainbow", "perkey": "keys",
    }
    light = {dest: old[src] for src, dest in mapping.items() if src in old}
    if light.get("kind") == "hw":
        light["kind"] = "hardware"
    return {"legacy_light": light, "minimize_to_tray": old.get("minimize_to_tray", True)}


def save_settings(data, path=CONFIG_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def rgb(value):
    return tuple(max(0, min(255, int(channel))) for channel in value)

