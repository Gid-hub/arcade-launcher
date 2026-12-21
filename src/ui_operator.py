from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import time

import pygame

from .config import LauncherConfig
from .discovery import GameEntry
from .highscores import reset_highscores
from .input_handler import (
    ACTION_BACK,
    ACTION_CONFIRM,
    ACTION_DOWN,
    ACTION_UP,
    InputHandler,
)
from .ui_theme import (
    NEON_CYAN,
    NEON_GOLD,
    NEON_GREEN,
    NEON_MAGENTA,
    NEON_RED,
    PANEL_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    FontBook,
    draw_panel,
    wrap_text,
)


def get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.2)
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def get_cpu_temp() -> str:
    thermal = Path("/sys/class/thermal/thermal_zone0/temp")
    if thermal.is_file():
        try:
            raw = thermal.read_text(encoding="utf-8").strip()
            return f"{int(raw) / 1000.0:.1f} °C"
        except Exception:
            pass
    return "N/A"


class OperatorMenu:
    """Hidden operator menu for IP info, git pull updates, reload, and Pi power."""

    def __init__(self, config: LauncherConfig) -> None:
        self.config = config
        self.active = False
        self.selected = 0
        self.subview = "main"  # main | reset_hs
        self.hs_selected = 0
        self.confirm_action: str | None = None
        self.confirm_game: GameEntry | None = None
        self.status_lines: list[tuple[str, tuple[int, int, int]]] = []
        self.should_quit_launcher = False
        self.should_reload_games = False

        self._items = [
            ("update_git", "UPPDATERA ALLA SPEL (git pull)"),
            ("reload", "LADDA OM SPELLISTA"),
            ("reset_hs", "NOLLSTÄLL HIGHSCORE (VÄLJ SPEL)"),
            ("reboot", "STARTA OM RASPBERRY PI"),
            ("shutdown", "STÄNG AV RASPBERRY PI"),
            ("exit", "AVSLUTA LAUNCHER"),
            ("close", "TILLBAKA TILL MENY"),
        ]

    def open(self) -> None:
        self.active = True
        self.selected = 0
        self.subview = "main"
        self.hs_selected = 0
        self.confirm_action = None
        self.confirm_game = None
        self.status_lines = []

    def close(self) -> None:
        self.active = False
        self.subview = "main"
        self.confirm_action = None
        self.confirm_game = None

    @staticmethod
    def _hs_games(games: list[GameEntry]) -> list[GameEntry]:
        return [g for g in games if g.highscores_cfg and g.highscores_cfg.get("path")]

    def handle_actions(
        self,
        actions: list[str],
        games: list[GameEntry],
    ) -> None:
        for act in actions:
            if self.confirm_action is not None:
                if act == ACTION_CONFIRM:
                    if self.confirm_action == "reset_hs" and self.confirm_game is not None:
                        ok, msg = reset_highscores(self.confirm_game)
                        col = NEON_GREEN if ok else NEON_RED
                        self.status_lines = [(f"{self.confirm_game.title}: {msg}", col)]
                        self.should_reload_games = True
                        self.subview = "main"
                    else:
                        self._execute_power_action(self.confirm_action)
                    self.confirm_action = None
                    self.confirm_game = None
                elif act == ACTION_BACK:
                    self.confirm_action = None
                    self.confirm_game = None
                continue

            if self.subview == "reset_hs":
                hs_games = self._hs_games(games)
                total = len(hs_games) + 1  # +1 for TILLBAKA
                if act == ACTION_UP:
                    self.hs_selected = (self.hs_selected - 1) % total
                elif act == ACTION_DOWN:
                    self.hs_selected = (self.hs_selected + 1) % total
                elif act == ACTION_BACK:
                    self.subview = "main"
                elif act == ACTION_CONFIRM:
                    if self.hs_selected >= len(hs_games):
                        self.subview = "main"
                    else:
                        self.confirm_game = hs_games[self.hs_selected]
                        self.confirm_action = "reset_hs"
                continue

            if act == ACTION_UP:
                self.selected = (self.selected - 1) % len(self._items)
            elif act == ACTION_DOWN:
                self.selected = (self.selected + 1) % len(self._items)
            elif act == ACTION_BACK:
                self.close()
                return
            elif act == ACTION_CONFIRM:
                key, _ = self._items[self.selected]
                if key == "close":
                    self.close()
                    return
                elif key == "exit":
                    self.should_quit_launcher = True
                    self.close()
                    return
                elif key == "reload":
                    self.should_reload_games = True
                    self.status_lines = [("Spellistan laddas om...", NEON_CYAN)]
                elif key == "reset_hs":
                    hs_games = self._hs_games(games)
                    if not hs_games:
                        self.status_lines = [("Inga spel med highscore-fil hittades.", NEON_GOLD)]
                    else:
                        self.subview = "reset_hs"
                        self.hs_selected = 0
                elif key == "update_git":
                    self._run_git_updates(games)
                    self.should_reload_games = True
                elif key in ("reboot", "shutdown"):
                    self.confirm_action = key

    def _run_git_updates(self, games: list[GameEntry]) -> None:
        targets: list[tuple[str, Path, bool]] = [
            ("arcade-launcher", self.config.base_dir, (self.config.base_dir / ".git").exists())
        ]
        for g in games:
            targets.append((g.title, g.root_dir, g.is_git_repo))

        results: list[tuple[str, tuple[int, int, int]]] = []
        args = ["git", *self.config.operator.git_pull_args]

        for label, path, is_repo in targets:
            if not is_repo:
                results.append((f"{label}: INGEN GIT", TEXT_MUTED))
                continue
            try:
                proc = subprocess.run(
                    args,
                    cwd=str(path),
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                if proc.returncode == 0:
                    out = (proc.stdout or "").strip().splitlines()
                    summary = out[-1] if out else "OK"
                    results.append((f"{label}: OK ({summary})", NEON_GREEN))
                else:
                    err = (proc.stderr or proc.stdout or "").strip().splitlines()
                    msg = err[-1] if err else f"felkod {proc.returncode}"
                    results.append((f"{label}: FEL ({msg})", NEON_RED))
            except Exception as exc:
                results.append((f"{label}: FEL ({exc})", NEON_RED))

        self.status_lines = results[-7:]

    def _execute_power_action(self, action_key: str) -> None:
        if not self.config.operator.allow_shutdown:
            self.status_lines = [("Avstängning avstängd i launcher.yaml.", NEON_GOLD)]
            return
        if os.name == "nt":
            self.status_lines = [(f"Simulerat på Windows: {action_key} (ej utfört).", NEON_GOLD)]
            return

        cmd = ["sudo", "reboot"] if action_key == "reboot" else ["sudo", "shutdown", "-h", "now"]
        try:
            subprocess.Popen(cmd)
            self.status_lines = [(f"Kör {' '.join(cmd)}...", NEON_MAGENTA)]
        except Exception as exc:
            self.status_lines = [(f"Kunde inte köra {action_key}: {exc}", NEON_RED)]

    def draw(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        input_handler: InputHandler,
        elapsed_s: float,
        games: list[GameEntry] | None = None,
    ) -> None:
        w, h = surface.get_size()
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((6, 4, 16, 200))
        surface.blit(dim, (0, 0))

        box_w = min(int(w * 0.84), 1020)
        box_h = min(int(h * 0.88), 660)
        rect = pygame.Rect((w - box_w) // 2, (h - box_h) // 2, box_w, box_h)
        draw_panel(surface, rect, border_color=NEON_MAGENTA, fill_rgba=PANEL_DARK, radius=12)

        x = rect.x + 28
        y = rect.y + 20
        content_w = rect.w - 56
        hdr_title = "NOLLSTÄLL HIGHSCORE // VÄLJ SPEL" if self.subview == "reset_hs" else "OPERATÖRSMENY // SYSTEM"
        title_surf = fonts.h1.render(hdr_title, True, NEON_MAGENTA)
        surface.blit(title_surf, (x, y))

        # System info strip (wrapped if narrow)
        y += title_surf.get_height() + 8
        joy_count = len(input_handler.joysticks)
        info_str = (
            f"VÄRD: {socket.gethostname()}   •   "
            f"IP: {get_local_ip()}   •   "
            f"TEMP: {get_cpu_temp()}   •   "
            f"SPAKAR: {joy_count}"
        )
        for info_ln in wrap_text(info_str, fonts.mono, content_w):
            info_surf = fonts.mono.render(info_ln, True, NEON_CYAN)
            surface.blit(info_surf, (x, y))
            y += info_surf.get_height() + 2

        y += 8
        pygame.draw.line(surface, (110, 40, 150), (x, y), (rect.right - 28, y), 1)
        y += 10

        if self.subview == "reset_hs":
            hs_games = self._hs_games(games or [])
            items = [(g.title, g.highscores_cfg.get("path", "")) for g in hs_games] + [("TILLBAKA", "")]
            sel_idx = min(self.hs_selected, len(items) - 1)
        else:
            items = [(label, "") for _, label in self._items]
            sel_idx = self.selected

        # Menu items
        pulse = 0.5 + 0.5 * abs((elapsed_s * 2.0) % 2.0 - 1.0)
        row_h = max(28, fonts.h2.get_height() + 8)
        for idx, (label, sub_lbl) in enumerate(items):
            is_sel = idx == sel_idx
            row_rect = pygame.Rect(x, y, content_w, row_h)
            if is_sel:
                glow_col = (
                    int(NEON_CYAN[0] * (0.7 + 0.3 * pulse)),
                    int(NEON_CYAN[1] * (0.7 + 0.3 * pulse)),
                    NEON_CYAN[2],
                )
                pygame.draw.rect(surface, (36, 18, 72), row_rect, border_radius=6)
                pygame.draw.rect(surface, glow_col, row_rect, width=2, border_radius=6)
                prefix = "▶ "
                txt_col = TEXT_PRIMARY
            else:
                prefix = "  "
                txt_col = TEXT_SECONDARY

            lbl_surf = fonts.h2.render(prefix + label, True, txt_col)
            surface.blit(lbl_surf, (row_rect.x + 12, row_rect.y + (row_h - lbl_surf.get_height()) // 2))
            if sub_lbl:
                sub_s = fonts.mono_sm.render(str(sub_lbl), True, TEXT_MUTED)
                surface.blit(sub_s, (row_rect.right - sub_s.get_width() - 12, row_rect.y + (row_h - sub_s.get_height()) // 2))
            y += row_h + 4

        # Status output area (wrapped cleanly, no truncation)
        if self.status_lines and self.subview == "main":
            y += 6
            pygame.draw.line(surface, (90, 35, 130), (x, y), (rect.right - 28, y), 1)
            y += 8
            for msg, col in self.status_lines:
                for wln in wrap_text(msg, fonts.mono_sm, content_w):
                    if y + fonts.mono_sm.get_height() > rect.bottom - 38:
                        break
                    s = fonts.mono_sm.render(wln, True, col)
                    surface.blit(s, (x, y))
                    y += s.get_height() + 3

        # Confirmation modal if active (wrapped cleanly, no truncation)
        if self.confirm_action is not None:
            cw = min(680, rect.w - 48)
            if self.confirm_action == "reset_hs" and self.confirm_game is not None:
                prompt = f"NOLLSTÄLL HIGHSCORE FÖR {self.confirm_game.title}?"
            else:
                verb = "STARTA OM" if self.confirm_action == "reboot" else "STÄNG AV"
                prompt = f"BEKRÄFTA: {verb} RASPBERRY PI?"
            prompt_lines = wrap_text(prompt, fonts.h2, cw - 48)
            ch = 110 + len(prompt_lines) * (fonts.h2.get_height() + 6)
            crect = pygame.Rect(rect.centerx - cw // 2, rect.centery - ch // 2, cw, ch)
            draw_panel(surface, crect, border_color=NEON_RED, fill_rgba=(18, 6, 28, 248), radius=10)
            py = crect.y + 28
            for pln in prompt_lines:
                t1 = fonts.h2.render(pln, True, NEON_RED)
                surface.blit(t1, (crect.centerx - t1.get_width() // 2, py))
                py += fonts.h2.get_height() + 6
            t2 = fonts.body.render("K1 / ENTER = Bekräfta   •   K8 / ESC = Avbryt", True, TEXT_PRIMARY)
            surface.blit(t2, (crect.centerx - t2.get_width() // 2, crect.bottom - t2.get_height() - 24))

        # Footer
        foot = fonts.small.render(
            f"↑/↓ Välj   •   K1/ENTER Utför   •   K8/ESC Stäng   •   {time.strftime('%H:%M:%S')}",
            True,
            TEXT_MUTED,
        )
        surface.blit(foot, (x, rect.bottom - foot.get_height() - 14))
