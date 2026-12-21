from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Callable

import pygame

from .discovery import GameEntry


@dataclass
class LaunchResult:
    returncode: int
    log_path: Path
    error_tail: list[str]
    command: list[str]


def build_launch_command(
    game: GameEntry,
    windowed: bool,
    resolution: str | None,
) -> list[str]:
    cmd = list(game.launch)
    if not cmd:
        return []

    if os.name == "nt" and cmd[0].lower() in ("python", "python3"):
        cmd[0] = sys.executable

    if game.pass_display_args:
        if windowed and "--windowed" not in cmd:
            cmd.append("--windowed")
        if resolution and "--resolution" not in cmd:
            cmd.extend(["--resolution", resolution])

    return cmd


def _read_tail(path: Path, max_lines: int = 8) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return [ln for ln in lines[-max_lines:] if ln.strip()]
    except OSError:
        return []


def run_game(
    game: GameEntry,
    windowed: bool,
    resolution: str | None,
    logs_dir: Path,
    reinit_display: Callable[[], pygame.Surface],
    reinit_audio_and_joysticks: Callable[[], None],
) -> LaunchResult:
    cmd = build_launch_command(game, windowed, resolution)
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "last_game.log"

    if not cmd:
        return LaunchResult(
            returncode=1,
            log_path=log_path,
            error_tail=["Inget startkommando definierat i game.yaml."],
            command=[],
        )

    # Release exclusive hardware resources cleanly before launching child process
    try:
        if pygame.joystick.get_init():
            pygame.joystick.quit()
    except Exception:
        pass
    try:
        if pygame.mixer.get_init():
            pygame.mixer.quit()
    except Exception:
        pass
    try:
        if pygame.display.get_init():
            pygame.display.quit()
    except Exception:
        pass

    returncode = 0
    try:
        with log_path.open("w", encoding="utf-8", errors="replace") as log_file:
            log_file.write(f"CMD: {' '.join(cmd)}\nCWD: {game.root_dir}\n\n")
            log_file.flush()
            proc = subprocess.run(
                cmd,
                cwd=str(game.root_dir),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                check=False,
            )
            returncode = proc.returncode
    except Exception as exc:
        returncode = 1
        with log_path.open("a", encoding="utf-8", errors="replace") as log_file:
            log_file.write(f"\nLauncher exception: {exc}\n")

    # Restore display, audio and joysticks
    reinit_display()
    reinit_audio_and_joysticks()
    time.sleep(0.2)
    pygame.event.clear()

    tail = _read_tail(log_path) if returncode != 0 else []
    return LaunchResult(
        returncode=returncode,
        log_path=log_path,
        error_tail=tail,
        command=cmd,
    )
