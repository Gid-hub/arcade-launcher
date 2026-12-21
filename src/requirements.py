from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .discovery import GameEntry


def _current_platform() -> str:
    p = sys.platform.lower()
    if p.startswith("linux"):
        return "linux"
    if p.startswith("win"):
        return "windows"
    if p == "darwin":
        return "macos"
    return p


def check_requirements(
    game: GameEntry,
    joystick_count: int,
    local_ip: str,
) -> list[str]:
    """Return a list of unmet requirement descriptions for the current client."""
    req = game.requirements
    if not req:
        return []

    missing: list[str] = []

    platforms = req.get("platforms")
    if isinstance(platforms, list) and platforms:
        cur = _current_platform()
        allowed = {
            ("macos" if str(x).lower().strip() == "darwin" else str(x).lower().strip())
            for x in platforms
            if x
        }
        if cur not in allowed:
            missing.append(f"Plattform kräver {', '.join(sorted(allowed))} (nu: {cur})")

    min_joy = req.get("min_joysticks")
    if min_joy is not None:
        try:
            needed = int(min_joy)
            if joystick_count < needed:
                missing.append(f"Kräver minst {needed} arkadspak(ar) (anslutna: {joystick_count})")
        except (ValueError, TypeError):
            pass

    if req.get("network") is True:
        if not local_ip or local_ip.startswith("127."):
            missing.append("Kräver nätverksanslutning (ingen lokal IP)")

    commands = req.get("commands")
    if isinstance(commands, list):
        for cmd in commands:
            c = str(cmd).strip()
            if c and shutil.which(c) is None:
                missing.append(f"Kommando saknas: {c}")

    py_mods = req.get("python_modules")
    if isinstance(py_mods, list):
        for mod in py_mods:
            m = str(mod).strip()
            if m and importlib.util.find_spec(m) is None:
                missing.append(f"Python-modul saknas: {m}")

    files = req.get("files")
    if isinstance(files, list):
        for rel in files:
            r = str(rel).strip()
            if r:
                p = Path(r)
                target = p if p.is_absolute() else (game.root_dir / p)
                if not target.exists():
                    missing.append(f"Fil saknas: {r}")

    return missing
