from __future__ import annotations

import argparse
import array
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

import pygame

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import LauncherConfig, load_config, parse_resolution
from src.discovery import GameEntry, discover_games
from src.input_handler import (
    ACTION_BACK,
    ACTION_CONFIRM,
    ACTION_DOWN,
    ACTION_INFO,
    ACTION_LEFT,
    ACTION_OPERATOR,
    ACTION_QUIT,
    ACTION_RIGHT,
    ACTION_UP,
    InputHandler,
)
from src.requirements import check_requirements
from src.runner import run_game
from src.ui_main import LauncherUI
from src.ui_operator import OperatorMenu
from src.ui_theme import FontBook, SynthwaveBackdrop


class SoundFX:
    """Optional synthesized synthwave UI sounds."""

    def __init__(self) -> None:
        self.enabled = False
        self.move: pygame.mixer.Sound | None = None
        self.confirm: pygame.mixer.Sound | None = None
        self.back: pygame.mixer.Sound | None = None

    def init(self) -> None:
        if os.environ.get("SDL_AUDIODRIVER") == "dummy":
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            self.move = self._tone(520.0, 0.045, 0.14)
            self.confirm = self._tone(780.0, 0.085, 0.18)
            self.back = self._tone(330.0, 0.065, 0.15)
            self.enabled = True
        except Exception:
            self.enabled = False

    @staticmethod
    def _tone(freq: float, dur_s: float, vol: float) -> pygame.mixer.Sound:
        rate = 22050
        n = max(1, int(rate * dur_s))
        buf = array.array("h")
        for i in range(n):
            env = 1.0 - (i / n)
            val = math.sin(2.0 * math.pi * freq * (i / rate)) * env * vol * 32767
            buf.append(int(max(-32767, min(32767, val))))
        return pygame.mixer.Sound(buffer=buf)

    def play(self, kind: str) -> None:
        if not self.enabled:
            return
        snd = getattr(self, kind, None)
        if snd is not None:
            try:
                snd.play()
            except Exception:
                pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Retrowave Arcade Launcher")
    parser.add_argument("--arcade", action="store_true", help="Arkadläge (alltid aktivt som standard)")
    parser.add_argument("--keypad6", action="store_true", help="Aktivera 6-knappars keypad-stöd")
    parser.add_argument("--windowed", action="store_true", help="Kör i fönsterläge")
    parser.add_argument("--resolution", type=str, default=None, help="Upplösning WxH, t.ex. 1280x720")
    parser.add_argument("--config", type=str, default=None, help="Sökväg till launcher.yaml")
    return parser.parse_args(argv)


def init_display(cfg: LauncherConfig, windowed: bool, res_arg: str | None) -> pygame.Surface:
    if not pygame.display.get_init():
        pygame.display.init()
    if not pygame.font.get_init():
        pygame.font.init()

    use_fullscreen = cfg.ui.fullscreen and not windowed
    if res_arg:
        size = parse_resolution(res_arg)
    elif use_fullscreen:
        info = pygame.display.Info()
        size = (info.current_w or 1280, info.current_h or 720)
    else:
        size = parse_resolution(cfg.ui.default_resolution)

    flags = pygame.FULLSCREEN if use_fullscreen else pygame.RESIZABLE
    surface = pygame.display.set_mode(size, flags)
    pygame.display.set_caption(cfg.ui.title)
    pygame.mouse.set_visible(not use_fullscreen)
    return surface


def _plymouthd_running() -> bool:
    """Return True if plymouthd is currently active in /proc."""
    try:
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            try:
                comm = Path(entry.path, "comm").read_text(encoding="utf-8", errors="ignore").strip()
                if comm == "plymouthd":
                    return True
            except OSError:
                continue
    except OSError:
        pass
    return False


def dismiss_plymouth(retain: bool = True) -> None:
    """Release Plymouth boot splash on Linux right before Pygame takes the display."""
    if not sys.platform.startswith("linux"):
        return
    if not _plymouthd_running():
        return

    args = ["quit", "--retain-splash"] if retain else ["quit"]
    candidates: list[str] = []
    which_bin = shutil.which("plymouth")
    if which_bin:
        candidates.append(which_bin)
    for p in ("/usr/bin/plymouth", "/bin/plymouth"):
        if os.path.isfile(p) and p not in candidates:
            candidates.append(p)
    if not candidates:
        return

    try:
        subprocess.run([candidates[0], *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2.0, check=False)
        if _plymouthd_running() and hasattr(os, "geteuid") and os.geteuid() != 0:
            for bin_path in candidates:
                subprocess.run(["sudo", "-n", bin_path, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2.0, check=False)
                if not _plymouthd_running():
                    break
        deadline = time.monotonic() + 1.5
        while _plymouthd_running() and time.monotonic() < deadline:
            time.sleep(0.05)
    except Exception:
        pass


def draw_boot_splash(surface: pygame.Surface, splash_path: Path) -> None:
    """Paint boot_splash.png immediately on frame 0 while the launcher initializes."""
    if not splash_path.is_file():
        return
    try:
        img = pygame.image.load(str(splash_path))
        if pygame.display.get_surface() is not None:
            img = img.convert()
        target_size = surface.get_size()
        if img.get_size() != target_size:
            img = pygame.transform.scale(img, target_size)
        surface.blit(img, (0, 0))
        pygame.display.flip()
    except Exception:
        pass


def write_crash_log(logs_dir: Path, exc: BaseException) -> Path:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "crash.log"
    content = (
        f"=== ARCADE LAUNCHER CRASH ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===\n"
        f"{''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))}\n"
    )
    log_path.write_text(content, encoding="utf-8")
    return log_path


def run_launcher(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    base_dir = Path(__file__).resolve().parent.parent
    cfg = load_config(args.config, base_dir=base_dir)
    logs_dir = cfg.base_dir / "logs"

    # Load config, games, highscores and UI state while Plymouth is still on screen
    games: list[GameEntry] = discover_games(cfg)
    ui = LauncherUI(cfg)
    ui.refresh_highscores(games)
    operator = OperatorMenu(cfg)

    dismiss_plymouth(retain=True)
    pygame.init()
    surface = init_display(cfg, args.windowed, args.resolution)
    draw_boot_splash(surface, cfg.base_dir / "assets" / "boot_splash.png")

    sfx = SoundFX()
    sfx.init()

    input_handler = InputHandler(cfg.input, cfg.operator, keypad6=args.keypad6)
    input_handler.init_joysticks()

    w, h = surface.get_size()
    backdrop = SynthwaveBackdrop(w, h, scanlines=cfg.ui.scanlines)
    fonts = FontBook(h)

    clock = pygame.time.Clock()
    start_t = time.monotonic()
    running = True
    restart_requested = False

    def reinit_display() -> pygame.Surface:
        nonlocal surface, backdrop, fonts
        surface = init_display(cfg, args.windowed, args.resolution)
        nw, nh = surface.get_size()
        backdrop = SynthwaveBackdrop(nw, nh, scanlines=cfg.ui.scanlines)
        fonts = FontBook(nh)
        return surface

    def reinit_audio_and_joysticks() -> None:
        sfx.init()
        input_handler.init_joysticks()
        input_handler.reset_state()

    def launch_game(g: GameEntry) -> None:
        sfx.play("confirm")
        ui.launching_title = g.title
        ui.draw(surface, backdrop, fonts, games, input_handler, time.monotonic() - start_t, dt_fps)
        pygame.display.flip()

        result = run_game(
            game=g,
            windowed=args.windowed,
            resolution=args.resolution,
            logs_dir=logs_dir,
            reinit_display=reinit_display,
            reinit_audio_and_joysticks=reinit_audio_and_joysticks,
        )
        ui.launching_title = None
        ui.refresh_highscores(games)
        if result.returncode != 0:
            ui.crash_info = result

    while running:
        dt_fps = clock.get_fps()
        events = pygame.event.get()
        for ev in events:
            if ev.type == pygame.VIDEORESIZE and not (cfg.ui.fullscreen and not args.windowed):
                surface = pygame.display.set_mode((max(640, ev.w), max(400, ev.h)), pygame.RESIZABLE)
                nw, nh = surface.get_size()
                backdrop = SynthwaveBackdrop(nw, nh, scanlines=cfg.ui.scanlines)
                fonts = FontBook(nh)

        actions = input_handler.poll(events)

        if ACTION_QUIT in actions:
            break

        if operator.active:
            operator.handle_actions(actions, games)
            if operator.should_restart_launcher:
                restart_requested = True
                break
            if operator.should_quit_launcher:
                break
            if operator.should_reload_games:
                operator.should_reload_games = False
                games = discover_games(cfg)
                ui.images.clear()
                ui.refresh_highscores(games)
        elif ui.crash_info is not None:
            if any(a in (ACTION_CONFIRM, ACTION_BACK, ACTION_INFO) for a in actions):
                ui.crash_info = None
                sfx.play("back")
        elif ui.req_warning is not None:
            if ACTION_INFO in actions:
                ui.req_warning = None
                g = ui.current_game(games)
                if g is not None:
                    launch_game(g)
            elif any(a in (ACTION_CONFIRM, ACTION_BACK) for a in actions):
                ui.req_warning = None
                sfx.play("back")
        elif ui.show_help:
            if ACTION_OPERATOR in actions:
                ui.show_help = False
                operator.open()
                sfx.play("confirm")
            elif ACTION_BACK in actions:
                ui.show_help = False
                sfx.play("back")
        else:
            for act in actions:
                if act in (ACTION_LEFT, ACTION_UP):
                    if ui.move_selection(-1, len(games)):
                        sfx.play("move")
                elif act in (ACTION_RIGHT, ACTION_DOWN):
                    if ui.move_selection(1, len(games)):
                        sfx.play("move")
                elif act == ACTION_INFO:
                    g = ui.current_game(games)
                    if g and g.screenshot_paths:
                        if not ui.show_screenshots:
                            ui.show_screenshots = True
                            ui.screenshot_index = 0
                        else:
                            ui.screenshot_index += 1
                            if ui.screenshot_index >= len(g.screenshot_paths):
                                ui.show_screenshots = False
                                ui.screenshot_index = 0
                        sfx.play("move")
                elif act == ACTION_BACK:
                    if ui.show_screenshots:
                        ui.show_screenshots = False
                        sfx.play("back")
                    else:
                        ui.show_help = True
                        input_handler.reset_state()
                        sfx.play("back")
                elif act == ACTION_CONFIRM:
                    g = ui.current_game(games)
                    if g is not None:
                        missing = check_requirements(g, len(input_handler.joysticks), ui._cached_ip)
                        if missing:
                            ui.req_warning = missing
                            sfx.play("back")
                        else:
                            launch_game(g)

        elapsed_s = time.monotonic() - start_t
        ui.draw(surface, backdrop, fonts, games, input_handler, elapsed_s, dt_fps)
        if operator.active:
            operator.draw(surface, fonts, input_handler, elapsed_s, games=games)

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
    if restart_requested:
        os.execv(sys.executable, [sys.executable, *sys.argv])
    return 0


def main() -> int:
    try:
        return run_launcher()
    except Exception as exc:
        dismiss_plymouth(retain=False)
        base_dir = Path(__file__).resolve().parent.parent
        log_path = write_crash_log(base_dir / "logs", exc)
        sys.stderr.write(f"Arcade Launcher crash: {exc}\nLog: {log_path}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
