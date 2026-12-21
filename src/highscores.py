from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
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


def reset_highscores(game: GameEntry) -> tuple[bool, str]:
    """Reset a game's highscore file (via git checkout if tracked, else empty JSON)."""
    cfg = game.highscores_cfg
    if not cfg or not cfg.get("path"):
        return False, "Spelet har ingen konfigurerad highscore-fil."

    rel_str = str(cfg["path"])
    raw_path = Path(rel_str)
    hs_path = raw_path if raw_path.is_absolute() else (game.root_dir / raw_path)

    if game.is_git_repo and not raw_path.is_absolute():
        try:
            proc = subprocess.run(
                ["git", "checkout", "--", rel_str],
                cwd=str(game.root_dir),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0:
                return True, "Återställd till standard (git)."
        except Exception:
            pass

    fmt = str(cfg.get("format", "list")).lower()
    if fmt == "chicago_dual":
        empty_data: Any = {"solo": [], "coop": []}
    elif fmt == "json_key":
        key = str(cfg.get("key", "scores"))
        empty_data = {key: []}
    else:
        empty_data = []

    try:
        hs_path.parent.mkdir(parents=True, exist_ok=True)
        hs_path.write_text(json.dumps(empty_data, indent=2, ensure_ascii=False), encoding="utf-8")
        return True, "Nollställd."
    except Exception as exc:
        return False, f"Fel vid skrivning: {exc}"
