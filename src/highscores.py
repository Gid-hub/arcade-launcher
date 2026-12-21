from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from .discovery import GameEntry


@dataclass
class ScoreBoard:
    label: str
    entries: list[dict[str, Any]]


def _normalize_entries(raw_list: Any, limit: int) -> list[dict[str, Any]]:
    if not isinstance(raw_list, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_list[:limit]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "???")).strip() or "???"
        try:
            score = int(item.get("score", 0))
        except (ValueError, TypeError):
            score = 0
        entry: dict[str, Any] = {"name": name, "score": score}
        if "level" in item and item["level"] is not None:
            entry["level"] = item["level"]
        out.append(entry)
    return out


def load_highscores(game: GameEntry) -> list[ScoreBoard]:
    cfg = game.highscores_cfg
    if not cfg or not cfg.get("path"):
        return []

    raw_path = Path(str(cfg["path"]))
    hs_path = raw_path if raw_path.is_absolute() else (game.root_dir / raw_path)
    if not hs_path.is_file():
        return []

    try:
        with hs_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []

    fmt = str(cfg.get("format", "list")).lower()
    try:
        limit = max(1, int(cfg.get("max_entries", 5)))
    except (ValueError, TypeError):
        limit = 5

    if fmt == "chicago_dual" and isinstance(data, dict):
        boards: list[ScoreBoard] = []
        solo = _normalize_entries(data.get("solo"), limit)
        coop = _normalize_entries(data.get("coop"), limit)
        if solo:
            boards.append(ScoreBoard(label="SOLO", entries=solo))
        if coop:
            boards.append(ScoreBoard(label="CO-OP", entries=coop))
        return boards

    if fmt == "json_key" and isinstance(data, dict):
        key = str(cfg.get("key", "scores"))
        entries = _normalize_entries(data.get(key), limit)
        return [ScoreBoard(label=key.upper(), entries=entries)] if entries else []

    if isinstance(data, list):
        entries = _normalize_entries(data, limit)
        return [ScoreBoard(label="TOPPREKORD", entries=entries)] if entries else []

    return []
