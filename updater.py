"""Check, download, verify, and install LumaKeys updates from GitHub Releases."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

APP_VERSION = "1.2.0"
RELEASES_API = "https://api.github.com/repos/crownfall90-dot/LumaKeys/releases/latest"


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    url: str
    asset_name: str
    sha256_url: str | None = None
    release_url: str = ""


def parse_version(tag: str) -> tuple[int, ...]:
    cleaned = tag.strip().lstrip("vV").split("-", 1)[0]
    parts = []
    for chunk in cleaned.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def check_for_update(current_version: str = APP_VERSION) -> UpdateInfo | None:
    req = urllib.request.Request(
        RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": f"LumaKeys/{current_version}"},
    )
    with urllib.request.urlopen(req, timeout=4) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "")
    if not tag or parse_version(tag) <= parse_version(current_version):
        return None
    assets = {item.get("name"): item.get("browser_download_url") for item in data.get("assets", []) if item.get("name")}
    prefer_setup = "LumaKeys-Setup.exe" in assets and (
        not getattr(sys, "frozen", False) or "Programs\\LumaKeys" in os.path.abspath(sys.executable)
    )
    if prefer_setup:
        name = "LumaKeys-Setup.exe"
    elif "LumaKeys-Setup.exe" in assets:
        name = "LumaKeys-Setup.exe"
    elif "LumaKeys.exe" in assets:
        name = "LumaKeys.exe"
    else:
        return None
    return UpdateInfo(
        version=tag.lstrip("vV"),
        url=assets[name],
        asset_name=name,
        sha256_url=assets.get("SHA256SUMS.txt"),
        release_url=str(data.get("html_url") or ""),
    )


def _verify_sha256(file_path: Path, sha256_url: str, asset_name: str) -> None:
    req = urllib.request.Request(sha256_url, headers={"User-Agent": f"LumaKeys/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        lines = resp.read().decode("utf-8", errors="replace").splitlines()
    expected = None
    for line in lines:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1] == asset_name:
            expected = parts[0].lower()
            break
    if not expected:
        return
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    if digest.hexdigest().lower() != expected:
        raise ValueError("Контрольная сумма загруженного обновления не совпала.")


def download_update(info: UpdateInfo, on_progress=None) -> Path:
    target = Path(tempfile.gettempdir()) / info.asset_name
    req = urllib.request.Request(info.url, headers={"User-Agent": f"LumaKeys/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        with target.open("wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if on_progress:
                    on_progress(downloaded, total)
    if info.sha256_url:
        _verify_sha256(target, info.sha256_url, info.asset_name)
    return target


def launch_installer_and_reopen(downloaded_path: Path) -> None:
    installed_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "LumaKeys" / "LumaKeys.exe"
    reopen = str(installed_exe if installed_exe.is_file() or downloaded_path.name.endswith("Setup.exe") else sys.executable)
    if downloaded_path.name.endswith("Setup.exe"):
        script = (
            f"Start-Process -FilePath '{downloaded_path}' "
            f"-ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait; "
            f"if (Test-Path '{reopen}') {{ Start-Process -FilePath '{reopen}' }}"
        )
    else:
        target = Path(sys.executable) if getattr(sys, "frozen", False) else downloaded_path
        script = (
            f"Start-Sleep -Milliseconds 600; "
            f"Copy-Item -LiteralPath '{downloaded_path}' -Destination '{target}' -Force; "
            f"Start-Process -FilePath '{target}'"
        )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
        creationflags=flags,
        close_fds=True,
    )
