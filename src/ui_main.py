from __future__ import annotations

import time
import pygame

from .config import LauncherConfig
from .discovery import GameEntry
from .highscores import ScoreBoard, load_highscores
from .input_handler import InputHandler
from .requirements import check_requirements
from .runner import LaunchResult
from .ui_operator import get_local_ip
from .ui_theme import (
    NEON_CYAN,
    NEON_GOLD,
    NEON_GREEN,
    NEON_MAGENTA,
    NEON_RED,
    NEON_VIOLET,
    PANEL_BG,
    PANEL_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    FontBook,
    ImageCache,
    SynthwaveBackdrop,
    draw_badge,
    draw_panel,
    wrap_text,
)


class LauncherUI:
    """Retrowave / Synthwave main carousel and overlays."""

    def __init__(self, config: LauncherConfig) -> None:
        self.config = config
        self.images = ImageCache()

        self.selected_index = 0
        self.scroll_pos = 0.0
        self.show_screenshots = False
        self.screenshot_index = 0
        self.show_help = False
        self.crash_info: LaunchResult | None = None
        self.req_warning: list[str] | None = None
        self.launching_title: str | None = None

        self._cached_ip = get_local_ip()
        self._last_ip_check = time.monotonic()
        self._highscores_cache: dict[str, list[ScoreBoard]] = {}

    def refresh_highscores(self, games: list[GameEntry]) -> None:
        self._highscores_cache.clear()
        for g in games:
            self._highscores_cache[g.id] = load_highscores(g)

    def move_selection(self, delta: int, count: int) -> bool:
        if count <= 0:
            return False
        old = self.selected_index
        if self.config.ui.carousel_wrap:
            self.selected_index = (self.selected_index + delta) % count
        else:
            self.selected_index = max(0, min(count - 1, self.selected_index + delta))
        if self.selected_index != old:
            self.show_screenshots = False
            self.screenshot_index = 0
            return True
        return False

    def current_game(self, games: list[GameEntry]) -> GameEntry | None:
        if not games:
            return None
        self.selected_index = max(0, min(len(games) - 1, self.selected_index))
        return games[self.selected_index]

    def draw(
        self,
        surface: pygame.Surface,
        backdrop: SynthwaveBackdrop,
        fonts: FontBook,
        games: list[GameEntry],
        input_handler: InputHandler,
        elapsed_s: float,
        fps: float = 0.0,
    ) -> None:
        if time.monotonic() - self._last_ip_check > 15.0:
            self._cached_ip = get_local_ip()
            self._last_ip_check = time.monotonic()

        # Smooth carousel interpolation
        target = float(self.selected_index)
        self.scroll_pos += (target - self.scroll_pos) * 0.22
        if abs(target - self.scroll_pos) < 0.01:
            self.scroll_pos = target

        backdrop.draw(surface, elapsed_s)
        w, h = surface.get_size()
        pad = max(18, int(w * 0.022))

        header_h = self._draw_header(surface, fonts, games, input_handler, w, pad, fps)
        footer_h = max(34, fonts.small.get_height() + 14)

        body_top = header_h + 10
        body_h = h - body_top - footer_h - 10

        if not games:
            self._draw_empty_state(surface, fonts, pad, body_top, w - pad * 2, body_h)
        else:
            game = games[self.selected_index]
            self._draw_main_content(
                surface,
                fonts,
                games,
                game,
                pad,
                body_top,
                w - pad * 2,
                body_h,
                elapsed_s,
                len(input_handler.joysticks),
            )

        self._draw_footer(surface, fonts, w, h, footer_h, pad)

        if self.show_help:
            self._draw_help_overlay(surface, fonts, w, h)
        elif self.req_warning is not None:
            self._draw_requirements_overlay(surface, fonts, w, h, self.req_warning)
        elif self.crash_info is not None:
            self._draw_crash_overlay(surface, fonts, w, h, self.crash_info)
        elif self.launching_title is not None:
            self._draw_launching_overlay(surface, fonts, w, h, self.launching_title)

        backdrop.draw_scanlines(surface)

    def _draw_header(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        games: list[GameEntry],
        input_handler: InputHandler,
        w: int,
        pad: int,
        fps: float,
    ) -> int:
        header_h = max(52, fonts.title.get_height() + 16)
        bar = pygame.Surface((w, header_h), pygame.SRCALPHA)
        bar.fill((12, 6, 28, 195))
        surface.blit(bar, (0, 0))
        pygame.draw.line(surface, NEON_CYAN, (0, header_h - 1), (w, header_h - 1), 2)

        # Left: Title + subtitle
        title_surf = fonts.title.render(self.config.ui.title, True, NEON_MAGENTA)
        surface.blit(title_surf, (pad, (header_h - title_surf.get_height()) // 2))

        sub_x = pad + title_surf.get_width() + 16
        sub_surf = fonts.h2.render(self.config.ui.subtitle, True, NEON_CYAN)
        surface.blit(sub_surf, (sub_x, (header_h - sub_surf.get_height()) // 2 + 2))

        # Right: counter, joystick badge, IP, clock
        idx_str = f"[{self.selected_index + 1}/{len(games)}]" if games else "[0/0]"
        joy_n = len(input_handler.joysticks)
        joy_str = f"SPAK:{joy_n}"
        clock_str = time.strftime("%H:%M")
        fps_str = f" • {fps:.0f} FPS" if self.config.ui.show_fps else ""
        right_str = f"{idx_str}  •  {joy_str}  •  {self._cached_ip}  •  {clock_str}{fps_str}"
        right_surf = fonts.mono.render(right_str, True, TEXT_SECONDARY)
        surface.blit(right_surf, (w - pad - right_surf.get_width(), (header_h - right_surf.get_height()) // 2))
        return header_h

    def _draw_main_content(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        games: list[GameEntry],
        game: GameEntry,
        x: int,
        y: int,
        w: int,
        h: int,
        elapsed_s: float,
        joy_count: int = 0,
    ) -> None:
        strip_h = max(78, int(h * 0.17))
        upper_h = h - strip_h - 14

        left_w = max(240, min(int(w * 0.34), int(upper_h * 0.85)))
        right_x = x + left_w + 22
        right_w = w - left_w - 22

        # Left: Cover art card
        cover_rect = pygame.Rect(x, y, left_w, upper_h)
        accent = game.accent_color or NEON_CYAN
        draw_panel(surface, cover_rect, border_color=accent, fill_rgba=PANEL_DARK, radius=12)

        inner_pad = 10
        img_size = (cover_rect.w - inner_pad * 2, cover_rect.h - inner_pad * 2)
        if self.show_screenshots and game.screenshot_paths:
            shot_path = game.screenshot_paths[self.screenshot_index % len(game.screenshot_paths)]
            cover_surf = self.images.get_image(shot_path, img_size, game.title, accent)
        else:
            cover_surf = self.images.get_image(game.cover_path, img_size, game.title, accent)
        surface.blit(cover_surf, (cover_rect.x + inner_pad, cover_rect.y + inner_pad))

        # Right: Details panel
        detail_rect = pygame.Rect(right_x, y, right_w, upper_h)
        draw_panel(surface, detail_rect, border_color=NEON_VIOLET, fill_rgba=PANEL_BG, radius=12)

        dx = detail_rect.x + 22
        dy = detail_rect.y + 18
        dw = detail_rect.w - 44

        # Title + version pill
        ver_surf = fonts.mono.render(game.version, True, NEON_GOLD) if game.version else None
        max_title_w = dw - (ver_surf.get_width() + 16 if ver_surf else 0)
        title_text = game.title
        while fonts.h1.size(title_text)[0] > max_title_w and len(title_text) > 4:
            title_text = title_text[:-4] + "..."
        title_surf = fonts.h1.render(title_text, True, TEXT_PRIMARY)
        surface.blit(title_surf, (dx, dy))
        if ver_surf:
            surface.blit(ver_surf, (detail_rect.right - 22 - ver_surf.get_width(), dy + 6))
        dy += title_surf.get_height() + 4

        # Tagline + genre/year
        meta_parts = [p for p in (game.genre, str(game.year) if game.year else "") if p]
        meta_str = " • ".join(meta_parts)
        if game.tagline:
            tag_surf = fonts.body.render(game.tagline, True, NEON_CYAN)
            surface.blit(tag_surf, (dx, dy))
            dy += tag_surf.get_height() + 4
        if meta_str:
            meta_surf = fonts.small.render(meta_str, True, TEXT_MUTED)
            surface.blit(meta_surf, (dx, dy))
            dy += meta_surf.get_height() + 8

        # Badges & unmet requirements
        missing_reqs = check_requirements(game, joy_count, self._cached_ip)
        badges = list(game.badges)
        if not badges and game.players_max > 0:
            p_lbl = f"{game.players_min}-{game.players_max} SPELARE" if game.players_max > game.players_min else f"{game.players_min} SPELARE"
            badges.append(p_lbl)
        if badges or missing_reqs:
            bx = dx
            badge_colors = [NEON_MAGENTA, NEON_CYAN, NEON_GOLD, NEON_GREEN]
            if missing_reqs:
                bw = draw_badge(surface, "KRAV SAKNAS", (bx, dy), fonts.small, NEON_RED)
                bx += bw + 8
            for i, b in enumerate(badges[:5]):
                col = badge_colors[i % len(badge_colors)]
                bw = draw_badge(surface, b, (bx, dy), fonts.small, col)
                bx += bw + 8
                if bx > dx + dw - 80:
                    break
            dy += fonts.small.get_height() + 18

        if missing_reqs:
            warn_txt = fonts.small.render(f"! {missing_reqs[0]}", True, NEON_RED)
            surface.blit(warn_txt, (dx, dy))
            dy += warn_txt.get_height() + 8

        # Description
        if game.description:
            for ln in wrap_text(game.description, fonts.body, dw)[:4]:
                s = fonts.body.render(ln, True, TEXT_SECONDARY)
                surface.blit(s, (dx, dy))
                dy += s.get_height() + 3
            dy += 10

        # Controls section reserved at bottom of detail_rect
        ctrl_list = game.controls
        ctrl_lines = wrap_text("   •   ".join(ctrl_list), fonts.small, dw)[:2] if ctrl_list else []
        ctrl_block_h = (len(ctrl_lines) * (fonts.small.get_height() + 2) + 26) if ctrl_lines else 0

        # Highscores in remaining space above controls
        hs_boards = self._highscores_cache.get(game.id, [])
        hs_bottom = detail_rect.bottom - 14 - ctrl_block_h
        if hs_boards and dy + 54 < hs_bottom:
            board_idx = int(elapsed_s // 5.0) % len(hs_boards)
            board = hs_boards[board_idx]
            pygame.draw.line(surface, (85, 35, 130), (dx, dy), (dx + dw, dy), 1)
            dy += 8
            hdr = f"TOPPREKORD ({board.label})"
            hdr_surf = fonts.h2.render(hdr, True, NEON_GOLD)
            surface.blit(hdr_surf, (dx, dy))
            dy += hdr_surf.get_height() + 6

            for rank, entry in enumerate(board.entries, start=1):
                if dy + fonts.mono.get_height() > hs_bottom:
                    break
                name = str(entry.get("name", "???"))[:18]
                score_val = f"{int(entry.get('score', 0)):,}".replace(",", " ")
                lvl = f" (Kv {entry['level']})" if "level" in entry else ""
                left_txt = fonts.mono.render(f"{rank}. {name}", True, TEXT_PRIMARY)
                right_txt = fonts.mono.render(f"{score_val}{lvl}", True, NEON_CYAN)
                surface.blit(left_txt, (dx, dy))
                surface.blit(right_txt, (dx + dw - right_txt.get_width(), dy))
                dy += fonts.mono.get_height() + 4

        if ctrl_lines:
            cy = detail_rect.bottom - 14 - len(ctrl_lines) * (fonts.small.get_height() + 2) - 18
            pygame.draw.line(surface, (85, 35, 130), (dx, cy), (dx + dw, cy), 1)
            cy += 6
            chdr = fonts.small.render("KONTROLLER:", True, NEON_MAGENTA)
            surface.blit(chdr, (dx, cy))
            cy += chdr.get_height() + 2
            for ln in ctrl_lines:
                cs = fonts.small.render(ln, True, TEXT_SECONDARY)
                surface.blit(cs, (dx, cy))
                cy += cs.get_height() + 2

        # Bottom carousel strip
        strip_y = y + upper_h + 14
        self._draw_carousel_strip(surface, fonts, games, x, strip_y, w, strip_h)

    def _draw_carousel_strip(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        games: list[GameEntry],
        x: int,
        y: int,
        w: int,
        h: int,
    ) -> None:
        strip_rect = pygame.Rect(x, y, w, h)
        draw_panel(surface, strip_rect, border_color=(95, 35, 145), fill_rgba=(12, 6, 26, 185), radius=10, glow=False)

        card_w = min(230, max(160, int(w * 0.20)))
        card_h = h - 16
        gap = 14
        step = card_w + gap
        center_x = x + w // 2

        for idx, g in enumerate(games):
            cx = center_x + int((idx - self.scroll_pos) * step) - card_w // 2
            if cx + card_w < x + 10 or cx > x + w - 10:
                continue
            crect = pygame.Rect(cx, y + 8, card_w, card_h)
            is_sel = idx == self.selected_index
            border = NEON_CYAN if is_sel else (75, 45, 115)
            fill = (32, 16, 66, 235) if is_sel else (18, 10, 38, 200)
            draw_panel(surface, crect, border_color=border, fill_rgba=fill, radius=8, glow=is_sel)

            thumb_h = card_h - 10
            thumb_w = max(32, int(thumb_h * 0.75))
            thumb = self.images.get_image(g.cover_path, (thumb_w, thumb_h), g.title, g.accent_color)
            surface.blit(thumb, (crect.x + 5, crect.y + 5))

            tx = crect.x + thumb_w + 12
            tw = crect.right - tx - 8
            lines = wrap_text(g.title, fonts.small, tw)[:2]
            ty = crect.y + 10
            for ln in lines:
                ts = fonts.small.render(ln, True, TEXT_PRIMARY if is_sel else TEXT_SECONDARY)
                surface.blit(ts, (tx, ty))
                ty += ts.get_height() + 2
            if g.year:
                ys = fonts.mono_sm.render(str(g.year), True, NEON_GOLD if is_sel else TEXT_MUTED)
                surface.blit(ys, (tx, crect.bottom - ys.get_height() - 8))

    def _draw_empty_state(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        x: int,
        y: int,
        w: int,
        h: int,
    ) -> None:
        rect = pygame.Rect(x + int(w * 0.12), y + int(h * 0.18), int(w * 0.76), int(h * 0.54))
        draw_panel(surface, rect, border_color=NEON_MAGENTA, fill_rgba=PANEL_DARK, radius=12)
        t1 = fonts.h1.render("INGA SPEL HITTADES", True, NEON_MAGENTA)
        t2 = fonts.body.render("Lägg till en game.yaml i en spelkatalog eller kontrollera launcher.yaml.", True, TEXT_PRIMARY)
        t3 = fonts.mono.render(f"Konfig: {self.config.config_path}", True, NEON_CYAN)
        surface.blit(t1, (rect.centerx - t1.get_width() // 2, rect.y + 44))
        surface.blit(t2, (rect.centerx - t2.get_width() // 2, rect.y + 106))
        surface.blit(t3, (rect.centerx - t3.get_width() // 2, rect.y + 150))

    def _draw_footer(self, surface: pygame.Surface, fonts: FontBook, w: int, h: int, footer_h: int, pad: int) -> None:
        bar = pygame.Surface((w, footer_h), pygame.SRCALPHA)
        bar.fill((10, 5, 22, 210))
        surface.blit(bar, (0, h - footer_h))
        pygame.draw.line(surface, (110, 35, 160), (0, h - footer_h), (w, h - footer_h), 1)

        legend = "←/→ Byt spel   •   K1 / K7 Starta spel   •   K2 Bilder   •   K8 Hjälp"
        ls = fonts.small.render(legend, True, TEXT_SECONDARY)
        surface.blit(ls, (pad, h - footer_h + (footer_h - ls.get_height()) // 2))

    def _draw_help_overlay(self, surface: pygame.Surface, fonts: FontBook, w: int, h: int) -> None:
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((6, 4, 16, 195))
        surface.blit(dim, (0, 0))
        bw, bh = min(680, w - 60), min(390, h - 60)
        rect = pygame.Rect((w - bw) // 2, (h - bh) // 2, bw, bh)
        draw_panel(surface, rect, border_color=NEON_CYAN, fill_rgba=PANEL_DARK, radius=12)

        x = rect.x + 28
        y = rect.y + 24
        surface.blit(fonts.h1.render("ARKADHJÄLP", True, NEON_CYAN), (x, y))
        y += 52
        lines = [
            "• Bläddra i karusellen med Spak (←/→ eller ↑/↓).",
            "• Tryck K1 eller K7 (SPACE / ENTER) för att starta spelet.",
            "• Tryck K2 (I) för att visa skärmdumpar om spelet har några.",
            "• I spel: K7+K8 samtidigt återgår till launchern.",
            "• Operatörsmeny: ↑ ↑ ↓ ↓ ← → K1 (eller F12 / Ctrl+O).",
        ]
        for ln in lines:
            s = fonts.body.render(ln, True, TEXT_PRIMARY)
            surface.blit(s, (x, y))
            y += s.get_height() + 12

        foot = fonts.small.render("Tryck K1 / K8 / ESC för att stänga", True, NEON_GOLD)
        surface.blit(foot, (x, rect.bottom - foot.get_height() - 18))

    def _draw_crash_overlay(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        w: int,
        h: int,
        result: LaunchResult,
    ) -> None:
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((12, 4, 16, 210))
        surface.blit(dim, (0, 0))
        bw, bh = min(840, w - 60), min(440, h - 60)
        rect = pygame.Rect((w - bw) // 2, (h - bh) // 2, bw, bh)
        draw_panel(surface, rect, border_color=NEON_RED, fill_rgba=PANEL_DARK, radius=12)

        x = rect.x + 28
        y = rect.y + 22
        surface.blit(fonts.h1.render(f"SPELET AVSLUTADES MED FEL (KOD {result.returncode})", True, NEON_RED), (x, y))
        y += 48
        for ln in result.error_tail[-8:]:
            if y + fonts.mono_sm.get_height() > rect.bottom - 60:
                break
            surface.blit(fonts.mono_sm.render(ln[:92], True, TEXT_SECONDARY), (x, y))
            y += fonts.mono_sm.get_height() + 4

        log_s = fonts.mono_sm.render(f"Logg: {result.log_path}", True, NEON_GOLD)
        surface.blit(log_s, (x, rect.bottom - 52))
        foot = fonts.small.render("Tryck valfri knapp (K1 / K8 / ENTER / ESC) för att fortsätta", True, TEXT_PRIMARY)
        surface.blit(foot, (x, rect.bottom - 26))

    def _draw_requirements_overlay(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        w: int,
        h: int,
        missing: list[str],
    ) -> None:
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((12, 4, 16, 205))
        surface.blit(dim, (0, 0))
        bw, bh = min(760, w - 60), min(410, h - 60)
        rect = pygame.Rect((w - bw) // 2, (h - bh) // 2, bw, bh)
        draw_panel(surface, rect, border_color=NEON_GOLD, fill_rgba=PANEL_DARK, radius=12)

        x = rect.x + 28
        y = rect.y + 24
        surface.blit(fonts.h1.render("KLIENTKRAV SAKNAS", True, NEON_GOLD), (x, y))
        y += 50
        for item in missing[:7]:
            if y + fonts.body.get_height() > rect.bottom - 60:
                break
            surface.blit(fonts.body.render(f"• {item}", True, TEXT_PRIMARY), (x, y))
            y += fonts.body.get_height() + 10

        foot = fonts.small.render(
            "K8 / ESC = Tillbaka   •   K2 / I = Starta ändå",
            True,
            NEON_CYAN,
        )
        surface.blit(foot, (x, rect.bottom - foot.get_height() - 18))

    def _draw_launching_overlay(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        w: int,
        h: int,
        title: str,
    ) -> None:
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((8, 4, 20, 220))
        surface.blit(dim, (0, 0))
        bw, bh = min(640, w - 60), 160
        rect = pygame.Rect((w - bw) // 2, (h - bh) // 2, bw, bh)
        draw_panel(surface, rect, border_color=NEON_MAGENTA, fill_rgba=PANEL_DARK, radius=12)
        t1 = fonts.h2.render("STARTAR SPEL...", True, NEON_CYAN)
        t2 = fonts.h1.render(title, True, TEXT_PRIMARY)
        surface.blit(t1, (rect.centerx - t1.get_width() // 2, rect.y + 34))
        surface.blit(t2, (rect.centerx - t2.get_width() // 2, rect.y + 82))
