from __future__ import annotations

import os
from pathlib import Path
import re
import socket
import subprocess
import threading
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
        self.should_restart_launcher = False
        self.should_reload_games = False

        # Throttled system info cache (2 Hz temp, 0.2 Hz IP)
        self._cached_temp = "N/A"
        self._last_temp_t = 0.0
        self._cached_ip = ""
        self._last_ip_t = 0.0

        # Background git pull progress state
        self._lock = threading.Lock()
        self.updating = False
        self.update_total = 0
        self.update_done = 0
        self.update_repo = ""
        self.update_sub_pct = 0.0
        self.update_live_line = ""
        self.update_recent: list[tuple[str, tuple[int, int, int]]] = []

        self._items = [
            ("update_git", "UPPDATERA ALLA SPEL (git pull)"),
            ("reload", "LADDA OM SPELLISTA"),
            ("reset_hs", "NOLLSTÄLL HIGHSCORE (VÄLJ SPEL)"),
            ("restart_launcher", "STARTA OM LAUNCHER"),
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
        self._last_temp_t = 0.0
        self._last_ip_t = 0.0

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
        with self._lock:
            if self.updating:
                return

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
                elif key == "restart_launcher":
                    self.should_restart_launcher = True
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
                    self._start_git_updates(games)
                elif key in ("reboot", "shutdown"):
                    self.confirm_action = key

    def _start_git_updates(self, games: list[GameEntry]) -> None:
        targets: list[tuple[str, Path, bool]] = [
            ("arcade-launcher", self.config.base_dir, (self.config.base_dir / ".git").exists())
        ]
        for g in games:
            targets.append((g.title, g.root_dir, g.is_git_repo))

        with self._lock:
            self.updating = True
            self.update_total = len(targets)
            self.update_done = 0
            self.update_repo = targets[0][0] if targets else ""
            self.update_sub_pct = 0.0
            self.update_live_line = "Förbereder uppdatering..."
            self.update_recent = []

        t = threading.Thread(target=self._git_worker, args=(targets,), daemon=True)
        t.start()

    def _git_worker(self, targets: list[tuple[str, Path, bool]]) -> None:
        results: list[tuple[str, tuple[int, int, int]]] = []
        args = ["git", *self.config.operator.git_pull_args, "--progress", "--stat"]

        for idx, (label, path, is_repo) in enumerate(targets):
            with self._lock:
                self.update_done = idx
                self.update_repo = label
                self.update_sub_pct = 0.0
                self.update_live_line = "Kontrollerar git-repo..."

            if not is_repo:
                results.append((f"{label}: INGEN GIT", TEXT_MUTED))
                with self._lock:
                    self.update_recent.append((f"{label}: INGEN GIT", TEXT_MUTED))
                    self.update_recent = self.update_recent[-6:]
                continue

            last_line = ""
            rc = 1
            try:
                proc = subprocess.Popen(
                    args,
                    cwd=str(path),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    bufsize=0,
                )
                buf = b""
                assert proc.stdout is not None
                while True:
                    chunk = proc.stdout.read(128)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf or b"\r" in buf:
                        sep_pos = min(
                            buf.find(b"\n") if b"\n" in buf else len(buf),
                            buf.find(b"\r") if b"\r" in buf else len(buf),
                        )
                        raw_line = buf[:sep_pos]
                        buf = buf[sep_pos + 1 :]
                        text_ln = raw_line.decode("utf-8", errors="replace").strip()
                        if not text_ln:
                            continue
                        last_line = text_ln
                        pct_m = re.search(r"(\d+)%", text_ln)
                        with self._lock:
                            self.update_live_line = text_ln
                            if pct_m:
                                self.update_sub_pct = min(0.95, int(pct_m.group(1)) / 100.0)
                            if "|" in text_ln or "Fast-forward" in text_ln or "Already up to date" in text_ln:
                                self.update_recent.append((f"[{label}] {text_ln}", NEON_CYAN))
                                self.update_recent = self.update_recent[-6:]
                rc = proc.wait(timeout=10)
            except Exception as exc:
                last_line = str(exc)
                rc = 1

            if rc == 0:
                summary = last_line or "OK"
                res = (f"{label}: OK ({summary})", NEON_GREEN)
            else:
                res = (f"{label}: FEL ({last_line or f'felkod {rc}'})", NEON_RED)
            results.append(res)
            with self._lock:
                self.update_recent.append(res)
                self.update_recent = self.update_recent[-6:]

        with self._lock:
            self.update_done = len(targets)
            self.update_sub_pct = 1.0
            self.status_lines = results[-7:]
            self.should_reload_games = True
            self.updating = False

    def _execute_power_action(self, action_key: str) -> None:
        if not self.config.operator.allow_shutdown:
            self.status_lines = [("Avstängning avstängd i launcher.yaml.", NEON_GOLD)]
            return
        if os.name == "nt":
            self.status_lines = [(f"Simulerat på Windows: {action_key} (ej utfört).", NEON_GOLD)]
            return

        if action_key == "reboot":
            candidates = [
                ["systemctl", "reboot"],
                ["sudo", "-n", "systemctl", "reboot"],
                ["sudo", "-n", "reboot"],
            ]
            ok_msg = "Startar om Raspberry Pi..."
        else:
            candidates = [
                ["systemctl", "poweroff"],
                ["sudo", "-n", "systemctl", "poweroff"],
                ["sudo", "-n", "shutdown", "-h", "now"],
            ]
            ok_msg = "Stänger av Raspberry Pi..."

        last_err = ""
        for cmd in candidates:
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if proc.returncode == 0:
                    self.status_lines = [(ok_msg, NEON_MAGENTA)]
                    return
                err_txt = (proc.stderr or proc.stdout or "").strip()
                if err_txt:
                    last_err = err_txt.splitlines()[-1]
            except Exception as exc:
                last_err = str(exc)

        self.status_lines = [
            (f"Kunde inte köra {action_key}: {last_err or 'saknar behörighet'}", NEON_RED),
            ("Tips: lägg till NOPASSWD för /sbin/shutdown & /sbin/reboot i sudoers.", NEON_GOLD),
        ]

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

        # System info strip (throttled: temp @ 2 Hz, IP @ every 5s)
        now_t = time.monotonic()
        if now_t - self._last_temp_t >= 0.5:
            self._cached_temp = get_cpu_temp()
            self._last_temp_t = now_t
        if not self._cached_ip or (now_t - self._last_ip_t >= 5.0):
            self._cached_ip = get_local_ip()
            self._last_ip_t = now_t

        y += title_surf.get_height() + 8
        joy_count = len(input_handler.joysticks)
        info_str = (
            f"VÄRD: {socket.gethostname()}   •   "
            f"IP: {self._cached_ip}   •   "
            f"TEMP: {self._cached_temp}   •   "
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

        # Live git pull progress modal if updating
        with self._lock:
            is_updating = self.updating
            u_total = max(1, self.update_total)
            u_done = self.update_done
            u_repo = self.update_repo
            u_sub = self.update_sub_pct
            u_live = self.update_live_line
            u_recent = list(self.update_recent)

        if is_updating:
            pw = min(760, rect.w - 48)
            ph = min(360, rect.h - 48)
            prect = pygame.Rect(rect.centerx - pw // 2, rect.centery - ph // 2, pw, ph)
            draw_panel(surface, prect, border_color=NEON_CYAN, fill_rgba=(14, 8, 30, 248), radius=10)

            px = prect.x + 24
            py = prect.y + 20
            pcw = prect.w - 48
            cur_num = min(u_total, u_done + 1)
            pct = min(1.0, max(0.0, (u_done + u_sub) / u_total))

            hdr_s = fonts.h2.render(f"UPPDATERAR SPEL... [{cur_num}/{u_total}]", True, NEON_CYAN)
            surface.blit(hdr_s, (px, py))
            py += hdr_s.get_height() + 6

            repo_s = fonts.body.render(f"AKTUELLT SPEL: {u_repo}", True, NEON_GOLD)
            surface.blit(repo_s, (px, py))
            py += repo_s.get_height() + 12

            # Progress bar
            bar_h = 24
            bar_rect = pygame.Rect(px, py, pcw, bar_h)
            pygame.draw.rect(surface, (28, 16, 54), bar_rect, border_radius=6)
            fill_w = max(8 if pct > 0 else 0, int((pcw - 4) * pct))
            if fill_w > 0:
                pygame.draw.rect(surface, NEON_MAGENTA, (px + 2, py + 2, fill_w, bar_h - 4), border_radius=4)
            pygame.draw.rect(surface, NEON_CYAN, bar_rect, width=2, border_radius=6)
            pct_s = fonts.mono_sm.render(f"{int(pct * 100)}%", True, TEXT_PRIMARY)
            surface.blit(pct_s, (bar_rect.centerx - pct_s.get_width() // 2, bar_rect.centery - pct_s.get_height() // 2))
            py += bar_h + 12

            # Current live git output / file sync line
            for wln in wrap_text(u_live or "Synkar...", fonts.mono_sm, pcw)[:2]:
                ls = fonts.mono_sm.render(wln, True, TEXT_PRIMARY)
                surface.blit(ls, (px, py))
                py += ls.get_height() + 3

            if u_recent:
                py += 6
                pygame.draw.line(surface, (80, 35, 120), (px, py), (prect.right - 24, py), 1)
                py += 8
                for msg, col in u_recent:
                    for wln in wrap_text(msg, fonts.mono_sm, pcw):
                        if py + fonts.mono_sm.get_height() > prect.bottom - 16:
                            break
                        rs = fonts.mono_sm.render(wln, True, col)
                        surface.blit(rs, (px, py))
                        py += rs.get_height() + 2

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
