"""Centralized visual theme: colors, fonts, sizes. Tweak the look here."""
from __future__ import annotations

import math
import random

import pygame

# Window: the logical layout surface. The OS window is SCALED to fit the
# screen and is freely resizable; this size never changes at runtime.
WINDOW_SIZE = (1280, 800)
FPS = 60
TABLE_TITLE = "PyPoker 007"

# Layout: the right-hand column is reserved for the action-log / chat panels
# so table seats can never slide underneath them (the exact width is
# responsive now — see gfx.table.panel_width_for; this remains the design
# reference for the default 1280-wide canvas).
SIDEBAR_W = 270

# Corner radii
RADIUS_PANEL = 14
RADIUS_BTN = 10
RADIUS_PILL = 12

# Game-screen furniture: the top band holds the title + hand-results pill,
# the bottom band is the docked action bar; neither is ever covered by seats.
HEADER_Y = 28        # center-y of the mode / hand / blinds title
RESULTS_Y = 48       # top-y of the hand-results pill (below the title)
BAR_H = 84           # docked bottom action-bar height
STATUS_FONT = 19     # turn / waiting pill text size

# Palette — "Casino Royale": warm near-black marble chrome, champagne-gold
# trim, deep petrol-teal felt, ivory cards with black-and-gold backs.
FELT_GREEN = (12, 74, 70)
FELT_DARK = (5, 35, 33)
TABLE_RIM = (30, 28, 27)         # black padded-leather rail
TABLE_RIM_DARK = (12, 11, 11)
TABLE_RIM_LIGHT = (96, 88, 80)   # sheen along the rail's padded top
BACKGROUND = (14, 15, 17)
PANEL = (32, 31, 32)
PANEL_LIGHT = (54, 51, 47)
PANEL_DARK = (23, 22, 24)
BORDER = (74, 67, 52)            # dark bronze
TEXT = (241, 237, 227)           # warm ivory
TEXT_DIM = (158, 152, 141)
ACCENT = (222, 186, 110)         # champagne gold
ACCENT_DIM = (164, 134, 76)      # brass
GOLD_PALE = (247, 230, 182)
GOOD = (112, 180, 122)           # muted sage
BAD = (204, 66, 70)              # crimson
YOUR_TURN = (232, 198, 122)      # champagne — your move glows gold
TURN_GLOW = (232, 198, 122)
ALL_IN_COL = (216, 148, 72)      # copper
WINNER_GLOW = (255, 226, 140)
LOG_PANEL = (22, 21, 23)

# Action-label colors on player panels (by action kind)
ACTION_COLORS = {
    "fold": (172, 124, 122),
    "check": (172, 178, 186),
    "call": (134, 190, 142),
    "bet": ACCENT,
    "raise": ACCENT,
    "all_in": ALL_IN_COL,
    "draw": (126, 178, 172),     # petrol ice
}

# Card faces
CARD_BACK_MAIN = (22, 24, 28)    # near-black card back
CARD_BACK_ACCENT = (54, 58, 66)  # charcoal sheen
CARD_BACK_TRIM = (198, 164, 96)  # champagne pinstripe on the card back
CARD_BACK_EMBLEM = (226, 214, 182)  # center spade glyph on the back
CARD_FACE_BG = (250, 247, 238)
CARD_FACE_BG_LOW = (238, 234, 222)
CARD_BORDER = (142, 137, 124)
CARD_HAIRLINE = (208, 202, 188)
RED_SUIT = (190, 34, 48)         # deep crimson
BLACK_SUIT = (30, 30, 36)

# ---------- table styles (Settings screen) ----------
# Felt colorways: each recolors the playing surface only — the wooden rim,
# room scene and gold trim stay Royale. `set_felt_style` repoints the live
# FELT_GREEN/FELT_DARK so every renderer picks the choice up on its next
# (cache-keyed) rebuild.
FELT_STYLES: dict[str, dict] = {
    "royale": {"label": "Royale", "felt": (12, 74, 70),
               "felt_dark": (5, 35, 33)},
    "emerald": {"label": "Emerald", "felt": (20, 96, 56),
                "felt_dark": (8, 42, 26)},
    "midnight": {"label": "Midnight", "felt": (30, 62, 108),
                 "felt_dark": (12, 26, 50)},
}

# Card-back colorways: same elegant construction (crosshatch ground, double
# pinstripe, ringed emblem) in three materials.
CARD_BACKS: dict[str, dict] = {
    "royale": {"label": "Onyx", "main": CARD_BACK_MAIN,
               "accent": CARD_BACK_ACCENT, "trim": CARD_BACK_TRIM,
               "emblem": CARD_BACK_EMBLEM},
    "crimson": {"label": "Ruby", "main": (58, 15, 21),
                "accent": (88, 28, 36), "trim": (222, 186, 110),
                "emblem": (244, 226, 184)},
    "midnight": {"label": "Cobalt", "main": (16, 26, 50),
                 "accent": (38, 56, 94), "trim": (176, 190, 216),
                 "emblem": (214, 226, 244)},
}

_active_felt = "royale"
_active_back = "royale"


def set_felt_style(key: str) -> None:
    """Activate a felt colorway (unknown keys keep the current one)."""
    global _active_felt, FELT_GREEN, FELT_DARK
    style = FELT_STYLES.get(key)
    if style is None:
        return
    _active_felt = key
    FELT_GREEN = tuple(style["felt"])
    FELT_DARK = tuple(style["felt_dark"])


def felt_style() -> str:
    return _active_felt


def set_card_back(key: str) -> None:
    """Activate a card-back colorway (unknown keys keep the current one)."""
    global _active_back
    if key in CARD_BACKS:
        _active_back = key


def card_back_key() -> str:
    return _active_back


def active_card_back() -> dict:
    return CARD_BACKS[_active_back]

# Chrome transients: the few colors that used to live at draw sites, pulled
# here so the whole look stays tunable from this file.
PILL_BG = (12, 13, 15, 200)      # generic dark pill fill (SRCALPHA)
DANGER_BG = (36, 14, 16, 190)    # error toast / danger pill fill
RESULTS_BG = (26, 22, 12, 190)   # gold-tinted winner banner fill
HINT_BG = (0, 0, 0, 130)         # hand-hint pill fill
CHAT_INPUT_BG = (12, 13, 15, 235)
BET_PILL_BG = (16, 16, 18, 235)  # street-bet pill fill
SHOWDOWN_DIM = (122, 124, 128)    # RGB multiplier dimming unused showdown cards
OVERLAY_BG = (10, 10, 13, 200)   # game-over / modal dim
FADE = (8, 8, 10)                # screen-transition fade
INK = (18, 15, 9)                # deep warm shadow under gold display text
SELECTED_BG = (112, 90, 42)      # gold-tinted selected button
SELECTED_DIM = (90, 72, 36)
DANGER_BTN = (152, 60, 56)
DANGER_BTN_DIM = (124, 48, 46)
DANGER_BORDER = (170, 88, 82)
BTN_TEXT_DARK = (34, 28, 14)     # label on gold fills
BTN_DISABLED_BG = (38, 37, 40)
BTN_DISABLED_BORDER = (54, 53, 56)
BACKDROP_TOP = (10, 10, 12)      # static-screen backdrop gradient
BACKDROP_BOTTOM = (31, 30, 32)

# The room around the table: a warm, chandelier-lit high-roller salon with
# gilt pilasters, and a black-tie gallery standing behind the far rail. The
# wall is lit (mid-low value) so the dark suits read against it.
ROOM_WALL_TOP = (24, 17, 12)        # wall above the chandeliers
ROOM_WALL_LIT = (92, 63, 36)        # wall behind the crowd, in the light
ROOM_FLOOR = (20, 14, 10)           # carpet below the table line
ROOM_WARM = (196, 150, 88)          # amber light falling on the wall
ROOM_DARKNESS = (8, 8, 9)           # shadowed corners / unlit figures
SILHOUETTE = (17, 15, 15)           # black-tie suits
SILHOUETTE_WARM = (128, 92, 54)     # warm rim light on a shoulder
SILHOUETTE_SHIRT = (206, 196, 176)  # dress-shirt front
SKIN_TONES = ((176, 128, 98), (150, 104, 76), (118, 80, 58),
              (192, 150, 120), (92, 62, 46))
HAIR_TONES = ((26, 20, 17), (54, 38, 26), (120, 96, 62), (150, 148, 142))
DRESS_TONES = ((112, 26, 32), (22, 58, 46), (132, 104, 56), (24, 22, 30))
LAMP_LIGHT = (234, 198, 128)        # chandelier glow
CRYSTAL = (255, 238, 200)           # chandelier crystal highlights
SCONCE = (228, 180, 108)            # wall-sconce candles
PILASTER = (138, 108, 68)           # gilt pilaster (drawn translucent)

# Nameplate states (vertical gradient fills on the table renderer)
PLATE_WINNER_TOP = (88, 70, 26)
PLATE_WINNER_BOT = (60, 48, 20)
PLATE_TURN_TOP = (84, 74, 44)
PLATE_TURN_BOT = (60, 53, 32)
PLATE_FOLDED_TOP = (30, 30, 34)
PLATE_FOLDED_BOT = (24, 24, 28)
PLATE_FOLDED_BORDER = (56, 56, 62)
PLATE_DIM_TEXT = (128, 124, 116)
PLATE_DIM_TEXT2 = (104, 100, 94)
DEALER_BTN_BG = (242, 236, 222)  # ivory dealer button
DEALER_BTN_TEXT = (30, 26, 18)

# Card geometry (base size; renderer scales on demand)
CARD_W = 72
CARD_H = 104
CARD_RADIUS = 8

# Chips — clay chips matching the film's screen-used props: a colored body,
# striped rim inserts, eight crown motifs in the band, a ring around the
# ivory inlay printed with the value.
CHIP_COLORS = [  # (base, rim inserts, denomination)
    ((30, 28, 31), (222, 92, 52), 100_000),  # black / orange
    ((206, 80, 72), (34, 26, 26), 25_000),   # salmon red / black
    ((104, 174, 208), (22, 22, 26), 5_000),  # sky blue / black
    ((60, 54, 168), (54, 170, 160), 500),    # blue-violet / teal
    ((18, 44, 36), (150, 210, 188), 25),     # dark green / mint
    ((214, 38, 34), (244, 124, 72), 5),      # red / orange
]

# Per-value details measured from photos of the props (text upright):
# insert count, centre of the first insert (degrees clockwise from 3 o'clock;
# the rest evenly spaced), insert arc length and centred stripe arc length
# (degrees), stripe color, and the trim color of the crowns + inlay ring
# (None: a dark shade of the body). The eight crowns sit at 12, 3, 6,
# 9 o'clock and the diagonals.
CHIP_STYLE = {
    100_000: dict(inserts=6, offset=47, width=29, stripe_w=5,
                  stripe=(246, 238, 222), trim=(222, 92, 52)),
    25_000: dict(inserts=4, offset=45, width=33, stripe_w=8.5,
                 stripe=(214, 54, 40), trim=None),
    5_000: dict(inserts=3, offset=109, width=40, stripe_w=7,
                stripe=(170, 226, 196), trim=None),
    500: dict(inserts=8, offset=25, width=20, stripe_w=5.5,
              stripe=(20, 20, 22), trim=(54, 170, 160)),
    25: dict(inserts=4, offset=0, width=29, stripe_w=5,
             stripe=(34, 52, 150), trim=(150, 210, 188)),
    5: dict(inserts=3, offset=90, width=40, stripe_w=9,
            stripe=(178, 150, 118), trim=(244, 124, 72)),
}
CHIP_INSERT_DEPTH = 0.055   # inserts run from 94.5% of the radius to the edge


def mix(a: tuple[int, int, int], b: tuple[int, int, int],
        t: float) -> tuple[int, int, int]:
    """Linear blend between two RGB colors (t=0 -> a, t=1 -> b)."""
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def chip_edge(base: tuple[int, int, int]) -> tuple[int, int, int]:
    """Edge-spot color for a chip base (see CHIP_COLORS)."""
    for entry in CHIP_COLORS:
        if entry[0] == base:
            return entry[1]
    return ACCENT


# Plaques — marbled lacquer rectangles with a gold frame and three
# overlapping discs behind the value, for money above the chips.
PLAQUES = [  # (value, lacquer, center disc, side discs), largest first
    (1_000_000, (44, 34, 150), (214, 58, 48), (226, 214, 140)),   # blue
    (500_000, (196, 32, 40), (52, 176, 138), (168, 226, 196)),    # red
]
PLAQUE_MIN = PLAQUES[-1][0]


def top_plaque(amount: int) -> int:
    """Largest plaque value `amount` reaches (0 when it is chips only)."""
    return next((v for v, *_ in PLAQUES if amount >= v), 0)


def fmt(n: int) -> str:
    """Money formatting: thousands separators everywhere chips are shown."""
    return f"{int(n):,}"


def fmt_short(n: int) -> str:
    """Compact money for tight labels: 9,000 / 20K / 12.5K / 1.5M. Only
    abbreviates when exact at one decimal (12,345 stays 12,345), so it never
    rounds a call amount or up to "1000K"."""
    n = int(n)
    for div, suffix in ((1_000_000, "M"), (1_000, "K")):
        if (n % (div // 10) == 0
                and (n >= div if div > 1_000 else 10_000 <= n < 1_000_000)):
            return f"{n / div:.1f}".rstrip("0").rstrip(".") + suffix
    return fmt(n)


def chip_breakdown(amount: int) -> list[tuple[tuple[int, int, int], int]]:
    """Greedy chip-stack representation for display: (base color, count)."""
    out = []
    for base, _edge, denom in CHIP_COLORS:
        n, amount = divmod(amount, denom)
        if n:
            out.append((base, n))
    return out


_SS = 3                      # supersampling factor for the cached art
_chip_cache: dict[tuple, pygame.Surface] = {}
_plaque_cache: dict[tuple, pygame.Surface] = {}
_INLAY = (238, 228, 206)     # ivory center inlay
_INLAY_INK = (150, 36, 30)   # printed denomination
_STRIPE = (246, 238, 222)    # light stripe inside the rim inserts


def _fit(t: pygame.Surface, max_w: float) -> pygame.Surface:
    """Shrink rendered text to `max_w` wide (long values like 100,000)."""
    if t.get_width() <= max_w:
        return t
    k = max_w / t.get_width()
    return pygame.transform.smoothscale(
        t, (int(max_w), max(1, int(t.get_height() * k))))


def _chip_denom(base) -> int | None:
    for entry in CHIP_COLORS:
        if entry[0] == base:
            return entry[2]
    return None


def _crown(size: int, color) -> pygame.Surface:
    """Upright crown motif (three ball-tipped prongs on a band)."""
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    pts = [(0.14, 0.86), (0.14, 0.46), (0.32, 0.62), (0.5, 0.28),
           (0.68, 0.62), (0.86, 0.46), (0.86, 0.86)]
    pygame.draw.polygon(s, color, [(x * size, y * size) for x, y in pts])
    for bx, by in ((0.14, 0.38), (0.5, 0.18), (0.86, 0.38)):
        pygame.draw.circle(s, color, (bx * size, by * size), size * 0.09)
    return s


def _chip_art(base, edge, r: int, spin_step: int) -> pygame.Surface:
    """Clay chip in the film-prop style: rim inserts with a light stripe,
    crown motifs in the band and an ivory inlay with the printed value.
    Detail drops out as the chip shrinks; drawn at _SS x and smoothed."""
    R = r * _SS
    size = 2 * R + 2 * _SS
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size / 2
    spin = spin_step * math.tau / 32
    pygame.draw.circle(s, base, (c, c), R)
    # rim inserts: evenly spaced blocks at the edge, count set by the value
    denom = _chip_denom(base)
    style = CHIP_STYLE.get(denom, {})
    n = style.get("inserts", 8)
    half = math.radians(style.get("width", 18) / 2)
    first = spin + math.radians(style.get("offset", 0))
    trim = style.get("trim")
    # true depth at large sizes, but never under 1.6 px so small chips show it
    ri = R - max(R * CHIP_INSERT_DEPTH, 1.6 * _SS)

    def band(a, h):
        """Curved rim segment (annular sector) centred on angle a."""
        steps = max(2, int(math.degrees(2 * h) / 3))
        arc = [a - h + 2 * h * i / steps for i in range(steps + 1)]
        return ([(c + R * math.cos(t), c + R * math.sin(t)) for t in arc]
                + [(c + ri * math.cos(t), c + ri * math.sin(t))
                   for t in reversed(arc)])

    for k in range(n):
        a = first + k * math.tau / n
        pygame.draw.polygon(s, edge, band(a, half))
        if r >= 10:
            pygame.draw.polygon(s, style.get("stripe", _STRIPE),
                                band(a, math.radians(style.get("stripe_w", 5) / 2)))
    # eight crown motifs filling the band out to just inside the inserts
    if r >= 12:
        crown_col = trim or mix(base, (0, 0, 0), 0.62)
        cs = max(4, int(R * 0.25))
        motif = _crown(cs, crown_col)
        for k in range(8):
            a = spin + k * math.pi / 4
            rot = pygame.transform.rotate(motif, -90 - math.degrees(a))
            px, py = c + R * 0.77 * math.cos(a), c + R * 0.77 * math.sin(a)
            s.blit(rot, rot.get_rect(center=(px, py)))
    # ivory inlay with a dark seat ring and a printed gold ring
    # small chips get a smaller inlay so the body color still reads
    k = 0.555 if r >= 12 else 0.42
    seat = trim or mix(base, (0, 0, 0), 0.55)
    pygame.draw.circle(s, seat, (c, c), R * (k + 0.045))
    pygame.draw.circle(s, _INLAY, (c, c), R * k)
    if r >= 12:
        pygame.draw.circle(s, (196, 158, 88), (c, c), R * 0.47,
                           max(1, _SS // 2 + (r >= 20)))
    if denom is not None and r >= 16:
        from . import fonts
        f = fonts.font(max(6, int(R * 0.30)), bold=True, serif=True)
        t = _fit(f.render(fmt(denom), True, _INLAY_INK), R * 0.80)
        s.blit(t, t.get_rect(center=(c, c + R * 0.02)))
        if r >= 30:
            fs = fonts.font(max(6, int(R * 0.105)), bold=True, serif=True)
            for word, dy in (("PYPOKER", -0.30), ("007", 0.31)):
                tw = fs.render(word, True, (120, 96, 70))
                s.blit(tw, tw.get_rect(center=(c, c + R * dy)))
    # clay edge: dark outline, faint lit rim
    pygame.draw.circle(s, mix(base, (0, 0, 0), 0.4), (c, c), R, _SS)
    pygame.draw.circle(s, (255, 255, 255, 40), (c, c), R - _SS, _SS)
    out = 2 * r + 2
    return pygame.transform.smoothscale(s, (out, out))


def draw_chip(surface: pygame.Surface, center, radius: int,
              base: tuple[int, int, int], *, edge: tuple[int, int, int] | None = None,
              spin: float = 0.0) -> None:
    """Top-down clay chip (see _chip_art). `spin` rotates the rim pattern
    so flying or stacked chips never look stamped from the same mold.
    The art is cached per (color, radius, spin step)."""
    edge = edge or chip_edge(base)
    r = max(3, int(radius))
    step = int(round((spin % math.tau) / math.tau * 32)) % 32
    key = (base, edge, r, step)
    art = _chip_cache.get(key)
    if art is None:
        art = _chip_cache[key] = _chip_art(base, edge, r, step)
    surface.blit(art, art.get_rect(center=(int(center[0]), int(center[1]))))


def _plaque_art(w: int, h: int, value: int) -> pygame.Surface:
    """Top-down plaque in the film-prop style: marbled lacquer, bevel,
    gold frame with corner scrolls, three overlapping discs behind the
    value and the house name. Detail drops out as it shrinks."""
    W, H = w * _SS, h * _SS
    rad = max(_SS, int(min(W, H) * 0.13))
    _v, lacquer, disc_mid, disc_side = next(p for p in PLAQUES if p[0] == value)
    body = pygame.Surface((W, H), pygame.SRCALPHA)
    body.fill(lacquer)
    # marbling: soft light/dark blotches, blurred by a down/up scale
    rng = random.Random(5)
    marble = pygame.Surface((W, H), pygame.SRCALPHA)
    for _ in range(46):
        col = ((*mix(lacquer, (255, 255, 255), 0.4), 46) if rng.random() < 0.55
               else (*mix(lacquer, (0, 0, 0), 0.55), 52))
        ew, eh = rng.uniform(0.15, 0.5) * W, rng.uniform(0.06, 0.22) * H
        pygame.draw.ellipse(marble, col, (rng.uniform(-0.2, 1) * W,
                                          rng.uniform(-0.1, 1) * H, ew, eh))
    small = (max(2, W // 12), max(2, H // 12))
    body.blit(pygame.transform.smoothscale(
        pygame.transform.smoothscale(marble, small), (W, H)), (0, 0))
    gold = (214, 178, 96)
    lw = max(1, int(H * 0.012))
    # bevel: light inner edge, dark outline
    bevel = pygame.Surface((W, H), pygame.SRCALPHA)
    pygame.draw.rect(bevel, (*mix(lacquer, (255, 255, 255), 0.5), 60),
                     bevel.get_rect().inflate(
        -int(H * 0.05), -int(H * 0.05)), max(1, int(H * 0.025)),
        border_radius=rad)
    body.blit(bevel, (0, 0))
    if h >= 12:
        m = int(H * 0.11)
        frame = pygame.Rect(m, m, W - 2 * m, H - 2 * m)
        pygame.draw.rect(body, gold, frame, lw, border_radius=max(1, rad // 2))
        if h >= 40:
            cr = int(H * 0.055)
            for fx, fy, sx, sy in ((frame.left, frame.top, 1, 1),
                                   (frame.right, frame.top, -1, 1),
                                   (frame.left, frame.bottom, 1, -1),
                                   (frame.right, frame.bottom, -1, -1)):
                # corner scroll: a curl and a leaf sweeping along each edge
                cx, cy = fx + sx * cr * 1.6, fy + sy * cr * 1.6
                pygame.draw.circle(body, gold, (cx, cy), cr, lw)
                pygame.draw.circle(body, gold, (cx, cy), max(1, cr // 3))
                pygame.draw.line(body, gold, (cx + sx * cr, cy),
                                 (cx + sx * cr * 4.5, cy), lw)
                pygame.draw.line(body, gold, (cx, cy + sy * cr),
                                 (cx, cy + sy * cr * 3.2), lw)
            for oy in (frame.top, frame.bottom):     # top/bottom ornaments
                ox = frame.centerx
                pygame.draw.circle(body, gold, (ox, oy), int(H * 0.025))
                for sxn in (-1, 1):
                    pygame.draw.arc(body, gold, (ox + (0 if sxn > 0 else -H * 0.14),
                                                 oy - H * 0.035, H * 0.14, H * 0.07),
                                    0, math.pi, lw)
    # three overlapping discs behind the value
    cy = H * (0.52 if h >= 40 else 0.5)
    side_r, mid_r = H * 0.17, H * 0.24
    for sx in (-1, 1):
        pygame.draw.circle(body, disc_side, (W / 2 + sx * W * 0.2, cy), side_r)
    pygame.draw.circle(body, disc_mid, (W / 2, cy), mid_r)
    if h >= 28:
        from . import fonts

        def inked(text, size, ink, rim):
            f = fonts.font(max(6, int(size)), bold=True, serif=True)
            base = f.render(text, True, ink)
            out = pygame.Surface((base.get_width() + 4, base.get_height() + 4),
                                 pygame.SRCALPHA)
            edge = f.render(text, True, rim)
            for dx, dy in ((0, 0), (4, 0), (0, 4), (4, 4), (2, 0), (0, 2),
                           (4, 2), (2, 4)):
                out.blit(edge, (dx, dy))
            out.blit(base, (2, 2))
            return out
        v = _fit(inked(fmt(value), H * 0.27, (24, 16, 14), gold), W * 0.84)
        body.blit(v, v.get_rect(center=(W / 2, cy)))
        if h >= 60:
            t = inked("PYPOKER", H * 0.15, (24, 16, 14), gold)
            body.blit(t, t.get_rect(center=(W / 2, H * 0.25)))
            b = fonts.font(max(6, int(H * 0.13)), bold=True, serif=True) \
                .render("007", True, gold)
            body.blit(b, b.get_rect(center=(W / 2, H * 0.79)))
    # gloss band across the top-left
    gloss = pygame.Surface((W, H), pygame.SRCALPHA)
    pygame.draw.polygon(gloss, (255, 255, 255, 26),
                        [(0, 0), (W * 0.45, 0), (W * 0.2, H), (0, H)])
    body.blit(gloss, (0, 0))
    # cut to the rounded-rectangle outline
    mask = pygame.Surface((W, H), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(),
                     border_radius=rad)
    body.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    pygame.draw.rect(body, mix(lacquer, (0, 0, 0), 0.45),
                     body.get_rect(), max(1, _SS), border_radius=rad)
    return pygame.transform.smoothscale(body, (w, h))


def draw_plaque_face(surface: pygame.Surface, center, w: int, h: int,
                     value: int = PLAQUE_MIN) -> None:
    """Top-down plaque of `value` (see PLAQUES); art cached per size."""
    w, h = max(6, int(w)), max(4, int(h))
    key = (w, h, value)
    art = _plaque_cache.get(key)
    if art is None:
        art = _plaque_cache[key] = _plaque_art(w, h, value)
    surface.blit(art, art.get_rect(center=(int(center[0]), int(center[1]))))


def draw_money_badge(surface: pygame.Surface, center, amount: int,
                     r: int) -> None:
    """Top-down money token for pills and nameplates: the largest plaque
    `amount` reaches, else the largest chip in it — with a second chip
    peeking out underneath when the amount needs more than one."""
    x, y = int(center[0]), int(center[1])
    plaque = top_plaque(amount)
    if plaque:
        w = int(r * 2.2)
        draw_plaque_face(surface, (x, y), w, int(w / 1.5), plaque)
        return
    chips = chip_breakdown(amount)
    if not chips:
        draw_chip(surface, (x, y), r, CHIP_COLORS[-1][0])
        return
    if len(chips) > 1 or chips[0][1] > 1:
        under = chips[1][0] if len(chips) > 1 else chips[0][0]
        draw_chip(surface, (x - 2, y + 2), r, under, spin=0.35)
    draw_chip(surface, (x, y), r, chips[0][0])


STACK_TILT = 0.42           # face ellipse height / width for side-view chips
STACK_MAX = 10              # chips drawn per column (more still read as "many")
_side_cache: dict[tuple, pygame.Surface] = {}


def _thickness(r: int) -> int:
    return max(3, round(r * 0.34))


def _chip_side_art(base, r: int, spin_step: int) -> pygame.Surface:
    """A chip lying flat, seen from a low angle: tilted face on top and the
    clay edge below it, where the rim inserts show as colored blocks with
    their stripe — the pattern that tells the values apart in a stack."""
    edge = chip_edge(base)
    style = CHIP_STYLE.get(_chip_denom(base), {})
    R, RY, T = r * _SS, r * _SS * STACK_TILT, _thickness(r) * _SS
    W, H = 2 * R + 2 * _SS, int(2 * RY + T + 2 * _SS)
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    c, cy = W / 2, RY + _SS                 # face centre
    shade = mix(base, (0, 0, 0), 0.22)

    def rim(t0, t1, dy0=0.0, dy1=None):
        """Edge strip between angles t0..t1 on the front half (0..pi)."""
        t0, t1 = max(t0, 0.0), min(t1, math.pi)
        if t1 <= t0:
            return None
        steps = max(2, int(math.degrees(t1 - t0) / 4))
        ts = [t0 + (t1 - t0) * i / steps for i in range(steps + 1)]
        top = [(c + R * math.cos(t), cy + RY * math.sin(t)) for t in ts]
        bot = [(x, y + T) for x, y in reversed(top)]
        return top + bot

    pygame.draw.polygon(s, shade, rim(0, math.pi))
    n = style.get("inserts", 8)
    half = math.radians(style.get("width", 18) / 2)
    sh = math.radians(style.get("stripe_w", 5) / 2)
    first = spin_step * math.tau / 32 + math.radians(style.get("offset", 0))
    for k in range(n):
        a = (first + k * math.tau / n) % math.tau
        for base_a in (a, a - math.tau):         # spans crossing 0
            for lo, hi, col in ((base_a - half, base_a + half, edge),
                                (base_a - sh, base_a + sh,
                                 style.get("stripe", _STRIPE))):
                poly = rim(lo, hi)
                if poly:
                    pygame.draw.polygon(s, mix(col, (0, 0, 0), 0.12), poly)
    # roundness: the edge darkens toward the left and right ends
    fall = pygame.Surface((W, H))           # subtracted from color only, so
    for x in range(W):                      # the transparent corners stay clear
        k = abs(x - c) / R
        a = int(90 * max(0.0, k - 0.55) / 0.45)
        if a:
            pygame.draw.line(fall, (a, a, a), (x, cy), (x, H))
    s.blit(fall, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    # the face, squashed into perspective (same spin, so inserts line up)
    face = pygame.transform.smoothscale(_chip_art(base, edge, r * _SS, spin_step),
                                        (2 * R, int(2 * RY)))
    s.blit(face, face.get_rect(center=(c, cy)))
    return pygame.transform.smoothscale(s, (W // _SS, H // _SS))


def _plaque_side_art(value: int, w: int) -> pygame.Surface:
    """A plaque lying flat in a stack: lacquer slab edge with a gold line,
    tilted face on top."""
    h_face = max(4, int(w / 1.5 * STACK_TILT))
    T = max(3, w // 9)
    s = pygame.Surface((w, h_face + T), pygame.SRCALPHA)
    lacquer = next(p[1] for p in PLAQUES if p[0] == value)
    slab = pygame.Rect(0, h_face // 2, w, h_face // 2 + T)
    pygame.draw.rect(s, mix(lacquer, (0, 0, 0), 0.3), slab,
                     border_radius=max(1, T // 2))
    pygame.draw.line(s, (214, 178, 96), (2, slab.bottom - T // 2 - 1),
                     (w - 3, slab.bottom - T // 2 - 1), 1)
    face = pygame.Surface((w * 2, int(w * 2 / 1.5)), pygame.SRCALPHA)
    draw_plaque_face(face, face.get_rect().center, w * 2, int(w * 2 / 1.5), value)
    s.blit(pygame.transform.smoothscale(face, (w, h_face)), (0, 0))
    return s


def money_columns(amount: int) -> list[tuple[str, int, int]]:
    """(kind, value, count) per denomination, largest first: plaques, then
    chips — the columns a pot stack is built from."""
    cols = []
    for value, *_ in PLAQUES:
        n, amount = divmod(amount, value)
        if n:
            cols.append(("plaque", value, n))
    for base, _e, denom in CHIP_COLORS:
        n, amount = divmod(amount, denom)
        if n:
            cols.append(("chip", denom, n))
    return cols


def draw_money_column(surface: pygame.Surface, cx: int, bottom: int,
                      kind: str, value: int, count: int, r: int,
                      max_n: int = STACK_MAX) -> int:
    """One stack of `count` chips (or plaques, capped at max_n) standing on
    `bottom`, centred on cx, with a soft contact shadow. Spins vary chip to
    chip like a real stack. Returns its top y."""
    n = min(count, max_n)
    sh = pygame.Surface((int(r * 2.6), max(4, int(r * 0.7))), pygame.SRCALPHA)
    pygame.draw.ellipse(sh, (0, 0, 0, 70), sh.get_rect())
    surface.blit(sh, sh.get_rect(center=(cx + 2, bottom - int(r * 0.25))))
    if kind == "plaque":
        art = _plaque_side_art(value, int(r * 2.3))
        step = max(3, art.get_height() - int(art.get_width() / 1.5 * STACK_TILT))
    else:
        base = next(b for b, _e, d in CHIP_COLORS if d == value)
        step = _thickness(r)
    y = bottom
    for i in range(n):
        if kind == "plaque":
            img = art
        else:
            spin = random.Random(value * 131 + i).randrange(32)  # stable, varied
            key = (base, r, spin)
            img = _side_cache.get(key)
            if img is None:
                img = _side_cache[key] = _chip_side_art(base, r, spin)
        jx = (1, 0, -1, 0)[(i + value) % 4]
        rect = img.get_rect(midbottom=(cx + jx, y))
        surface.blit(img, rect)
        top = rect.top
        y -= step
    return top


def draw_pill(surface: pygame.Surface, rect: pygame.Rect, *,
              border: tuple[int, int, int] = ACCENT_DIM,
              bg: tuple[int, int, int, int] = PILL_BG,
              border_w: int = 1, shadow_alpha: int = 110,
              radius: int = RADIUS_PILL) -> None:
    """Shared pill backing: soft shadow, translucent fill, rounded border.
    Every floating label (pot, banners, bet pills, hints, toasts) uses this
    so the whole UI shares one visual language."""
    shadow = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(shadow, (0, 0, 0, shadow_alpha), shadow.get_rect(),
                     border_radius=radius)
    surface.blit(shadow, rect.move(1, 3).topleft)
    fill = pygame.Surface(rect.size, pygame.SRCALPHA)
    # rounded like the border: a plain fill() left square dark corners
    pygame.draw.rect(fill, bg, fill.get_rect(), border_radius=radius)
    surface.blit(fill, rect.topleft)
    if border_w > 0:
        pygame.draw.rect(surface, border, rect, border_w, border_radius=radius)
