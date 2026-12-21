from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame

from src.config import load_config
from src.discovery import discover_games
from src.highscores import load_highscores
from src.input_handler import (
    ACTION_CONFIRM,
    ACTION_DOWN,
    ACTION_LEFT,
    ACTION_OPERATOR,
    ACTION_RIGHT,
    ACTION_UP,
    InputHandler,
)
from src.requirements import check_requirements
from src.runner import _parse_js_button_event, build_launch_command
from src.ui_main import LauncherUI
from src.ui_operator import OperatorMenu
from src.ui_theme import FontBook, SynthwaveBackdrop


def test_discovery_and_highscores() -> None:
    cfg = load_config(base_dir=ROOT)
    games = discover_games(cfg)
    assert games, "Expected at least one discovered game (chicago)"

    chicago = next((g for g in games if g.id == "chicago-1925"), None)
    assert chicago is not None, "Expected chicago-1925 in discovered games"
    assert chicago.title == "FULAST I FINSPÅNG 1925"
    assert chicago.cover_path is not None and chicago.cover_path.is_file()
    assert chicago.is_git_repo is True

    boards = load_highscores(chicago)
    assert len(boards) == 2
    assert boards[0].label == "SOLO"
    assert boards[1].label == "CO-OP"
    assert boards[0].entries[0]["name"] == "KALLE KOFOT"

    cmd = build_launch_command(chicago, windowed=True, resolution="1024x576")
    assert "--arcade" in cmd
    assert "--windowed" in cmd
    assert "1024x576" in cmd


def test_minimal_game_yaml() -> None:
    from src.discovery import _load_game_yaml

    with tempfile.TemporaryDirectory() as tmp:
        game_dir = Path(tmp) / "mini_game"
        (game_dir / "assets").mkdir(parents=True)
        (game_dir / "main.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (game_dir / "assets" / "cover.png").write_bytes(b"fake")
        yml = game_dir / "game.yaml"
        yml.write_text('title: "MINI TEST"\n', encoding="utf-8")

        entry = _load_game_yaml(yml)
        assert entry is not None
        assert entry.title == "MINI TEST"
        assert entry.id == "mini_game"
        assert entry.launch == ["./main.sh", "--arcade"]
        assert entry.cover_path == (game_dir / "assets" / "cover.png").resolve()

        yml.write_text('title: "SHORTHAND"\nlaunch: "./run.sh --fast"\n', encoding="utf-8")
        entry2 = _load_game_yaml(yml)
        assert entry2 is not None
        assert entry2.launch == ["./run.sh", "--fast"]


def test_requirements_check() -> None:
    from src.discovery import _load_game_yaml

    with tempfile.TemporaryDirectory() as tmp:
        game_dir = Path(tmp) / "req_game"
        game_dir.mkdir(parents=True)
        yml = game_dir / "game.yaml"
        yml.write_text(
            'title: "REQ TEST"\n'
            "requirements:\n"
            "  min_joysticks: 2\n"
            "  network: true\n"
            '  commands: ["definitely_missing_binary_xyz"]\n'
            '  files: ["missing.pak"]\n',
            encoding="utf-8",
        )
        entry = _load_game_yaml(yml)
        assert entry is not None
        missing = check_requirements(entry, joystick_count=1, local_ip="127.0.0.1")
        assert len(missing) == 4


def test_secret_knock() -> None:
    cfg = load_config(base_dir=ROOT)
    handler = InputHandler(cfg.input, cfg.operator)
    seq = [ACTION_UP, ACTION_UP, ACTION_DOWN, ACTION_DOWN, ACTION_LEFT, ACTION_RIGHT]
    for act in seq:
        assert handler._record_knock(act) is False
    assert handler._record_knock(ACTION_CONFIRM) is True


def test_headless_render() -> None:
    cfg = load_config(base_dir=ROOT)
    games = discover_games(cfg)
    pygame.init()
    try:
        for w, h in ((1280, 720), (1024, 576)):
            surf = pygame.display.set_mode((w, h))
            backdrop = SynthwaveBackdrop(w, h, scanlines=True)
            fonts = FontBook(h)
            input_handler = InputHandler(cfg.input, cfg.operator)
            ui = LauncherUI(cfg)
            ui.refresh_highscores(games)
            ui.draw(surf, backdrop, fonts, games, input_handler, elapsed_s=1.25, fps=60.0)

            op = OperatorMenu(cfg)
            op.open()
            op.draw(surf, fonts, input_handler, elapsed_s=1.25)
    finally:
        pygame.quit()


def test_js_event_parser() -> None:
    import struct

    press_k7 = struct.pack("<IhBB", 100, 1, 0x01, 6)
    release_k8 = struct.pack("<IhBB", 105, 0, 0x81, 7)
    axis_ev = struct.pack("<IhBB", 110, 32767, 0x02, 0)
    assert _parse_js_button_event(press_k7) == (6, True)
    assert _parse_js_button_event(release_k8) == (7, False)
    assert _parse_js_button_event(axis_ev) is None


if __name__ == "__main__":
    test_discovery_and_highscores()
    test_minimal_game_yaml()
    test_requirements_check()
    test_js_event_parser()
    test_secret_knock()
    test_headless_render()
    print("ALL SMOKE TESTS PASSED")
