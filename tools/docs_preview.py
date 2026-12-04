"""Render the art preview sheets in docs/preview/ from the current code:
the empty table per felt style, card backs, the full deck of faces, chips
and plaques, and chip/plaque stacks.

Usage:
    python tools/docs_preview.py [--out docs/preview]

Old sheets in the output folder are deleted first, so nothing stale stays.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

BG = (22, 24, 27)
FELT_BG = (12, 72, 70)


def _label(surface, center, s, size=16):
    from gfx import fonts, theme
    t = fonts.font(size).render(s, True, theme.TEXT)
    surface.blit(t, t.get_rect(center=center))


def backgrounds(out: Path) -> None:
    from gfx import theme
    from gfx.cardart import ProgrammaticCardRenderer
    from gfx.table import TableRenderer
    for key in theme.FELT_STYLES:
        theme.set_felt_style(key)
        surf = pygame.Surface((1366, 800))
        TableRenderer(ProgrammaticCardRenderer(), (1366, 800)).draw_table(surf)
        pygame.image.save(surf, str(out / f"background_{key}.png"))
    theme.set_felt_style("royale")


def card_backs(out: Path) -> None:
    from gfx import theme
    from gfx.cardart import ProgrammaticCardRenderer
    keys = list(theme.CARD_BACKS)
    surf = pygame.Surface((40 + 260 * len(keys), 300))
    surf.fill(BG)
    for i, key in enumerate(keys):
        theme.set_card_back(key)
        surf.blit(ProgrammaticCardRenderer().back((150, 216)), (40 + 260 * i + 40, 20))
        _label(surf, (40 + 260 * i + 115, 270), theme.CARD_BACKS[key].get("label", key))
    theme.set_card_back("royale")
    pygame.image.save(surf, str(out / "card_backs.png"))


def card_faces(out: Path) -> None:
    from gfx.cardart import ProgrammaticCardRenderer
    from pokerlib import Rank, Suit
    from pokerlib.cards import Card
    r = ProgrammaticCardRenderer()
    w, h, gap = 120, 172, 12
    surf = pygame.Surface((gap + 13 * (w + gap), gap + 4 * (h + gap)))
    surf.fill(BG)
    for row, suit in enumerate(Suit):
        for col, rank in enumerate(Rank):
            surf.blit(r.face(Card(rank, suit), (w, h)),
                      (gap + col * (w + gap), gap + row * (h + gap)))
    pygame.image.save(surf, str(out / "card_faces.png"))


def chips(out: Path) -> None:
    from gfx import theme
    surf = pygame.Surface((1240, 640))
    surf.fill(FELT_BG)
    for i, (base, edge, value) in enumerate(theme.CHIP_COLORS):
        cx = 110 + i * 204
        theme.draw_chip(surf, (cx, 120), 80, base, edge=edge)
        _label(surf, (cx, 228), theme.fmt(value), 20)
        for j, r in enumerate((17, 14, 10)):   # pot / bet pill / nameplate sizes
            theme.draw_chip(surf, (cx - 40 + j * 40, 272), r, base, edge=edge)
    for i, (value, *_c) in enumerate(theme.PLAQUES):
        cx = 220 + i * 360
        theme.draw_plaque_face(surf, (cx, 410), 300, 200, value)
        _label(surf, (cx, 530), theme.fmt(value), 20)
    for i, amount in enumerate((5_000, 30_500, 125_000, 600_000, 1_200_000)):
        cx = 820 + (i % 2) * 200
        cy = 340 + (i // 2) * 100
        theme.draw_money_badge(surf, (cx, cy), amount, 17)
        _label(surf, (cx, cy + 36), theme.fmt(amount), 14)
    pygame.image.save(surf, str(out / "chips.png"))


def stacks(out: Path) -> None:
    from gfx import theme
    items = [("plaque", v) for v, *_c in theme.PLAQUES] + \
            [("chip", v) for *_bc, v in theme.CHIP_COLORS]
    surf = pygame.Surface((80 + 135 * len(items), 260))
    surf.fill(FELT_BG)
    for i, (kind, value) in enumerate(items):
        cx = 100 + i * 135
        theme.draw_money_column(surf, cx, 190, kind, value, theme.STACK_MAX, 30)
        _label(surf, (cx, 225), theme.fmt(value))
    pygame.image.save(surf, str(out / "stacks.png"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "preview"))
    out = Path(parser.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    pygame.init()
    pygame.display.set_mode((1, 1))
    for make in (backgrounds, card_backs, card_faces, chips, stacks):
        make(out)
    from gfx import theme
    names = sorted(p.name for p in out.glob("*.png"))
    assert len(names) == len(theme.FELT_STYLES) + 4, names   # felts + four sheets
    print("DOCS-PREVIEW:", ", ".join(names))


if __name__ == "__main__":
    main()
