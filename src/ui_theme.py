from __future__ import annotations

import math
from pathlib import Path
import random

import pygame

# Retrowave / Synthwave palette
BG_TOP = (10, 6, 26)
BG_MID = (26, 11, 52)
BG_HORIZON = (68, 16, 82)
GRID_COLOR = (176, 38, 255)
GRID_BRIGHT = (255, 42, 133)

NEON_MAGENTA = (255, 42, 133)
NEON_CYAN = (0, 240, 255)
NEON_GOLD = (255, 190, 46)
NEON_VIOLET = (165, 68, 255)
NEON_GREEN = (60, 255, 168)
NEON_RED = (255, 72, 92)

PANEL_BG = (16, 10, 36, 170)
PANEL_DARK = (10, 6, 24, 232)
TEXT_PRIMARY = (244, 244, 252)
TEXT_SECONDARY = (194, 188, 224)
TEXT_MUTED = (132, 124, 170)


class FontBook:
    """Responsive font loader scaled to screen height."""

    def __init__(self, height: int) -> None:
        scale = max(0.65, height / 720.0)
        self.title = self._load(int(38 * scale), bold=True)
        self.h1 = self._load(int(28 * scale), bold=True)
        self.h2 = self._load(int(20 * scale), bold=True)
        self.body = self._load(int(17 * scale), bold=False)
        self.small = self._load(int(14 * scale), bold=False)
        self.mono = self._load_mono(int(15 * scale))
        self.mono_sm = self._load_mono(int(13 * scale))

    @staticmethod
    def _load(size: int, bold: bool) -> pygame.font.Font:
        for name in ("montserrat", "segoeui", "dejavusans", "ubuntu", "arial"):
            path = pygame.font.match_font(name, bold=bold)
            if path:
                return pygame.font.Font(path, max(11, size))
        return pygame.font.SysFont("sans", max(11, size), bold=bold)

    @staticmethod
    def _load_mono(size: int) -> pygame.font.Font:
        for name in ("consolas", "dejavusansmono", "liberationmono", "couriernew"):
            path = pygame.font.match_font(name, bold=True)
            if path:
                return pygame.font.Font(path, max(10, size))
        return pygame.font.SysFont("monospace", max(10, size), bold=True)


class ImageCache:
    """Loads and caches scaled cover & screenshot surfaces."""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, int, int], pygame.Surface] = {}

    def clear(self) -> None:
        self._cache.clear()

    def get_image(
        self,
        path: Path | None,
        size: tuple[int, int],
        fallback_title: str,
        accent: tuple[int, int, int],
    ) -> pygame.Surface:
        w, h = max(16, size[0]), max(16, size[1])
        key = (str(path) if path else f"__placeholder__:{fallback_title}", w, h)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        surf: pygame.Surface | None = None
        if path and path.is_file():
            try:
                loaded = pygame.image.load(str(path))
                if pygame.display.get_surface() is not None:
                    loaded = loaded.convert_alpha()
                surf = _scale_cover(loaded, (w, h))
            except Exception:
                surf = None

        if surf is None:
            surf = _make_placeholder_cover((w, h), fallback_title, accent)

        self._cache[key] = surf
        return surf


def _scale_cover(img: pygame.Surface, target_size: tuple[int, int]) -> pygame.Surface:
    tw, th = target_size
    iw, ih = img.get_size()
    if iw <= 0 or ih <= 0:
        return pygame.Surface(target_size, pygame.SRCALPHA)
    scale = min(tw / iw, th / ih)
    nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
    scaled = pygame.transform.smoothscale(img, (nw, nh))
    out = pygame.Surface((tw, th), pygame.SRCALPHA)
    out.fill((10, 6, 22, 255))
    out.blit(scaled, ((tw - nw) // 2, (th - nh) // 2))
    return out


def _make_placeholder_cover(
    size: tuple[int, int],
    title: str,
    accent: tuple[int, int, int],
) -> pygame.Surface:
    w, h = size
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(BG_TOP[0] * (1 - t) + BG_HORIZON[0] * t)
        g = int(BG_TOP[1] * (1 - t) + BG_HORIZON[1] * t)
        b = int(BG_TOP[2] * (1 - t) + BG_HORIZON[2] * t)
        pygame.draw.line(surf, (r, g, b), (0, y), (w, y))

    # Mini synthwave sun
    cx, cy = w // 2, int(h * 0.44)
    rad = max(16, int(min(w, h) * 0.24))
    pygame.draw.circle(surf, NEON_MAGENTA, (cx, cy), rad)
    pygame.draw.circle(surf, NEON_GOLD, (cx, cy - rad // 4), int(rad * 0.72))
    for i in range(4):
        sy = cy + i * max(4, rad // 5)
        pygame.draw.rect(surf, BG_MID, (cx - rad - 2, sy, rad * 2 + 4, max(2, rad // 12)))

    # Grid horizon
    hy = int(h * 0.62)
    pygame.draw.line(surf, accent, (0, hy), (w, hy), 2)
    for i in range(-4, 5):
        pygame.draw.line(surf, (130, 40, 200), (cx + i * (w // 12), hy), (cx + i * (w // 3), h), 1)

    font = pygame.font.SysFont("sans", max(14, w // 12), bold=True)
    lines = wrap_text(title.upper(), font, int(w * 0.84))[:3]
    y_pos = int(h * 0.72)
    for ln in lines:
        txt = font.render(ln, True, TEXT_PRIMARY)
        surf.blit(txt, ((w - txt.get_width()) // 2, y_pos))
        y_pos += txt.get_height() + 4
    return surf


class SynthwaveBackdrop:
    """Cached retrowave sky + segmented sun + animated perspective grid + scanlines."""

    def __init__(self, width: int, height: int, scanlines: bool = True) -> None:
        self.width = width
        self.height = height
        self.scanlines = scanlines
        self.horizon_y = int(height * 0.60)
        self._static_sky = self._build_sky()
        self._scanline_surf = self._build_scanlines() if scanlines else None

    def _build_sky(self) -> pygame.Surface:
        w, h = self.width, self.height
        hy = self.horizon_y

        bg_path = Path(__file__).resolve().parent.parent / "assets" / "bg_hiscore.png"
        if bg_path.is_file():
            try:
                loaded = pygame.image.load(str(bg_path))
                if pygame.display.get_surface() is not None:
                    loaded = loaded.convert()
                return pygame.transform.smoothscale(loaded, (w, h))
            except Exception:
                pass

        surf = pygame.Surface((w, h))

        # Sky gradient down to horizon, deep floor below
        for y in range(h):
            if y <= hy:
                t = y / max(1, hy)
                if t < 0.6:
                    k = t / 0.6
                    c = _lerp_color(BG_TOP, BG_MID, k)
                else:
                    k = (t - 0.6) / 0.4
                    c = _lerp_color(BG_MID, BG_HORIZON, k)
            else:
                t = (y - hy) / max(1, h - hy)
                c = _lerp_color((30, 8, 56), (9, 4, 20), t)
            pygame.draw.line(surf, c, (0, y), (w, y))

        # Deterministic stars
        rng = random.Random(1984)
        for _ in range(70):
            sx = rng.randint(8, max(9, w - 8))
            sy = rng.randint(8, max(9, hy - 24))
            br = rng.randint(120, 235)
            r = 1 if rng.random() < 0.8 else 2
            pygame.draw.circle(surf, (br, br, min(255, br + 20)), (sx, sy), r)

        # Glowing segmented retro sun
        sun_r = max(48, int(min(w, h) * 0.22))
        sun_cx = w // 2
        sun_cy = hy - int(sun_r * 0.12)
        sun_surf = pygame.Surface((sun_r * 2 + 40, sun_r * 2 + 40), pygame.SRCALPHA)
        scx, scy = sun_r + 20, sun_r + 20

        # Outer halo
        for ring in range(3):
            rr = sun_r + 8 + ring * 7
            pygame.draw.circle(sun_surf, (255, 42, 133, 30 - ring * 8), (scx, scy), rr)

        # Sun disc gradient
        for dy in range(-sun_r, sun_r + 1):
            t = (dy + sun_r) / max(1, 2 * sun_r)
            col = _lerp_color(NEON_GOLD, NEON_MAGENTA, t)
            half_w = int(math.sqrt(max(0, sun_r * sun_r - dy * dy)))
            pygame.draw.line(sun_surf, (*col, 235), (scx - half_w, scy + dy), (scx + half_w, scy + dy))

        # Horizontal cutout stripes on lower half of sun
        for i in range(6):
            stripe_y = scy + int(sun_r * (0.12 + i * 0.14))
            stripe_h = max(2, int(sun_r * (0.025 + i * 0.012)))
            pygame.draw.rect(sun_surf, (0, 0, 0, 0), (0, stripe_y, sun_surf.get_width(), stripe_h))

        surf.blit(sun_surf, (sun_cx - scx, sun_cy - scy))
        # Mask sun below horizon
        pygame.draw.rect(surf, (28, 7, 52), (0, hy, w, h - hy))
        for y in range(hy, h):
            t = (y - hy) / max(1, h - hy)
            c = _lerp_color((30, 8, 56), (9, 4, 20), t)
            pygame.draw.line(surf, c, (0, y), (w, y))

        return surf

    def _build_scanlines(self) -> pygame.Surface:
        surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        for y in range(0, self.height, 3):
            pygame.draw.line(surf, (0, 0, 0, 34), (0, y), (self.width, y))
        return surf

    def draw(self, target: pygame.Surface, elapsed_s: float) -> None:
        target.blit(self._static_sky, (0, 0))

        w, h = self.width, self.height
        hy = self.horizon_y
        cx = w // 2

        # Perspective horizontal grid lines scrolling toward viewer
        num_h = 12
        scroll = (elapsed_s * 0.65) % 1.0
        for i in range(num_h):
            z = (i + scroll) / num_h
            # Exponential perspective spacing
            y = hy + int((z ** 2.1) * (h - hy))
            alpha_col = _lerp_color((70, 18, 120), GRID_COLOR, min(1.0, z * 1.2))
            pygame.draw.line(target, alpha_col, (0, y), (w, y), 1)

        # Perspective radial lines
        for i in range(-9, 10):
            x_top = cx + i * int(w * 0.032)
            x_bot = cx + i * int(w * 0.165)
            pygame.draw.line(target, (125, 28, 195), (x_top, hy), (x_bot, h), 1)

        # Glowing horizon line
        pygame.draw.line(target, NEON_MAGENTA, (0, hy), (w, hy), 3)
        pygame.draw.line(target, NEON_CYAN, (0, hy - 2), (w, hy - 2), 1)

    def draw_scanlines(self, target: pygame.Surface) -> None:
        if self._scanline_surf is not None:
            target.blit(self._scanline_surf, (0, 0))


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def draw_panel(
    target: pygame.Surface,
    rect: pygame.Rect,
    border_color: tuple[int, int, int] = NEON_CYAN,
    fill_rgba: tuple[int, int, int, int] = PANEL_BG,
    radius: int = 10,
    glow: bool = True,
) -> None:
    if glow:
        glow_surf = pygame.Surface((rect.w + 12, rect.h + 12), pygame.SRCALPHA)
        pygame.draw.rect(
            glow_surf,
            (*border_color, 42),
            (0, 0, rect.w + 12, rect.h + 12),
            width=4,
            border_radius=radius + 4,
        )
        target.blit(glow_surf, (rect.x - 6, rect.y - 6))

    panel = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(panel, fill_rgba, (0, 0, rect.w, rect.h), border_radius=radius)
    target.blit(panel, rect.topleft)
    pygame.draw.rect(target, border_color, rect, width=2, border_radius=radius)


def draw_badge(
    target: pygame.Surface,
    text: str,
    pos: tuple[int, int],
    font: pygame.font.Font,
    color: tuple[int, int, int],
) -> int:
    lbl = font.render(text, True, TEXT_PRIMARY)
    pad_x, pad_y = 10, 4
    w = lbl.get_width() + pad_x * 2
    h = lbl.get_height() + pad_y * 2
    badge_surf = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(badge_surf, (*color, 38), (0, 0, w, h), border_radius=6)
    pygame.draw.rect(badge_surf, (*color, 210), (0, 0, w, h), width=1, border_radius=6)
    badge_surf.blit(lbl, (pad_x, pad_y))
    target.blit(badge_surf, pos)
    return w


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        candidate = f"{cur} {word}"
        if font.size(candidate)[0] <= max_width:
            cur = candidate
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines
