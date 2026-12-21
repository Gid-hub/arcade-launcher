from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any

import yaml


@dataclass
class UIConfig:
    title: str = "ARKADKABINETT"
    subtitle: str = "VÄLJ SPEL"
    default_resolution: str = "1280x720"
    fullscreen: bool = True
    scanlines: bool = True
    carousel_wrap: bool = True
    show_fps: bool = False


@dataclass
class InputConfig:
    deadzone: float = 0.45
    repeat_delay_ms: int = 350
    repeat_interval_ms: int = 110
    confirm_buttons: list[int] = field(default_factory=lambda: [0, 6])
    back_buttons: list[int] = field(default_factory=lambda: [2, 7])
    info_buttons: list[int] = field(default_factory=lambda: [1])


@dataclass
class OperatorConfig:
    secret_sequence: list[str] = field(
        default_factory=lambda: ["UP", "UP", "DOWN", "DOWN", "LEFT", "RIGHT", "CONFIRM"]
    )
    allow_shutdown: bool = True
    git_pull_args: list[str] = field(default_factory=lambda: ["pull", "--autostash"])


@dataclass
class LauncherConfig:
    base_dir: Path
    config_path: Path
    scan_dirs: list[Path]
    games: list[Path]
    sort_by: str = "order"
    ui: UIConfig = field(default_factory=UIConfig)
    input: InputConfig = field(default_factory=InputConfig)
    operator: OperatorConfig = field(default_factory=OperatorConfig)


def _resolve_path(raw: str, base_dir: Path) -> Path:
    expanded = os.path.expanduser(str(raw))
    p = Path(expanded)
    if not p.is_absolute():
        p = base_dir / p
    return p.resolve()


def parse_resolution(value: str, fallback: tuple[int, int] = (1280, 720)) -> tuple[int, int]:
    try:
        parts = str(value).lower().strip().split("x")
        if len(parts) != 2:
            return fallback
        w, h = int(parts[0]), int(parts[1])
        if w < 320 or h < 240:
            return fallback
        return (w, h)
    except (ValueError, TypeError):
        return fallback


def _as_int_list(val: Any, default: list[int]) -> list[int]:
    if not isinstance(val, list):
        return list(default)
    out: list[int] = []
    for item in val:
        try:
            out.append(int(item))
        except (ValueError, TypeError):
            continue
    return out or list(default)


def load_config(config_path: str | Path | None = None, base_dir: str | Path | None = None) -> LauncherConfig:
    resolved_base = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parent.parent
    cfg_file = Path(config_path).resolve() if config_path else (resolved_base / "launcher.yaml")

    raw: dict[str, Any] = {}
    if cfg_file.is_file():
        with cfg_file.open("r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
            if isinstance(loaded, dict):
                raw = loaded

    raw_scan = raw.get("scan_dirs")
    if isinstance(raw_scan, list):
        scan_dirs = [_resolve_path(p, resolved_base) for p in raw_scan if p]
    else:
        scan_dirs = [_resolve_path("..", resolved_base)]

    raw_games = raw.get("games")
    if isinstance(raw_games, list):
        games = [_resolve_path(p, resolved_base) for p in raw_games if p]
    else:
        games = []

    sort_by = str(raw.get("sort_by", "order")).lower()
    if sort_by not in ("order", "title", "year"):
        sort_by = "order"

    raw_ui = raw.get("ui") if isinstance(raw.get("ui"), dict) else {}
    ui = UIConfig(
        title=str(raw_ui.get("title", "ARKADKABINETT")),
        subtitle=str(raw_ui.get("subtitle", "VÄLJ SPEL")),
        default_resolution=str(raw_ui.get("default_resolution", "1280x720")),
        fullscreen=bool(raw_ui.get("fullscreen", raw_ui.get("fullscreen_in_arcade", True))),
        scanlines=bool(raw_ui.get("scanlines", True)),
        carousel_wrap=bool(raw_ui.get("carousel_wrap", True)),
        show_fps=bool(raw_ui.get("show_fps", False)),
    )

    raw_input = raw.get("input") if isinstance(raw.get("input"), dict) else {}
    raw_btns = raw_input.get("arcade_buttons") if isinstance(raw_input.get("arcade_buttons"), dict) else {}
    input_cfg = InputConfig(
        deadzone=float(raw_input.get("deadzone", 0.45)),
        repeat_delay_ms=int(raw_input.get("repeat_delay_ms", 350)),
        repeat_interval_ms=int(raw_input.get("repeat_interval_ms", 110)),
        confirm_buttons=_as_int_list(raw_btns.get("confirm"), [0, 6]),
        back_buttons=_as_int_list(raw_btns.get("back"), [2, 7]),
        info_buttons=_as_int_list(raw_btns.get("info"), [1]),
    )

    raw_op = raw.get("operator") if isinstance(raw.get("operator"), dict) else {}
    seq_raw = raw_op.get("secret_sequence")
    if isinstance(seq_raw, list) and seq_raw:
        secret_seq = [str(s).upper() for s in seq_raw]
    else:
        secret_seq = ["UP", "UP", "DOWN", "DOWN", "LEFT", "RIGHT", "CONFIRM"]
    pull_raw = raw_op.get("git_pull_args")
    git_pull_args = [str(a) for a in pull_raw] if isinstance(pull_raw, list) and pull_raw else ["pull", "--autostash"]

    operator = OperatorConfig(
        secret_sequence=secret_seq,
        allow_shutdown=bool(raw_op.get("allow_shutdown", True)),
        git_pull_args=git_pull_args,
    )

    return LauncherConfig(
        base_dir=resolved_base,
        config_path=cfg_file,
        scan_dirs=scan_dirs,
        games=games,
        sort_by=sort_by,
        ui=ui,
        input=input_cfg,
        operator=operator,
    )
