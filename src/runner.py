from __future__ import annotations

from dataclasses import dataclass
import glob
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import threading
import time
from typing import Callable

import pygame

from .discovery import GameEntry

_JS_EVENT_FMT = "<IhBB"
_JS_EVENT_SIZE = struct.calcsize(_JS_EVENT_FMT)
_JS_EVENT_BUTTON = 0x01


@dataclass
class LaunchResult:
    returncode: int
    log_path: Path
    error_tail: list[str]
    command: list[str]


def _parse_js_button_event(raw: bytes) -> tuple[int, bool] | None:
    """Parse an 8-byte Linux /dev/input/js* event into (button_index, pressed)."""
    if len(raw) < _JS_EVENT_SIZE:
        return None
    _, value, ev_type, number = struct.unpack(_JS_EVENT_FMT, raw[:_JS_EVENT_SIZE])
    if (ev_type & 0x7F) != _JS_EVENT_BUTTON:
        return None
    return (int(number), value != 0)


class _JoystickExitWatchdog:
    """Monitors Linux /dev/input/js* for K7+K8 hold to exit any child game."""

    def __init__(
        self,
        proc: subprocess.Popen,
        exit_buttons: tuple[int, int] = (6, 7),
        hold_seconds: float = 0.5,
    ) -> None:
        self.proc = proc
        self.btn_a, self.btn_b = exit_buttons
        self.hold_seconds = hold_seconds
        self.triggered = False
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not sys.platform.startswith("linux"):
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_ev.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        fds: dict[int, set[int]] = {}
        try:
            for dev in sorted(glob.glob("/dev/input/js*")):
                try:
                    fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
                    fds[fd] = set()
                except OSError:
                    continue

            if not fds:
                return

            chord_since: float | None = None
            while not self._stop_ev.is_set() and self.proc.poll() is None:
                try:
                    readable, _, _ = select.select(list(fds.keys()), [], [], 0.05)
                except (OSError, ValueError):
                    break

                for fd in readable:
                    while True:
                        try:
                            chunk = os.read(fd, _JS_EVENT_SIZE)
                        except BlockingIOError:
                            break
                        except OSError:
                            break
                        if len(chunk) < _JS_EVENT_SIZE:
                            break
                        parsed = _parse_js_button_event(chunk)
                        if parsed is not None:
                            btn, pressed = parsed
                            if pressed:
                                fds[fd].add(btn)
                            else:
                                fds[fd].discard(btn)

                chord_held = any(
                    (self.btn_a in btns and self.btn_b in btns)
                    for btns in fds.values()
                )
                now = time.monotonic()
                if chord_held:
                    if chord_since is None:
                        chord_since = now
                    elif now - chord_since >= self.hold_seconds:
                        self.triggered = True
                        self._terminate_process_group()
                        return
                else:
                    chord_since = None
        finally:
            for fd in list(fds.keys()):
                try:
                    os.close(fd)
                except OSError:
                    pass

    def _terminate_process_group(self) -> None:
        if self.proc.poll() is not None:
            return
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
        except Exception:
            try:
                self.proc.terminate()
            except Exception:
                return

        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                return
            time.sleep(0.05)

        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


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
    watchdog_triggered = False
    try:
        with log_path.open("w", encoding="utf-8", errors="replace") as log_file:
            log_file.write(f"CMD: {' '.join(cmd)}\nCWD: {game.root_dir}\n\n")
            log_file.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=str(game.root_dir),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=(os.name != "nt"),
            )
            watchdog = _JoystickExitWatchdog(proc, exit_buttons=(6, 7), hold_seconds=0.5)
            watchdog.start()
            try:
                returncode = proc.wait()
            finally:
                watchdog.stop()
                watchdog_triggered = watchdog.triggered
    except Exception as exc:
        returncode = 1
        with log_path.open("a", encoding="utf-8", errors="replace") as log_file:
            log_file.write(f"\nLauncher exception: {exc}\n")

    if watchdog_triggered:
        returncode = 0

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
