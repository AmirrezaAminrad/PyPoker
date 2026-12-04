"""Table rendering: felt, seats, player info panels, community cards, pot.

Static felt is pre-rendered once per size; panels/pills/log redraw each frame.
Card slots that are mid-animation are skipped here (the animation overlay
draws them in flight).

Layout: the window keeps a right-hand sidebar for the action log / chat
panels (full width on wide windows, slimming below ~1150 px — see
panel_width_for), a top band for the title + hand-results pill, and a
docked bottom bar (theme.BAR_H). Seat clusters (nameplate, bet pill, hole-card
row, hand label) live between them: hole-card rows scale down when a 4/5-card
hand would overflow the felt lane, and side rows are biased toward the table
center so revealed hands never spill off-screen or over the board.
"""
from __future__ import annotations

import math
import random

import pygame

from pokerlib import Card

from . import fonts, theme
from .cardart import CardRenderer

FACE_UP_H = 92      # board / revealed cards at full size
FACE_UP_W = int(FACE_UP_H * theme.CARD_W / theme.CARD_H)

CARD_OFF = 106      # anchor -> hole-card row (panel edge + pill lane between)
PILL_OFF = 41       # anchor -> bet-pill center (spans panel edge .. card lane)

MIN_ROW_SCALE = 0.62   # never shrink revealed hands below this
PLATE_CLEAR_FLOOR = 0.5   # last-resort floor when clearing a neighbor plate

# Responsive side panels: full width at >= PANEL_FULL_W, slimming toward
# PANEL_MIN_W at <= PANEL_SLIM_W so narrow windows keep most of the table.
PANEL_FULL_W = 250
PANEL_MIN_W = 190
PANEL_FULL_AT = 1150
PANEL_SLIM_AT = 950

# Seat geometry: nameplates are 168 x 58 px; a seat's hand label (22 px pill +
# 5 px gap) rises ~27 px above its plate.
SEAT_PLATE_HALF_W = 84
SEAT_PLATE_HALF_H = 29
SEAT_LABEL_RISE = 27
SEAT_EDGE_GAP = 12
# a hole-card row this much nearer (px) to its own plate than to any other
# reads as that seat's; crowded tables (7-9) can't always leave that much room
# (the bet-pill lane keeps rows ~31 px off their plate), so such rows get a
# tether drawn to their owner
OWNER_MARGIN = 12


def _rect_gap(a: pygame.Rect, b: pygame.Rect) -> float:
    dx = max(b.left - a.right, a.left - b.right, 0)
    dy = max(b.top - a.bottom, a.top - b.bottom, 0)
    return math.hypot(dx, dy)


def _plate_rect(anchor) -> pygame.Rect:
    plate = pygame.Rect(0, 0, 2 * SEAT_PLATE_HALF_W, 2 * SEAT_PLATE_HALF_H)
    plate.center = anchor
    return plate


def panel_width_for(w: int) -> int:
    """Log/chat panel width for a window w pixels wide."""
    t = min(1.0, max(0.0, (w - PANEL_SLIM_AT)
                     / max(1, PANEL_FULL_AT - PANEL_SLIM_AT)))
    return int(PANEL_MIN_W + (PANEL_FULL_W - PANEL_MIN_W) * t)


class TableRenderer:
    def __init__(self, renderer: CardRenderer, size: tuple[int, int]):
        self.renderer = renderer
        self.size = size
        w, h = size
        self.sidebar_w = panel_width_for(w) + 20   # strip around the panels
        self.area = pygame.Rect(0, 0, max(320, w - self.sidebar_w), h)
        self.board_area = pygame.Rect(0, 0, 0, 0)
        self._felt_cache: dict[tuple, pygame.Surface] = {}
        self._shadow_cache: dict[tuple, pygame.Surface] = {}
        self._panel_grads: dict[tuple, pygame.Surface] = {}
        self._anchors: list[tuple[int, int]] = []   # last seat_anchors(n)
        self._rim_fallback: set[tuple[int, int]] = set()  # rim lanes given up
        self._row_plans: dict[tuple, list] = {}   # de-conflicted row layouts
        self._plan_anchors: list = []
        self._plan_counts: list = []
        self._active_plan: list | None = None
        self._sync_geometry()

    def _sync_geometry(self) -> None:
        self.table_rect = self.compute_table_rect()
        self.board_area = pygame.Rect(0, 0, 5 * (FACE_UP_W + 8), FACE_UP_H)
        self.board_area.center = (self.area.centerx, int(self.size[1] * 0.47))
        self.pot_top = self.board_area.top - 34   # top edge of the pot pill

    # ---------- primitives ----------

    def _font(self, size, bold=True, serif=False):
        return fonts.font(size, bold=bold, serif=serif)

    def compute_table_rect(self) -> pygame.Rect:
        w, h = self.area.w, self.size[1]
        rect = pygame.Rect(0, 0, int(w * 0.90), int(h * 0.64))
        rect.center = (self.area.centerx, int(h * 0.455))
        return rect

    def _panel_shadow(self, size: tuple[int, int], radius: int = 10,
                      alpha: int = 80) -> pygame.Surface:
        key = (size, radius, alpha)
        surf = self._shadow_cache.get(key)
        if surf is None:
            surf = pygame.Surface(size, pygame.SRCALPHA)
            pygame.draw.rect(surf, (0, 0, 0, alpha), surf.get_rect(),
                             border_radius=radius)
            self._shadow_cache[key] = surf
        return surf

    def _felt_half_width(self, y: int) -> int:
        """Half-width of the inner felt ellipse at height y (for row clamps)."""
        rect = self.table_rect
        a = rect.w / 2 - 26
        b = max(40.0, rect.h / 2 - 30)
        dy = (y - rect.centery) / b
        if abs(dy) >= 1:
            return int(a * 0.35)
        return int(a * math.sqrt(max(0.12, 1 - dy * dy)))

    # ---------- felt ----------

    def draw_table(self, surface: pygame.Surface) -> None:
        key = (self.size, self.area.w, theme.felt_style())
        felt = self._felt_cache.get(key)
        if felt is None:
            felt = self._render_felt()
            self._felt_cache[key] = felt
        surface.blit(felt, (0, 0))
        self._sync_geometry()

    def _render_felt(self) -> pygame.Surface:
        """Room scene (lit wall, gilt pilasters, chandeliers, black-tie
        gallery), black leather rail, oval felt with radial shading, felt
        texture, gold betting line and watermark — rendered once."""
        w, h = self.size
        layer = pygame.Surface((w, h), pygame.SRCALPHA)
        rect = self.compute_table_rect()
        cx, cy = rect.center

        self._paint_room(layer, rect)

        # drop shadow under the table (the only thing laid over the crowd)
        shadow = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (0, 0, 0, 130), rect.inflate(34, 36))
        layer.blit(shadow, (-6, 14))
        # black padded-leather rail: dark base, leather roll, sheen along
        # the padded top, then the inner lip where it meets the felt
        pygame.draw.ellipse(layer, theme.TABLE_RIM_DARK, rect.inflate(34, 34))
        pygame.draw.ellipse(layer, theme.TABLE_RIM, rect.inflate(30, 30))
        sheen = rect.inflate(25, 25)
        pygame.draw.arc(layer, (*theme.TABLE_RIM_LIGHT, 120), sheen,
                        math.radians(25), math.radians(155), 3)
        pygame.draw.arc(layer, (*theme.TABLE_RIM_LIGHT, 50), sheen,
                        math.radians(195), math.radians(345), 2)
        pygame.draw.ellipse(layer, theme.TABLE_RIM_DARK, rect.inflate(20, 20))
        pygame.draw.ellipse(layer, (58, 54, 50), rect.inflate(20, 20), 1)
        pygame.draw.ellipse(layer, theme.FELT_GREEN, rect)
        pygame.draw.ellipse(layer, (*theme.ACCENT_DIM, 90),
                            rect.inflate(8, 8), 2)
        # radial shading: big/dark ellipses first, bright core last
        steps = 30
        for i in range(1, steps + 1):
            f = i / steps
            shade = (1 - f) ** 1.25
            col = theme.mix(theme.FELT_GREEN, theme.FELT_DARK, shade)
            er = rect.inflate(-int(rect.w * 0.045 * f), -int(rect.h * 0.10 * f))
            pygame.draw.ellipse(layer, col, er)
        # edge shading so the felt dips into the rim
        pygame.draw.ellipse(layer, (0, 0, 0, 55), rect.inflate(-6, -6), 8)
        pygame.draw.ellipse(layer, (255, 255, 255, 16), rect.inflate(-14, -14), 2)
        # fine felt texture (deterministic scatter, inside the ellipse only)
        rng = random.Random(7)
        tex = pygame.Surface(rect.size, pygame.SRCALPHA)
        hw, hh = rect.w / 2, rect.h / 2
        for _ in range(2600):
            x, y = rng.randrange(rect.w), rng.randrange(rect.h)
            if ((x - hw) / hw) ** 2 + ((y - hh) / hh) ** 2 > 0.94:
                continue
            c = 255 if rng.random() < 0.5 else 0
            tex.set_at((x, y), (c, c, c, 7))
        layer.blit(tex, rect.topleft)
        # inner betting line in gold, clearly painted on the felt
        pygame.draw.ellipse(layer, (*theme.ACCENT, 96),
                            rect.inflate(-44, -60), 2)
        # watermark with faint suit symbols — one explicit alpha each (the
        # old double application left them near-invisible; bare ~6% white
        # reads as felt embroidery instead of a logo)
        f = fonts.font(46, bold=True, serif=True)
        mark = f.render(theme.TABLE_TITLE, True, (255, 255, 255))
        mark.set_alpha(22)
        layer.blit(mark, mark.get_rect(center=(cx, cy)))
        f_suit = fonts.font(30)
        for ch, pos in (("♠", (cx - 165, cy)), ("♥", (cx + 165, cy)),
                        ("♦", (cx, cy - 100)), ("♣", (cx, cy + 100))):
            s = f_suit.render(ch, True, (255, 255, 255))
            s.set_alpha(18)
            layer.blit(s, s.get_rect(center=pos))

        # backing strip behind the sidebar panels (the room runs under it)
        strip = pygame.Surface((self.sidebar_w, h), pygame.SRCALPHA)
        strip.fill((0, 0, 0, 90))
        pygame.draw.line(strip, (255, 255, 255, 14), (0, 0), (0, h))
        layer.blit(strip, (w - self.sidebar_w, 0))
        return layer

    # ---------- the room (static set-dressing behind the felt) ----------

    @staticmethod
    def _soft_glow(radius: int, color: tuple[int, int, int],
                   max_alpha: int, steps: int = 26) -> pygame.Surface:
        """Radial-gradient disc with eased falloff — stacked hard circles
        read as rings, this reads as light."""
        s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        for i in range(steps, 0, -1):
            a = int(max_alpha * (1 - i / steps) ** 1.8)
            if a > 0:
                pygame.draw.circle(s, (*color, a), (radius, radius),
                                   max(1, int(radius * i / steps)))
        return s

    def _blit_glow(self, layer, center, size, color, alpha) -> None:
        """Soft elliptical glow of the given size centred on `center`."""
        g = pygame.transform.smoothscale(self._soft_glow(128, color, alpha),
                                         (max(2, int(size[0])),
                                          max(2, int(size[1]))))
        layer.blit(g, g.get_rect(center=(int(center[0]), int(center[1]))))

    def _paint_room(self, layer: pygame.Surface, rect: pygame.Rect) -> None:
        """High-roller salon behind the felt, painted back to front: lit
        wall, gilt pilasters, corner falloff, chandeliers, sconces, then the
        black-tie gallery behind the far rail. Only the title scrim and the
        table's own shadow land on the crowd afterwards."""
        rng = random.Random(11)
        w, h = self.size
        cx = rect.centerx

        # wall: dark up high, warm where the light falls behind the crowd,
        # carpet below the table line (1-px column scaled to the window)
        col = pygame.Surface((1, h))
        lit_y, floor_y = rect.top + rect.h * 0.10, rect.centery
        for y in range(h):
            if y < lit_y:
                t = (y / max(1, lit_y)) ** 1.4
                c = theme.mix(theme.ROOM_WALL_TOP, theme.ROOM_WALL_LIT, t)
            elif y < floor_y:
                t = (y - lit_y) / max(1, floor_y - lit_y)
                c = theme.mix(theme.ROOM_WALL_LIT, theme.ROOM_FLOOR, t ** 0.7)
            else:
                c = theme.ROOM_FLOOR
            col.set_at((0, y), c)
        layer.blit(pygame.transform.scale(col, (w, h)), (0, 0))
        # gilt pilasters under a cornice line across the top of the wall
        cornice = int(h * 0.035)
        pygame.draw.rect(layer, (*theme.PILASTER, 70), (0, cornice, w, 3))
        pygame.draw.rect(layer, (*theme.PILASTER, 34), (0, cornice + 6, w, 1))
        pw = max(12, w // 80)
        for i in range(6):
            px = int((i + 0.5) * self.area.w / 6) - pw // 2
            ph = int(rect.centery)
            pygame.draw.rect(layer, (*theme.PILASTER, 40),
                             (px, cornice + 8, pw, ph))
            pygame.draw.line(layer, (*theme.CRYSTAL, 26),
                             (px + 2, cornice + 8), (px + 2, ph), 1)
            pygame.draw.rect(layer, (*theme.PILASTER, 70),
                             (px - 4, cornice + 8, pw + 8, 5))
        # corner falloff: the room darkens away from the table light
        shade = pygame.Surface((w, h), pygame.SRCALPHA)
        for i in range(12):
            inset = i * 22
            pygame.draw.rect(shade, (0, 0, 0, 14),
                             (-inset, -inset, w + 2 * inset, h + 2 * inset),
                             width=60, border_radius=120)
        layer.blit(shade, (0, 0))
        # warm light spilling onto the wall behind the gallery
        self._blit_glow(layer, (cx, rect.top), (rect.w * 1.25, rect.h * 0.9),
                        theme.ROOM_WARM, 70)
        self._paint_chandeliers(layer, rect)
        self._paint_sconces(layer)
        self._paint_spectators(layer, rect, rng)
        # scrim behind the title band / key hints so text stays legible
        top = theme.HEADER_Y + 22
        scrim = pygame.Surface((w, top), pygame.SRCALPHA)
        for y in range(top):
            pygame.draw.line(scrim, (0, 0, 0, int(150 * (1 - y / top) ** 1.5)),
                             (0, y), (w, y))
        layer.blit(scrim, (0, 0))
        self._blit_glow(layer, (self.area.centerx, theme.HEADER_Y),
                        (min(self.area.w * 0.75, 760), 96),
                        theme.ROOM_DARKNESS, 235)

    def _paint_chandeliers(self, layer: pygame.Surface,
                           rect: pygame.Rect) -> None:
        """Tiered crystal chandeliers hanging into the top of the frame,
        placed clear of the key hints (top-left) and the centered title."""
        w, h = self.size
        y = int(min(rect.top * 0.42, h * 0.075))
        for fx, scale in ((0.18, 1.1), (0.82, 1.1)):
            x = int(self.area.w * fx)
            r = int(min(w, 1600) * 0.034 * scale)
            self._blit_glow(layer, (x, y), (r * 7, r * 5), theme.LAMP_LIGHT, 90)
            self._blit_glow(layer, (x, y), (r * 2.6, r * 2.2), theme.CRYSTAL, 120)
            pygame.draw.line(layer, (*theme.PILASTER, 120), (x, 0),
                             (x, y - r), 1)
            # three tiers of crystal drops, widest at the bottom
            for tier, (tw, ty, n) in enumerate(((0.45, -0.55, 5),
                                                (0.75, -0.05, 7),
                                                (1.0, 0.45, 9))):
                for k in range(n):
                    a = math.pi * (k / (n - 1))
                    px = x - r * tw * math.cos(a)
                    py = y + r * ty + r * 0.18 * math.sin(a)
                    pygame.draw.circle(layer, (*theme.CRYSTAL, 210),
                                       (int(px), int(py)), 1 if tier < 2 else 2)
            pygame.draw.circle(layer, (*theme.CRYSTAL, 230), (x, y), 2)

    def _paint_sconces(self, layer: pygame.Surface) -> None:
        """Candle sconces on the outermost pilasters."""
        h = self.size[1]
        for i in (0, 5):
            sx, sy = (i + 0.5) * self.area.w / 6, h * 0.20
            self._blit_glow(layer, (sx, sy), (90, 90), theme.SCONCE, 80)
            for dx, dy in ((-7, 5), (0, -4), (7, 5)):
                fx, fy = int(sx + dx), int(sy + dy)
                pygame.draw.line(layer, (*theme.PILASTER, 160),
                                 (fx, fy + 7), (fx, fy + 2), 2)
                pygame.draw.ellipse(layer, (*theme.SCONCE, 220),
                                    (fx - 1, fy - 4, 3, 7))

    def _paint_spectators(self, layer: pygame.Surface, rect: pygame.Rect,
                          rng: random.Random) -> None:
        """Black-tie gallery standing along the far rail: a back row a step
        further out, a front row at the rail, tall staff at the table ends.
        Drawn back to front so nearer figures overlap."""
        cx, cy = rect.center
        spots = []
        for row, (grow, n_div, hmul) in enumerate(((1.10, 64, 0.82),
                                                   (1.035, 52, 1.0))):
            rx = rect.w / 2 * grow
            ry = rect.h / 2 * (1 + (grow - 1) * 2.2)
            n = max(11, int(rect.w / n_div))
            for i in range(n):
                t = (i + (0.5 if row == 0 else 0)) / (n - 1)
                if t > 1:
                    continue
                ang = math.radians(196 + 148 * t + rng.uniform(-2.0, 2.0))
                x = cx + rx * math.cos(ang)
                y_base = cy + ry * math.sin(ang)
                staff = row == 1 and i in (0, n - 1)
                hgt = rect.h * hmul * (0.24 if staff
                                       else rng.uniform(0.15, 0.20))
                hgt = min(hgt, y_base - (theme.HEADER_Y + 16))
                if hgt < 26:
                    continue
                kind = "staff" if staff else (
                    "woman" if rng.random() < 0.3 else "man")
                # light falls off away from the table's center line
                light = 1.0 - 0.45 * min(1.0, abs(x - cx) / (rect.w * 0.55))
                if row == 0:
                    light *= 0.78
                spots.append((y_base, x, hgt, kind, light))
        for y_base, x, hgt, kind, light in sorted(spots):
            self._paint_figure(layer, x, y_base, hgt, kind, light, rng)

    @staticmethod
    def _paint_figure(layer: pygame.Surface, x: float, y_base: float,
                      hgt: float, kind: str, light: float,
                      rng: random.Random) -> None:
        """One spectator: head, hair, black-tie suit with a shirt front and
        bow tie (or an evening dress), a warm rim light on the lit side.
        The body fades out toward the floor so figures at the open table
        ends don't stop mid-air; the rail hides the rest."""
        def lit(c, k=1.0):
            return theme.mix(theme.ROOM_DARKNESS, c,
                             max(0.0, min(1.0, light * k)))

        pad = int(hgt * 0.6)
        sh = int(hgt * 1.45)
        surf = pygame.Surface((pad * 2, sh), pygame.SRCALPHA)
        ox, top = pad, sh - hgt * 1.4       # head top sits at `top`
        head_r = hgt * 0.14
        hx, hy = ox, top + head_r * 1.15
        body_w = hgt * (0.40 if kind == "staff" else 0.50)
        sh_y = hy + head_r * 1.15            # shoulder line
        body = pygame.Rect(0, 0, int(body_w), int(hgt * 1.4))
        body.midtop = (int(ox), int(sh_y - hgt * 0.06))
        skin = rng.choice(theme.SKIN_TONES)
        hair = rng.choice(theme.HAIR_TONES)

        if kind == "woman":
            dress = rng.choice(theme.DRESS_TONES)
            # bare shoulders over the dress bodice, long hair behind
            pygame.draw.ellipse(surf, lit(skin, 0.85),
                                body.inflate(-int(body_w * 0.08), 0))
            bod = body.copy()
            bod.top += int(hgt * 0.16)
            pygame.draw.ellipse(surf, lit(dress),
                                bod.inflate(-int(body_w * 0.12), 0))
            pygame.draw.ellipse(surf, lit(hair, 0.9),
                                (hx - head_r * 1.02, hy - head_r * 1.12,
                                 head_r * 2.04, head_r * 2.9))
        else:
            pygame.draw.ellipse(surf, lit(theme.SILHOUETTE_WARM, 0.8),
                                body.move(-2, -2))
            pygame.draw.ellipse(surf, theme.SILHOUETTE, body)
            # shirt front V and bow tie
            vw = body_w * 0.13
            pygame.draw.polygon(surf, lit(theme.SILHOUETTE_SHIRT, 0.9),
                                [(ox - vw, sh_y - hgt * 0.02),
                                 (ox + vw, sh_y - hgt * 0.02),
                                 (ox, sh_y + hgt * 0.30)])
            bt = max(2, int(head_r * 0.45))
            for side in (-1, 1):
                pygame.draw.polygon(surf, (10, 9, 9),
                                    [(ox + side * bt, sh_y - bt * 0.5),
                                     (ox, sh_y),
                                     (ox + side * bt, sh_y + bt * 0.5)])
        # neck, face, hair cap, and a shadow on the face's far side
        pygame.draw.rect(surf, lit(skin, 0.7),
                         (hx - head_r * 0.45, hy, head_r * 0.9, head_r * 1.3))
        pygame.draw.ellipse(surf, lit(skin),
                            (hx - head_r * 0.85, hy - head_r,
                             head_r * 1.7, head_r * 2.1))
        pygame.draw.ellipse(surf, (0, 0, 0, 60),
                            (hx, hy - head_r, head_r * 0.85, head_r * 2.1))
        pygame.draw.ellipse(surf, lit(hair),
                            (hx - head_r * 0.92, hy - head_r * 1.12,
                             head_r * 1.84, head_r * 1.0))
        # rim light on the lit (upper-left) side of the head
        pygame.draw.arc(surf, (*theme.SILHOUETTE_WARM, int(150 * light)),
                        (hx - head_r * 0.92, hy - head_r * 1.12,
                         head_r * 1.84, head_r * 2.2),
                        math.radians(100), math.radians(200), 1)

        # fade the lower body into the floor
        fade_from = int(hy + hgt * 0.55)
        if fade_from < sh:
            mask = pygame.Surface((pad * 2, sh), pygame.SRCALPHA)
            mask.fill((255, 255, 255, 255))
            span = sh - fade_from
            for y in range(fade_from, sh):
                a = int(255 * (1 - (y - fade_from) / span) ** 1.5)
                pygame.draw.line(mask, (255, 255, 255, a), (0, y), (pad * 2, y))
            surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        layer.blit(surf, (int(x - pad), int(y_base - hgt * 1.05 - top)))

    # ---------- board / pot ----------

    def board_slot_pos(self, index: int) -> tuple[int, int]:
        x, y = self.board_area.topleft
        return (x + index * (FACE_UP_W + 8), y)

    def deck_pos(self) -> tuple[int, int]:
        """Where the deck is shuffled and cards fly in from: the middle of
        the (still empty) board, top-left of a full-size card."""
        cx, cy = self.board_area.center
        return (cx - FACE_UP_W // 2, cy - FACE_UP_H // 2)

    def pot_pos(self) -> tuple[int, int]:
        return (self.area.centerx, self.board_area.top - 19)

    @staticmethod
    def _dim_card(surf: pygame.Surface) -> pygame.Surface:
        """Darkened copy of a card face: the 'not part of the winning five'
        treatment at showdown (BLEND_RGB_MULT keeps the alpha shape)."""
        dimmed = surf.copy()
        dimmed.fill(theme.SHOWDOWN_DIM, special_flags=pygame.BLEND_RGB_MULT)
        return dimmed

    def draw_board(self, surface: pygame.Surface, board: list[Card],
                   hidden_count: int = 0, skip_idx: set[int] | None = None,
                   emphasis: set[str] | None = None) -> None:
        """Community cards plus face-down placeholders for undealt streets.
        `emphasis` (winning card codes at showdown) lifts + rings those
        cards and dims the rest of the revealed board."""
        skip = skip_idx or set()
        for i in range(5):
            pos = self.board_slot_pos(i)
            if i in skip:
                continue
            if i < len(board):
                surf = self.renderer.face(board[i], (FACE_UP_W, FACE_UP_H))
                lift = 0
                if emphasis is not None:
                    if board[i].code in emphasis:
                        lift = -4
                    else:
                        surf = self._dim_card(surf)
                pos = (pos[0], pos[1] + lift)
                surface.blit(surf, pos)
                if lift:
                    ring = pygame.Rect(pos, (FACE_UP_W, FACE_UP_H))
                    pygame.draw.rect(surface, theme.ACCENT, ring, 2,
                                     border_radius=8)
                    pygame.draw.rect(surface,
                                     theme.mix(theme.ACCENT, (0, 0, 0), 0.4),
                                     ring.inflate(4, 4), 1,
                                     border_radius=10)
            elif i < len(board) + hidden_count:
                surface.blit(self._empty_slot(), pos)
                cap = {1: "FLOP", 3: "TURN", 4: "RIVER"}.get(i)
                if cap:
                    tag = self._slot_caption(cap)
                    surface.blit(tag, tag.get_rect(
                        center=(pos[0] + FACE_UP_W // 2,
                                pos[1] + FACE_UP_H // 2)))

    def _slot_caption(self, label: str) -> pygame.Surface:
        """Faint street name inside an undealt board slot (FLOP / TURN /
        RIVER), so the empty outlines teach the hand's structure."""
        key = ("cap", label)
        cap = self._panel_grads.get(key)
        if cap is None:
            cap = self._font(12, bold=True).render(label, True,
                                                   (255, 255, 255))
            cap.set_alpha(70)
            self._panel_grads[key] = cap
        return cap

    def _empty_slot(self) -> pygame.Surface:
        """Translucent card outline for undealt streets; reads on any felt."""
        slot = self._panel_grads.get("empty_slot")
        if slot is None:
            slot = pygame.Surface((FACE_UP_W, FACE_UP_H), pygame.SRCALPHA)
            pygame.draw.rect(slot, (0, 0, 0, 60), slot.get_rect(), border_radius=8)
            pygame.draw.rect(slot, (255, 255, 255, 34), slot.get_rect(), 1,
                             border_radius=8)
            self._panel_grads["empty_slot"] = slot
        return slot

    def draw_mau_center(self, surface: pygame.Surface, top: Card | None,
                        suit: int, pending: int, stock: int) -> None:
        """Mau-Mau centre: stock pile, discard top, the suit in force and any
        pending 7-penalty."""
        size = (FACE_UP_W, FACE_UP_H)
        if stock:
            surface.blit(self.renderer.back(size), self.board_slot_pos(1))
        if top is not None:
            surface.blit(self.renderer.face(top, size), self.board_slot_pos(2))
        sym = ("♣", "♦", "♥", "♠")[suit]
        col = theme.BAD if suit in (1, 2) else theme.TEXT
        x, y = self.board_slot_pos(3)
        pip = self._font(40, bold=True).render(sym, True, col)
        surface.blit(pip, pip.get_rect(midleft=(x + 8, y + FACE_UP_H // 2 - 12)))
        note = f"draw {pending}" if pending else f"{stock} in stock"
        n = self._font(14, bold=False).render(
            note, True, theme.ACCENT if pending else theme.TEXT_DIM)
        surface.blit(n, n.get_rect(midleft=(x + 8, y + FACE_UP_H // 2 + 22)))

    def draw_pot(self, surface: pygame.Surface, amount, pulse: float = 0.0) -> None:
        """Gold pot pill flanked by the pot's chip stacks (one column per
        denomination, largest nearest the pill, alternating sides); `amount`
        may be fractional mid count-up and is rounded for display."""
        amt = int(round(amount))
        if amt <= 0:
            return
        big = 1.0 + 0.14 * pulse
        f_amt = self._font(int(24 * big), bold=True, serif=True)
        label = f_amt.render(theme.fmt(amt), True,
                             theme.GOLD_PALE if pulse else theme.ACCENT)
        cap = self._font(12, bold=True).render("POT", True, theme.TEXT_DIM)
        pill_w = 14 + cap.get_width() + 8 + label.get_width() + 14
        pill = pygame.Rect(0, 0, pill_w, 30)
        pill.midbottom = (self.area.centerx, self.board_area.top - 4)
        theme.draw_pill(surface, pill,
                        border=theme.ACCENT if pulse else theme.ACCENT_DIM)
        surface.blit(cap, (pill.x + 14, pill.centery - cap.get_height() // 2 - 1))
        surface.blit(label, (pill.x + 14 + cap.get_width() + 8,
                             pill.centery - label.get_height() // 2))
        self._draw_pot_stacks(surface, pill, amt)

    POT_CHIP_R = 16          # side-view chip radius in the pot stacks
    POT_STACK_COLS = 3       # columns per side of the pot pill
    POT_STACK_MAX = 8        # chips per column: keeps clear of top seats' cards

    def _draw_pot_stacks(self, surface: pygame.Surface, pill: pygame.Rect,
                         amount: int) -> None:
        """Stacks stand on the pill's baseline, beside it: the edge stripes
        on each chip show which denomination a column is."""
        r = self.POT_CHIP_R
        col_w = int(r * 2.3) + 6
        cols = theme.money_columns(amount)[:2 * self.POT_STACK_COLS]
        for i, (kind, value, count) in enumerate(cols):
            side, slot = (-1, i // 2) if i % 2 == 0 else (1, i // 2)
            edge = pill.left - 8 if side < 0 else pill.right + 8
            cx = edge + side * (col_w // 2 + slot * col_w)
            theme.draw_money_column(surface, cx, pill.bottom, kind, value,
                                    count, r, self.POT_STACK_MAX)

    def draw_title(self, surface: pygame.Surface, text: str) -> None:
        """Mode / hand / blinds line in the reserved top band."""
        f = self._font(19, bold=False, serif=True)
        t = f.render(text, True, theme.mix(theme.TEXT_DIM, theme.ACCENT, 0.22))
        surface.blit(t, t.get_rect(center=(self.area.centerx, theme.HEADER_Y)))

    # ---------- seats ----------

    def seat_anchors(self, n: int) -> list[tuple[int, int]]:
        """Positions of n seats around the table, 'you' at bottom center."""
        cx = self.area.centerx
        cy = int(self.size[1] * 0.455)
        # wide tables pull the side anchors inward so nameplates stay on felt
        rx = int(self.area.w * (0.365 if n >= 6 else 0.40))
        # ...and never past the window's left edge or into the log column
        rx = min(rx, self.area.w // 2 - SEAT_PLATE_HALF_W - SEAT_EDGE_GAP)
        ry = int(self.size[1] * 0.29)
        anchors = []
        for i in range(n):
            # +90deg (screen-down) = bottom center for index 0, going clockwise
            angle = math.pi / 2 + (2 * math.pi * i / n)
            # round (not truncate): sin(2pi) is -1e-16, which would shove a
            # side-seat anchor 1px above center and flip its card row side
            anchors.append((int(cx + rx * math.cos(angle)),
                            int(round(cy + ry * math.sin(angle)))))
        if n == 6:
            # the lower side seats drop so their card rows clear the upper rows
            drop = int(self.size[1] * 0.07)
            anchors[1] = (anchors[1][0], anchors[1][1] + drop)
            anchors[5] = (anchors[5][0], anchors[5][1] + drop)
        if n == 3:
            # 120-degree spacing parks both bots on the narrow upper rim, far
            # from their felt-clamped card rows; seat them mid-height instead
            for i in (1, 2):
                anchors[i] = (anchors[i][0], cy + int(self.size[1] * 0.06))
        self._anchors = anchors
        return anchors

    def results_room(self) -> int:
        """Pixels between the results band and the highest top-seat hand label
        (valid after seat_anchors/plan_rows for the current table)."""
        tops = [y - SEAT_PLATE_HALF_H - SEAT_LABEL_RISE
                for _x, y in self._anchors if y < self.table_rect.centery]
        return min(tops, default=self.size[1]) - theme.RESULTS_Y - 4

    def _plate_top_min(self, anchor, left: int, row_w: int,
                       row_bottom: int) -> int:
        """Highest card-row top that stays clear of every OTHER seat's
        nameplate horizontally overlapping this row. With 7+ seats two seats
        can stack almost vertically on the same side; the lower one's
        upward-pointing cards must never cover the upper one's stack readout.
        Only plates fully above the row's bottom line constrain the row."""
        top_min = 0
        probe = pygame.Rect(left, 0, row_w, self.size[1])
        for other in self._anchors:
            if other == anchor:
                continue
            plate = pygame.Rect(0, 0, 168, 58)
            plate.center = other
            if plate.bottom > row_bottom or not probe.colliderect(plate):
                continue
            top_min = max(top_min, plate.bottom + 8)
        return top_min

    def _seat_on_top(self, anchor) -> bool:
        """Top-half seats render cards/pills/labels on the opposite side."""
        return anchor[1] < self.table_rect.centery

    def _is_side_seat(self, anchor) -> bool:
        """Seats on the left/right arcs of the table."""
        return abs(anchor[0] - self.board_area.centerx) > int(self.area.w * 0.28)

    def _rim_side_row(self, anchor) -> bool:
        """True when this top-half side seat points its hole-card row at the
        rim (above the panel) — see hole_row_params. Seats that gave the rim
        up because the lane couldn't clear the plate above report False so
        hand labels and other furniture stay on the card-free side."""
        return anchor not in self._rim_fallback and \
            self._seat_on_top(anchor) and self._is_side_seat(anchor) \
            and (anchor[1] - CARD_OFF + FACE_UP_H // 2) \
            - (self.table_rect.top + 6) >= 70

    def _plate_bottom_max(self, anchor, left: int, row_w: int,
                          row_top: int) -> int:
        """Lowest card-row bottom that stays clear of every OTHER seat's
        nameplate horizontally overlapping this row from below — the mirror
        of _plate_top_min for top-anchored (downward-pointing) rows."""
        bottom_max = self.size[1]
        probe = pygame.Rect(left, 0, row_w, self.size[1])
        for other in self._anchors:
            if other == anchor:
                continue
            plate = pygame.Rect(0, 0, 168, 58)
            plate.center = other
            if plate.top < row_top or not probe.colliderect(plate):
                continue
            bottom_max = min(bottom_max, plate.top - 8)
        return bottom_max

    def _row_clear(self, params, anchor, count: int,
                   placed: list[pygame.Rect]) -> bool:
        """True when a planned row touches no other seat's nameplate and no
        already-placed row or board obstacle."""
        left, top, cw, ch, gap = params
        rect = pygame.Rect(left, top, gap * (count - 1) + cw, ch)
        if any(rect.colliderect(r) for r in placed):
            return False
        plate = pygame.Rect(0, 0, 168, 58)
        for other in self._anchors:
            plate.center = other
            if other != anchor and rect.colliderect(plate):
                return False
        return True

    def _place_rows(self, anchors, counts, max_scale: float, descend: bool,
                    hero: int | None = None, board: bool = False) -> list:
        """Sequential placement: each row clears plates, board lanes, the
        felt edge and every already-placed row (slide within the felt band
        first, then shrink; `descend` lets the shrink go below `max_scale`).
        In a `board` game the community-card strip is a placed obstacle, so
        side rows never sit on top of the flop. The `hero` row (the viewer's
        own cards) ignores the shared `max_scale` and keeps full size
        whenever that clears every plate and row, else it falls back."""
        plan: list = []
        placed: list[pygame.Rect] = \
            [self.board_area.inflate(12, 8)] if board else []
        for k, (anchor, count) in enumerate(zip(anchors, counts)):
            cap = max_scale
            params = None
            if k == hero and max_scale < 1.0:
                params = self.hole_row_params(anchor, count, 1.0, plan=False,
                                              obstacles=tuple(placed))
                if not self._row_clear(params, anchor, count, placed):
                    params = None     # cramped table: share the common size
            if params is None:
                params = self.hole_row_params(anchor, count, cap, plan=False,
                                              obstacles=tuple(placed))
                while descend and cap > 0.46:
                    l, t, cw, ch, gap = params
                    rect = pygame.Rect(l, t, gap * (count - 1) + cw, ch)
                    if not any(rect.colliderect(r) for r in placed):
                        break
                    cap -= 0.08
                    params = self.hole_row_params(anchor, count, cap,
                                                  plan=False,
                                                  obstacles=tuple(placed))
            plan.append(params)
            placed.append(pygame.Rect(params[0], params[1],
                                      params[4] * (count - 1) + params[2],
                                      params[3]))
        return plan

    @staticmethod
    def _row_overlaps(plan, counts) -> int:
        """Number of hole-card rows that overlap an earlier row."""
        rects = [pygame.Rect(p[0], p[1], p[4] * (n - 1) + p[2], p[3])
                 for p, n in zip(plan, counts)]
        return sum(r.colliderect(o) for i, r in enumerate(rects)
                   for o in rects[:i])

    def _solve_rows(self, counts, hero, board) -> list:
        anchors = self.seat_anchors(len(counts))
        plan = self._place_rows(anchors, counts, 1.0, descend=True,
                                hero=hero, board=board)
        uniform = min((params[3] for k, params in enumerate(plan)
                       if k != hero), default=FACE_UP_H) / FACE_UP_H
        if uniform < 1.0:
            plan = self._place_rows(anchors, counts, uniform, descend=False,
                                    hero=hero, board=board)
        return plan

    def plan_rows(self, counts: list[int], hero: int | None = None,
                  board: bool = False) -> None:
        """Resolve every seat's hole-card row for the current table: no row
        may overlap a nameplate, another row, the board lanes or leave the
        felt. Cached per seat-count / size / hero / board. A second pass
        re-plans the opponents at the smallest scale the first pass needed,
        so they all show the same card size (mixed sizes among rivals read
        as a bug); the `hero` seat is exempt and keeps a full-size row where
        it fits, because your own hand is the one thing on the table you
        must never squint at. `board` games keep every row off the community
        cards, unless the table is so crowded (9-handed Omaha) that doing so
        would stack rows on each other: then the board-blind plan wins."""
        key = (len(counts), tuple(counts), self.size, self.area.w, hero,
               board)
        plan = self._row_plans.get(key)
        if plan is None:
            plan = self._solve_rows(counts, hero, board)
            if board:
                plain = self._solve_rows(counts, hero, False)
                if self._row_overlaps(plain, counts) \
                        < self._row_overlaps(plan, counts):
                    plan = plain
            self._row_plans[key] = plan
        self._plan_anchors = self.seat_anchors(len(counts))
        self._plan_counts = list(counts)
        self._active_plan = plan

    def hole_row_params(self, anchor, count: int, max_scale: float = 1.0,
                        plan: bool = True,
                        obstacles: tuple[pygame.Rect, ...] = ())             -> tuple[int, int, int, int, int]:
        """Geometry for a seat's hole-card row:
        (left, top, card_w, card_h, gap).

        4/5-card rows scale down to fit the felt lane and clear the board /
        pot; side rows are biased toward the table center; rows pointing up
        the table also stay clear of the seat above's nameplate; the row
        always stays inside the play area. Cards, hit tests and deal
        animations all read from here so they can never disagree.
        """
        if plan and self._active_plan is not None:
            for i, a in enumerate(self._plan_anchors):
                if a == anchor and self._plan_counts[i] == count:
                    return self._active_plan[i]
        ax, ay = anchor
        on_top = self._seat_on_top(anchor)
        cx_board = self.board_area.centerx
        bias = min(32, int(abs(cx_board - ax) * 0.18))
        cx = ax + (bias if cx_board > ax else -bias)
        rim_side = self._rim_side_row(anchor)

        row_w_full = (FACE_UP_W + 10) * (count - 1) + FACE_UP_W
        # provisional full-width row for the neighbor-plate probe (scale only
        # shrinks the row around its center, so the probe is conservative)
        probe_left = int(min(max(cx - row_w_full / 2, self.area.left + 10),
                             self.area.right - 10 - row_w_full))
        # rim seats point their cards at the rim (above the panel); that lane
        # is validated against the seat above's nameplate inside the loop
        # below, once the felt clamp has settled the row's final position
        if rim_side:
            row_bottom = min(ay - CARD_OFF + FACE_UP_H // 2,
                             self.table_rect.top + 6 + FACE_UP_H + 40)
            top_min = max(self.table_rect.top + 6,
                          self._plate_top_min(anchor, probe_left, row_w_full,
                                              row_bottom))
            limit_h = max(40, row_bottom - top_min)
        elif on_top:
            row_top = ay + CARD_OFF - FACE_UP_H // 2          # below the panel
            row_top = max(row_top, self.table_rect.top + 6)
            near_pot = abs(cx - cx_board) < 170 + row_w_full // 2
            limit_h = (self.pot_top - 8) - row_top if near_pot else FACE_UP_H
        else:
            row_bottom = ay - CARD_OFF + FACE_UP_H // 2       # above the panel
            row_bottom = min(row_bottom, self.size[1] - theme.BAR_H - 10)
            near_board = abs(cx - cx_board) < self.board_area.w // 2 + 40
            top_min = (self.board_area.bottom + 10) if near_board else 10
            top_min = max(top_min, self._plate_top_min(
                anchor, probe_left, row_w_full, row_bottom))
            limit_h = max(40, row_bottom - top_min)
        cap_h = limit_h        # pot / board / rim bound for this row
        scale = max(MIN_ROW_SCALE, min(1.0, limit_h / FACE_UP_H))
        scale = min(scale, max_scale)
        floor_scale = min(MIN_ROW_SCALE, max_scale)
        upward = rim_side or not on_top
        left, cw, ch, gap, row_w = 0, 0, 0, 0, 0
        left_shift = 0     # persisted slide away from an earlier row
        for _ in range(6):
            # width: stay inside the felt ellipse at the row's mid height
            if rim_side:
                mid_y = row_bottom - int(FACE_UP_H * scale) // 2
            elif on_top:
                mid_y = row_top + int(FACE_UP_H * scale) // 2
            else:
                mid_y = (ay - CARD_OFF + FACE_UP_H // 2) \
                    - int(FACE_UP_H * scale) // 2
            half = self._felt_half_width(mid_y)
            scale = max(floor_scale, min(scale, (2 * half - 24) / row_w_full))
            cw, ch = int(FACE_UP_W * scale), int(FACE_UP_H * scale)
            gap = int((FACE_UP_W + 10) * scale)
            row_w = gap * (count - 1) + cw
            # place inside the felt ellipse too — centering on the anchor can
            # push 4/5-card rows past the felt edge onto the rim
            lo, hi = self.area.left + 10, self.area.right - 10 - row_w
            lo = max(lo, cx_board - half + 12)
            hi = min(hi, cx_board + half - 12 - row_w)
            if hi < lo:   # felt narrower than the row even at the floor scale
                lo, hi = self.area.left + 10, self.area.right - 10 - row_w
            left = int(min(max(cx - row_w / 2, lo), hi))
            left = int(min(max(left + left_shift, lo), hi))
            top = row_bottom - ch if upward else row_top
            # rows placed before this one are hard obstacles: slide out of
            # the way within the felt band, else shrink
            rect = pygame.Rect(left, top, row_w, ch)
            clash = next((o for o in obstacles if rect.colliderect(o)), None)
            if clash is not None:
                target = cx - row_w / 2 + left_shift
                limit_slide = max(140, row_w)   # a far slide orphans the row
                shifted = False
                for cand in sorted((clash.right + 6, clash.left - 6 - row_w),
                                   key=lambda c: abs(c - target)):
                    if abs(cand - target) <= limit_slide                             and lo <= cand <= hi and not any(
                            o.colliderect(pygame.Rect(cand, top, row_w, ch))
                            for o in obstacles):
                        left_shift = int(cand - (left - left_shift))
                        shifted = True
                        break
                if shifted:
                    continue
                floor_scale = min(floor_scale, 0.45)
                scale = max(floor_scale, scale * 0.88)
                continue
            if not upward:
                # top-anchored row: keep clear of plates below it
                limit = self._plate_bottom_max(anchor, left, row_w, row_top) \
                    - row_top
                if limit >= ch:
                    break
                limit_h = min(cap_h, max(int(FACE_UP_H * PLATE_CLEAR_FLOOR),
                                         limit))
                floor_scale = min(PLATE_CLEAR_FLOOR, max_scale)
                scale = max(floor_scale,
                            min(max_scale, limit_h / FACE_UP_H))
                continue
            # upward row: keep clear of plates above it
            plate_min = self._plate_top_min(anchor, left, row_w, row_bottom)
            if row_bottom - ch >= plate_min:
                break
            if rim_side and row_bottom - plate_min < int(FACE_UP_H * MIN_ROW_SCALE):
                # a bottom-anchored row shrinks downward, which can never
                # clear a plate above it — give up the rim lane and place the
                # cards below the panel like every other top seat
                rim_side = False
                self._rim_fallback.add(anchor)
                row_top = max(ay + CARD_OFF - FACE_UP_H // 2,
                              self.table_rect.top + 6)
                near_pot = abs(cx - cx_board) < 170 + row_w_full // 2
                limit_h = (self.pot_top - 8) - row_top if near_pot \
                    else FACE_UP_H
                cap_h = limit_h
                scale = min(max(MIN_ROW_SCALE, limit_h / FACE_UP_H),
                            max_scale)
                upward = False
                continue
            top_min = plate_min
            limit_h = min(cap_h, max(int(FACE_UP_H * PLATE_CLEAR_FLOOR),
                                     row_bottom - top_min))
            floor_scale = min(PLATE_CLEAR_FLOOR, max_scale)
            scale = max(floor_scale, min(max_scale, limit_h / FACE_UP_H))
        if upward:
            top = row_bottom - ch     # ch already respects every top_min
        else:
            top = row_top
        return (left, int(top), cw, ch, gap)

    def hole_row_rect(self, anchor, count: int) -> pygame.Rect:
        """Bounding rect of a seat's hole-card row (for hit tests)."""
        left, top, cw, ch, gap = self.hole_row_params(anchor, count)
        return pygame.Rect(left, top, gap * (count - 1) + cw, ch)

    def row_tether(self, anchor, count: int):
        """Endpoints ((x, y) on the row, (x, y) on the owner's plate) of the
        link drawn when a seat's hole-card row sits as near another seat's
        nameplate as its own, else None."""
        row = self.hole_row_rect(anchor, count)
        plate = _plate_rect(anchor)
        own = _rect_gap(row, plate)
        if all(_rect_gap(row, _plate_rect(o)) >= own + OWNER_MARGIN
               for o in self._anchors if o != anchor):
            return None
        x0 = row.centerx
        x1 = min(max(x0, plate.left + 16), plate.right - 16)
        if row.bottom <= plate.top:
            return (x0, row.bottom), (x1, plate.top)
        if row.top >= plate.bottom:
            return (x0, row.top), (x1, plate.bottom)
        x0 = row.right if row.right <= plate.left else row.left
        x1 = plate.left if row.right <= plate.left else plate.right
        return (x0, row.centery), (x1, plate.centery)

    def draw_row_tether(self, surface: pygame.Surface, anchor,
                        count: int) -> None:
        """Brass link from an ambiguous hole-card row to its owner's plate
        (drawn under the plate and cards, so only the span between shows)."""
        ends = self.row_tether(anchor, count)
        if ends is None:
            return
        (x0, y0), (x1, y1) = ends
        pygame.draw.line(surface, theme.ACCENT_DIM, (x0, y0), (x1, y1), 3)
        for x, y in ends:
            pygame.draw.circle(surface, theme.ACCENT_DIM, (x, y), 5)

    def bet_pill_pos(self, anchor) -> tuple[int, int]:
        """Center of a seat's bet pill (lane between panel and cards)."""
        x, y = anchor
        return (x, y + PILL_OFF if self._seat_on_top(anchor) else y - PILL_OFF)

    def _nameplate_fill(self, key, top, bottom) -> pygame.Surface:
        grad = self._panel_grads.get(key)
        if grad is None:
            grad = pygame.Surface((168, 58), pygame.SRCALPHA)
            steps = 6
            for i in range(steps):
                col = theme.mix(top, bottom, i / (steps - 1))
                pygame.draw.rect(grad, col,
                                 (0, i * 58 // steps, 168, 58 // steps + 1),
                                 border_radius=theme.RADIUS_PANEL)
            self._panel_grads[key] = grad
        return grad

    def draw_player_panel(self, surface: pygame.Surface, anchor, name: str, stack: int,
                          bet: int, *, is_dealer: bool, is_turn: bool, folded: bool,
                          all_in: bool, action_label: str | None = None,
                          action_kind: str | None = None, hand_label: str | None = None,
                          winner: bool = False, tag: str | None = None,
                          time: int = 0, cards_left: int | None = None,
                          you: bool = False, flash: float = 0.0) -> None:
        x, y = anchor
        panel = pygame.Rect(0, 0, 168, 58)
        panel.center = (x, y)
        # winner glow
        if winner:
            pulse = 0.5 + 0.5 * math.sin(time / 180)
            glow = pygame.Surface(panel.inflate(26, 26).size, pygame.SRCALPHA)
            pygame.draw.rect(glow, (*theme.WINNER_GLOW, int(38 + 52 * pulse)),
                             glow.get_rect(), border_radius=20)
            surface.blit(glow, panel.inflate(26, 26).topleft)
        # pulsing glow ring around the active player's panel
        if is_turn and not winner:
            pulse = 0.5 + 0.5 * math.sin(time / 260)
            ring = pygame.Surface(panel.inflate(22, 22).size, pygame.SRCALPHA)
            pygame.draw.rect(ring, (*theme.TURN_GLOW, int(46 + 60 * pulse)),
                             ring.get_rect(), width=3, border_radius=20)
            surface.blit(ring, panel.inflate(22, 22).topleft)
        # action flash: a ring in the action's color eases outward and fades
        # for ~0.5 s after a seat acts, so a quick bot call is never missed
        if flash > 0 and not winner:
            col = theme.ACTION_COLORS.get(action_kind or "", theme.ACCENT)
            grow = int(12 * (1 - flash))
            ring_r = panel.inflate(2 * grow + 4, 2 * grow + 4)
            ring = pygame.Surface(ring_r.size, pygame.SRCALPHA)
            pygame.draw.rect(ring, (*col, int(190 * flash)), ring.get_rect(),
                             width=3, border_radius=theme.RADIUS_PANEL + grow)
            surface.blit(ring, ring_r.topleft)
        # soft shadow + gradient fill per state
        surface.blit(self._panel_shadow(panel.size), panel.move(2, 3).topleft)
        if winner:
            fill, border = self._nameplate_fill(
                "winner", theme.PLATE_WINNER_TOP, theme.PLATE_WINNER_BOT), \
                theme.WINNER_GLOW
        elif is_turn:
            fill, border = self._nameplate_fill(
                "turn", theme.PLATE_TURN_TOP, theme.PLATE_TURN_BOT), \
                theme.YOUR_TURN
        elif folded:
            fill, border = self._nameplate_fill(
                "folded", theme.PLATE_FOLDED_TOP, theme.PLATE_FOLDED_BOT), \
                theme.PLATE_FOLDED_BORDER
        else:
            fill, border = self._nameplate_fill(
                "normal", theme.mix(theme.PANEL, (255, 255, 255), 0.05),
                theme.PANEL_DARK), (theme.ACCENT_DIM if you
                                    else theme.PANEL_LIGHT)
        surface.blit(fill, panel.topleft)
        pygame.draw.rect(surface, border, panel, 2, border_radius=theme.RADIUS_PANEL)
        # opaque sheen: the display surface ignores per-draw alpha
        sheen = theme.mix(fill.get_at((panel.w // 2, 3))[:3], (255, 255, 255), 0.08)
        pygame.draw.line(surface, sheen, (panel.x + 10, panel.y + 2),
                         (panel.right - 10, panel.y + 2))

        name_col = theme.PLATE_DIM_TEXT if folded else theme.TEXT
        stack_col = theme.PLATE_DIM_TEXT2 if folded else theme.ACCENT
        # clamp long names so they never collide with the tag/status label
        f_name = self._font(17)
        reserved = fonts.font(12, bold=False).size(tag)[0] + 12 if tag \
            else fonts.font(14, bold=False).size("All-in")[0]
        name = self._fit_line(f_name, name,
                              max(60, panel.width - 20 - reserved))
        surface.blit(f_name.render(name, True, name_col),
                     (panel.x + 10, panel.y + 7))
        # stack amount with a mini chip stack (Royale palette)
        if cards_left is not None:      # card games have no chips: show hand size
            st = self._font(16, bold=True, serif=True).render(
                f"{cards_left} card{'s' if cards_left != 1 else ''}", True,
                stack_col)
            st_x = panel.x + 10
        else:
            theme.draw_money_badge(surface, (panel.x + 20, panel.y + 40),
                                   stack, r=10)
            st = self._font(16, bold=True, serif=True).render(
                theme.fmt(stack), True, stack_col)
            st_x = panel.x + 35
        surface.blit(st, (st_x, panel.y + 30))
        stack_right = st_x + st.get_width()
        # personality tag for bots, top-right corner
        if tag:
            f_tag = self._font(12, bold=you)
            tg = f_tag.render(tag, True,
                              theme.PLATE_DIM_TEXT if folded else
                              (theme.ACCENT if you else theme.ACCENT_DIM))
            surface.blit(tg, (panel.right - 8 - tg.get_width(), panel.y + 9))
        # status / action label on the right; steps left of the dealer chip
        f_act = self._font(14, bold=False)
        label_right = panel.right - (34 if is_dealer else 8)
        if folded:
            surface.blit(f_act.render("Folded", True,
                                      theme.mix(theme.ACTION_COLORS["fold"],
                                                (0, 0, 0), 0.1)),
                         (label_right - f_act.size("Folded")[0], panel.y + 33))
        elif all_in:
            lbl = f_act.render("All-in", True, theme.ALL_IN_COL)
            surface.blit(lbl, (label_right - lbl.get_width(), panel.y + 33))
        elif action_label:
            col = theme.ACTION_COLORS.get(action_kind or "", theme.TEXT_DIM)
            label = f_act.render(action_label, True, col)
            # never run into the stack text: drop the amount if it won't fit
            if label.get_width() > label_right - stack_right - 8:
                label = f_act.render((action_kind or "").replace("_", "-")
                                     .capitalize(), True, col)
            surface.blit(label, (label_right - label.get_width(), panel.y + 33))
        if is_dealer:
            b = pygame.Rect(0, 0, 20, 20)
            b.bottomright = (panel.right - 6, panel.bottom - 6)
            pygame.draw.circle(surface, theme.DEALER_BTN_BG, b.center, 10)
            pygame.draw.circle(surface, theme.DEALER_BTN_TEXT, b.center, 10, 1)
            surface.blit(self._font(13, serif=True)
                         .render("D", True, theme.DEALER_BTN_TEXT),
                         (b.centerx - 5, b.centery - 8))
        # hand label at showdown, on the side away from the cards
        if hand_label:
            f_hand = self._font(14, bold=False)
            hl = f_hand.render(hand_label, True,
                               theme.WINNER_GLOW if winner else theme.TEXT_DIM)
            box = hl.get_rect().inflate(16, 6)
            box.midbottom = (x, panel.top - 5)
            # opposite the cards; but the top row of seats has no room above
            # (the results pill lives there), so its label drops into the lane
            # between plate and cards instead of hiding under the pill
            if self._rim_side_row(anchor) or not self._seat_on_top(anchor)                     or box.top < theme.RESULTS_Y + 36:
                box.midtop = (x, panel.bottom + 5)
            theme.draw_pill(surface, box, bg=theme.HINT_BG,
                            border=theme.WINNER_GLOW if winner else theme.BORDER)
            surface.blit(hl, hl.get_rect(center=box.center))
        # street bet chip pill in the lane between panel and cards
        if bet > 0:
            pill_x, pill_y = self.bet_pill_pos(anchor)
            self.draw_bet_pill(surface, pill_x, pill_y, bet)

    def draw_status_pill(self, surface, anchor, text_: str,
                         color=None, pulse: bool = False) -> None:
        """Small turn / waiting pill attached to the acting player's
        nameplate — replaces the old banner that covered the board."""
        col = color or theme.TEXT
        # the old +-2px font pulse re-rasterised the text every frame and made
        # the label shimmer; the border breathes instead and the glyphs hold still
        f = self._font(theme.STATUS_FONT, bold=True)
        t = f.render(text_, True, col)
        box = t.get_rect().inflate(24, 12)
        if self._seat_on_top(anchor):
            box.midbottom = (anchor[0], anchor[1] - 42)   # clear of the turn ring
        else:
            box.midtop = (anchor[0], anchor[1] + 42)
        border = theme.BORDER
        if pulse:
            breath = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() / 260)
            border = theme.mix(theme.ACCENT_DIM, theme.GOLD_PALE, breath)
        theme.draw_pill(surface, box, border=border,
                        bg=theme.PILL_BG, border_w=2 if pulse else 1)
        surface.blit(t, t.get_rect(center=box.center))

    def draw_bet_pill(self, surface: pygame.Surface, x: int, y: int, amount: int,
                      alpha: int = 255) -> None:
        """Bet amount pill with a mini chip stack. `alpha` < 255 renders it
        translucent (used for the live raise preview)."""
        f = self._font(15)
        label = f.render(theme.fmt(amount), True, theme.TEXT)
        pill = pygame.Rect(0, 0, 44 + label.get_width(), 24)
        pill.center = (x, y)
        if alpha >= 255:
            self._paint_bet_pill(surface, pill, label, amount)
            return
        ghost = pygame.Surface(pill.inflate(8, 8).size, pygame.SRCALPHA)
        self._paint_bet_pill(ghost, pygame.Rect(4, 4, pill.w, pill.h),
                             label, amount)
        ghost.set_alpha(alpha)
        surface.blit(ghost, (x - ghost.get_width() // 2,
                             y - ghost.get_height() // 2))

    def _paint_bet_pill(self, target: pygame.Surface, pill: pygame.Rect,
                        label: pygame.Surface, amount: int) -> None:
        theme.draw_pill(target, pill, border=theme.PANEL_LIGHT,
                        bg=theme.BET_PILL_BG, shadow_alpha=70)
        # chip / plaque badge overhanging the pill's left end
        theme.draw_money_badge(target, (pill.x + 12, pill.centery), amount, r=14)
        target.blit(label, (pill.x + 31, pill.centery - label.get_height() // 2))

    @staticmethod
    def _chip_color(amount: int) -> tuple[int, int, int]:
        """Color of the largest chip denomination in `amount` (theme-driven)."""
        chips = theme.chip_breakdown(amount)
        return chips[0][0] if chips else theme.CHIP_COLORS[-1][0]

    # ---------- cards ----------

    def draw_hole_cards(self, surface: pygame.Surface, anchor, count: int,
                        cards: list[Card] | None = None,
                        hidden: bool = False, skip_idx: set[int] | None = None,
                        selected: set[int] | None = None,
                        hover_idx: int | None = None,
                        emphasis: set[str] | None = None,
                        lift_selected: int = 0,
                        dim_unselected: bool = False,
                        discard: bool = False) -> None:
        """`count` drives the row (hidden seats still show face-down backs);
        `cards` carries the parsed hole cards when they are face-up.
        `emphasis` (winning card codes at showdown) lifts + rings those
        cards and dims the rest of the revealed hand. `selected` cards also
        rise by `lift_selected` px (a hover adds 4 more); `dim_unselected`
        darkens the rest while any card is selected (Mau-Mau: playable cards
        stand out). With `discard` (draw phase) the `selected` cards are the
        ones being thrown away: they dim and carry a red ring and X badge, as
        a gold ring would read as 'keep'."""
        cards = cards or []
        left, top, cw, ch, gap = self.hole_row_params(anchor, count)
        skip = skip_idx or set()
        sel = selected or set()

        def rise(i: int) -> int:
            """Vertical offset of card i from selection / hover."""
            if i in sel:
                return -(lift_selected + (4 if i == hover_idx else 0))
            return -6 if i == hover_idx else 0

        for i in range(count):
            if i in skip:
                continue
            lift = -4 if (emphasis is not None and i < len(cards)
                          and cards[i].code in emphasis) else 0
            pos = (left + i * gap, top + rise(i) + lift)
            if hidden or i >= len(cards):
                surface.blit(self.renderer.back((cw, ch)), pos)
            else:
                surf = self.renderer.face(cards[i], (cw, ch))
                if emphasis is not None and lift == 0:
                    surf = self._dim_card(surf)
                elif dim_unselected and sel and i not in sel:
                    surf = self._dim_card(surf)
                if discard and i in sel:
                    surf = self._dim_card(surf)
                surface.blit(surf, pos)
            if lift:
                ring = pygame.Rect(pos, (cw, ch))
                pygame.draw.rect(surface, theme.ACCENT, ring, 2,
                                 border_radius=8)
                pygame.draw.rect(surface,
                                 theme.mix(theme.ACCENT, (0, 0, 0), 0.4),
                                 ring.inflate(4, 4), 1,
                                 border_radius=10)
        for i in sel:
            if i in skip:
                continue
            rect = pygame.Rect(left + i * gap, top + rise(i), cw, ch)
            pygame.draw.rect(surface, theme.BAD if discard else theme.ACCENT,
                             rect, 3, border_radius=8)
            if discard:
                self._draw_discard_badge(surface, rect)

    @staticmethod
    def _draw_discard_badge(surface: pygame.Surface, card: pygame.Rect) -> None:
        """Round red X on a card's top-right corner: 'this one is replaced'."""
        cx, cy = card.right - 3, card.top + 3
        pygame.draw.circle(surface, theme.BAD, (cx, cy), 10)
        pygame.draw.circle(surface, theme.TEXT, (cx, cy), 10, 1)
        for dx, dy in ((-3, -3), (-3, 3)):
            pygame.draw.line(surface, theme.TEXT, (cx + dx, cy + dy),
                             (cx - dx, cy - dy), 2)

    # ---------- side panels ----------

    @staticmethod
    def _fit_line(font: pygame.font.Font, line: str, max_w: int) -> str:
        """Truncate at a word boundary so names stay readable."""
        if font.size(line)[0] <= max_w:
            return line
        while line and font.size(line + "...")[0] > max_w:
            cut = line.rfind(" ")
            line = line[:cut] if cut > 0 else line[:-1]
        return line + "..."

    def _side_panel(self, surface: pygame.Surface, rect: pygame.Rect,
                    title: str) -> None:
        """Action-log / chat panel: shadow + gradient backing consistent
        with the nameplates, gold title rule."""
        surface.blit(self._panel_shadow(rect.size, 10, 90),
                     rect.move(2, 3).topleft)
        key = ("side", rect.w, rect.h)
        grad = self._panel_grads.get(key)
        if grad is None:
            grad = pygame.Surface(rect.size, pygame.SRCALPHA)
            steps = max(2, rect.h // 6)
            for i in range(steps):
                col = theme.mix(theme.LOG_PANEL, theme.PANEL_DARK,
                                i / (steps - 1))
                pygame.draw.rect(grad, (*col, 215),
                                 (0, i * rect.h // steps, rect.w,
                                  rect.h // steps + 1),
                                 border_radius=8)
            self._panel_grads[key] = grad
        surface.blit(grad, rect.topleft)
        pygame.draw.rect(surface, theme.PANEL_LIGHT, rect, 1,
                         border_radius=8)
        f_head = self._font(15)
        surface.blit(f_head.render(title, True, theme.ACCENT),
                     (rect.x + 10, rect.y + 6))
        pygame.draw.line(surface, theme.ACCENT_DIM, (rect.x + 10, rect.y + 25),
                         (rect.x + 10 + f_head.size(title)[0], rect.y + 25), 1)

    def log_panel_rect(self) -> pygame.Rect:
        w = panel_width_for(self.size[0])
        return pygame.Rect(self.size[0] - w - 12, 40, w, 300)

    def chat_panel_rect(self) -> pygame.Rect:
        w = panel_width_for(self.size[0])
        return pygame.Rect(self.size[0] - w - 12, 348, w, 132)

    # (verb as it appears in the log, ACTION_COLORS key): scanned in order
    LOG_VERBS = ((" folded", "fold"), (" checked", "check"),
                 (" passes", "check"), (" called", "call"),
                 (" raised to", "raise"), (" bet ", "bet"),
                 (" all-in", "all_in"), (" draws", "draw"),
                 (" stands pat", "draw"))

    @classmethod
    def log_color(cls, line: str, you: str | None = None):
        """Log line colour: street/deal lines bright, results gold, actions
        in the same colours as the nameplate action labels."""
        if line.startswith("\u2014"):
            return theme.ACCENT
        if " wins" in line:
            return theme.GOOD if you and line.startswith(you) \
                else theme.WINNER_GLOW
        low = line.lower()
        for verb, kind in cls.LOG_VERBS:
            if verb in low:
                return theme.ACTION_COLORS[kind]
        if "dealt" in low or low.startswith("showdown"):
            return theme.TEXT
        return theme.TEXT_DIM

    def draw_log_panel(self, surface: pygame.Surface, lines: list[str],
                       rect: pygame.Rect | None = None,
                       you: str | None = None) -> None:
        """Scrolling-style action log, most recent at the bottom."""
        rect = rect or self.log_panel_rect()
        self._side_panel(surface, rect, "Action log")
        f = fonts.font(14, bold=False)
        max_w = rect.width - 20
        y = rect.y + 31
        show = lines[-14:]
        for i, line in enumerate(show):
            col = self.log_color(line, you)
            rendered = f.render(self._fit_line(f, line, max_w), True, col)
            # older lines fade out toward the top
            fade = 0.6 + 0.4 * ((i + 1) / len(show))
            rendered.set_alpha(int(255 * fade))
            surface.blit(rendered, (rect.x + 10, y))
            y += 19

    def draw_chat_panel(self, surface: pygame.Surface, lines: list[str],
                        rect: pygame.Rect | None = None) -> None:
        """Table chat, newest at the bottom (LAN and local games)."""
        rect = rect or self.chat_panel_rect()
        self._side_panel(surface, rect, "Table chat")
        f = fonts.font(13, bold=False)
        max_w = rect.width - 20
        y = rect.y + 32
        show = lines[-6:]
        if not show:
            hint = f.render("Press T to chat", True, theme.TEXT_DIM)
            surface.blit(hint, hint.get_rect(
                center=(rect.centerx, rect.y + 16 + rect.h // 2)))
        for i, line in enumerate(show):
            rendered = f.render(self._fit_line(f, line, max_w), True,
                                theme.TEXT)
            fade = 0.55 + 0.45 * ((i + 1) / len(show))
            rendered.set_alpha(int(255 * fade))
            surface.blit(rendered, (rect.x + 10, y))
            y += 18
