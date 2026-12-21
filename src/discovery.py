from __future__ import annotations

from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import shlex
from typing import Any

import yaml

from .config import LauncherConfig

logger = logging.getLogger(__name__)


@dataclass
class GameEntry:
    id: str
    root_dir: Path
    yaml_path: Path
    title: str
    tagline: str = ""
    description: str = ""
    genre: str = ""
    year: int | None = None
    version: str = ""
    order: int = 100
    cover_path: Path | None = None
    screenshot_paths: list[Path] = field(default_factory=list)
    accent_color: tuple[int, int, int] = (0, 240, 255)
    players_min: int = 1
    players_max: int = 1
    badges: list[str] = field(default_factory=list)
    controls: list[str] = field(default_factory=list)
    launch: list[str] = field(default_factory=list)
    pass_display_args: bool = True
    highscores_cfg: dict[str, Any] = field(default_factory=dict)
    requirements: dict[str, Any] = field(default_factory=dict)
    is_git_repo: bool = False


def parse_hex_color(value: str | None, fallback: tuple[int, int, int] = (0, 240, 255)) -> tuple[int, int, int]:
    if not value:
        return fallback
    s = str(value).strip().lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def _resolve_game_file(root_dir: Path, raw_path: str | None) -> Path | None:
    if not raw_path:
        return None
    p = Path(str(raw_path))
    if not p.is_absolute():
        p = root_dir / p
    p = p.resolve()
    return p if p.is_file() else None


def _auto_detect_cover(root_dir: Path) -> Path | None:
    candidates = (
        "cover.png",
        "cover.jpg",
        "cover.jpeg",
        "assets/cover.png",
        "assets/cover.jpg",
        "assets/cover.jpeg",
    )
    for rel in candidates:
        p = (root_dir / rel).resolve()
        if p.is_file():
            return p
    return None


def _as_str_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x) for x in val if x is not None]
    return []


def _load_game_yaml(yaml_path: Path) -> GameEntry | None:
    root_dir = yaml_path.parent.resolve()
    try:
        with yaml_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except Exception as exc:
        logger.warning("Kunde inte läsa %s: %s", yaml_path, exc)
        return None

    if not isinstance(data, dict):
        logger.warning("Ogiltigt format i %s (förväntade YAML-objekt).", yaml_path)
        return None

    title = str(data.get("title") or root_dir.name).strip()
    game_id = str(data.get("id") or root_dir.name).strip()

    year_val = data.get("year")
    try:
        year = int(year_val) if year_val is not None else None
    except (ValueError, TypeError):
        year = None

    order_val = data.get("order", 100)
    try:
        order = int(order_val)
    except (ValueError, TypeError):
        order = 100

    raw_cover = data.get("cover")
    cover_path = _resolve_game_file(root_dir, raw_cover) if raw_cover else _auto_detect_cover(root_dir)
    screenshots: list[Path] = []
    for raw_shot in _as_str_list(data.get("screenshots")):
        resolved = _resolve_game_file(root_dir, raw_shot)
        if resolved is not None:
            screenshots.append(resolved)

    players_raw = data.get("players") if isinstance(data.get("players"), dict) else {}
    try:
        p_min = int(players_raw.get("min", 1))
    except (ValueError, TypeError):
        p_min = 1
    try:
        p_max = int(players_raw.get("max", p_min))
    except (ValueError, TypeError):
        p_max = p_min

    ctrl_raw = data.get("controls")
    if isinstance(ctrl_raw, list):
        controls = _as_str_list(ctrl_raw)
    elif isinstance(ctrl_raw, dict):
        controls = _as_str_list(ctrl_raw.get("arcade"))
    else:
        controls = []

    hs_raw = data.get("highscores") if isinstance(data.get("highscores"), dict) else {}
    req_raw = data.get("requirements") if isinstance(data.get("requirements"), dict) else {}

    launch_val = data.get("launch")
    launch: list[str] = []
    pass_display_args = bool(data.get("pass_display_args", True))

    if isinstance(launch_val, str) and launch_val.strip():
        launch = shlex.split(launch_val.strip())
    elif isinstance(launch_val, list):
        launch = _as_str_list(launch_val)
    elif isinstance(launch_val, dict):
        launch = _as_str_list(launch_val.get("command") or launch_val.get("arcade"))
        if "pass_display_args" in launch_val:
            pass_display_args = bool(launch_val.get("pass_display_args", True))

    if not launch and (root_dir / "main.sh").is_file():
        launch = ["./main.sh", "--arcade"]

    return GameEntry(
        id=game_id,
        root_dir=root_dir,
        yaml_path=yaml_path.resolve(),
        title=title,
        tagline=str(data.get("tagline") or "").strip(),
        description=" ".join(str(data.get("description") or "").split()),
        genre=str(data.get("genre") or "").strip(),
        year=year,
        version=str(data.get("version") or "").strip(),
        order=order,
        cover_path=cover_path,
        screenshot_paths=screenshots,
        accent_color=parse_hex_color(data.get("accent_color")),
        players_min=p_min,
        players_max=p_max,
        badges=_as_str_list(data.get("badges")),
        controls=controls,
        launch=launch,
        pass_display_args=pass_display_args,
        highscores_cfg=dict(hs_raw),
        requirements=dict(req_raw),
        is_git_repo=(root_dir / ".git").exists(),
    )


def discover_games(config: LauncherConfig) -> list[GameEntry]:
    candidate_yamls: list[Path] = []

    for scan_dir in config.scan_dirs:
        if not scan_dir.is_dir():
            continue
        try:
            for entry in sorted(scan_dir.iterdir(), key=lambda p: p.name.lower()):
                if entry.is_dir():
                    yml = entry / "game.yaml"
                    if yml.is_file():
                        candidate_yamls.append(yml)
        except OSError as exc:
            logger.warning("Kunde inte skanna %s: %s", scan_dir, exc)

    for explicit_dir in config.games:
        yml = explicit_dir / "game.yaml"
        if yml.is_file():
            candidate_yamls.append(yml)

    seen_roots: set[str] = set()
    games: list[GameEntry] = []

    for yml in candidate_yamls:
        real_root = os.path.realpath(yml.parent)
        if real_root == os.path.realpath(config.base_dir):
            continue
        if real_root in seen_roots:
            continue
        seen_roots.add(real_root)

        game = _load_game_yaml(yml)
        if game is not None:
            games.append(game)

    if config.sort_by == "title":
        games.sort(key=lambda g: g.title.lower())
    elif config.sort_by == "year":
        games.sort(key=lambda g: (g.year or 9999, g.title.lower()))
    else:
        games.sort(key=lambda g: (g.order, g.title.lower()))

    return games
