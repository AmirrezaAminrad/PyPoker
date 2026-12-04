"""Help screen: game rules per mode, keyboard shortcuts, feature notes."""
from __future__ import annotations

import pygame

from gfx import fonts, theme

from .backdrop import build as build_backdrop
from .widgets import Button, draw_panel, text

_RULES = [
    ("Texas Hold'em",
     "2 hole cards + 5 community cards. Best 5-card hand from any combination. "
     "Betting: preflop, flop, turn, river. Blinds rotate with the dealer button."),
    ("Omaha",
     "4 hole cards. You MUST use exactly 2 of them with exactly 3 board cards. "
     "Same betting streets as Hold'em — hands run bigger, play tighter."),
    ("Five-Card Draw",
     "5 hole cards, one betting round, then you may replace any cards once, "
     "then a final betting round. Click your cards to select them for the draw."),
    ("5-Card Stud (showdown)",
     "Quick mode: everyone antes the big blind and gets 5 cards; the best "
     "hand takes the pot. No betting — a fast way to compare hands."),
    ("Mau-Mau (no chips)",
     "Play a card matching the top card's suit or rank; first to empty their hand "
     "wins. 7: next player draws 2 (stackable). 8: next player skips. Jack: wild — "
     "name a suit (can't be your last card). Can't play? Draw one, then play it or pass."),
]

# (key cap, description) pairs rendered as key-cap chips
_SHORTCUTS = [
    ("F", "fold"), ("C", "check/call"), ("R", "raise"), ("A", "all-in"),
    ("↑↓", "nudge raise"), ("N", "next hand"), ("T", "chat"),
    ("1-5", "pick draw cards"), ("Enter", "confirm draw"),
    ("D", "draw (Mau-Mau)"), ("P", "pass (Mau-Mau)"),
    ("Esc", "leave table (twice)"), ("F11", "fullscreen"),
]

_EXTRAS = [
    ("Bot personalities",
     "Bots show a style tag: Rock (tight), Steady, Shark (aggressive) or Fish "
     "(loose). Pick the table difficulty in the menu: Easy, Normal or Hard."),
    ("Tournament blinds",
     "Enable Blinds: Rising in the menu (or Settings) and the blinds step up "
     "every 8 hands — 10,000/20,000 → 20,000/40,000 → … like a real "
     "tournament."),
    ("Hand history",
     "Every finished hand lands in the menu's Hand History screen. The same "
     "records stream to history/history.jsonl (python tools/history_view.py)."),
    ("Showdown & table style",
     "At showdown the exact five cards that won light up on the winner's "
     "row. Pick felt and card-back styles in Settings — the table chat "
     "works in every mode (T)."),
]


class HelpScreen:
    def __init__(self, app):
        self.app = app
        self.back_btn = Button(pygame.Rect(0, 0, 200, 52),
                               "Back", self.app.pop_screen)
        self._relayout()

    def _relayout(self) -> None:
        """Content is designed on an 800-tall grid; taller windows pad it
        top and bottom evenly. The Back button stays bottom-docked."""
        w, h = self.app.size
        self._y_off = max(0, (h - 800) // 2)
        self.back_btn.rect.topleft = (w // 2 - 100, h - 62)

    def on_resize(self, size: tuple[int, int]) -> None:
        self._relayout()

    def handle_event(self, event) -> None:
        self.back_btn.handle(event)

    def update(self, dt: float) -> None:
        pass

    def draw(self, surface: pygame.Surface) -> None:
        surface.blit(build_backdrop(*self.app.size), (0, 0))
        w, h = self.app.size
        cx = w // 2
        x0 = cx - 420
        y = self._y_off
        pygame.draw.line(surface,
                         theme.mix(theme.ACCENT_DIM, theme.BACKGROUND, 0.4),
                         (0, 0), (w, 0), 2)
        text(surface, (cx, 62 + y), "How to play", 38, theme.ACCENT, bold=True,
             center=True, serif=True)
        text(surface, (cx, 94 + y),
             "Keys are shortcuts; everything also works with the mouse.",
             14, theme.TEXT_DIM, center=True)

        self._section(surface, x0, 112 + y, "The games")
        yy = 152 + y           # clear the section rule drawn at 140
        for name, body in _RULES:
            text(surface, (x0, yy), name, 20, theme.YOUR_TURN)
            self._wrap(surface, body, pygame.Rect(x0 + 230, yy, 610, 44), 15)
            yy += 46

        self._section(surface, x0, yy + 2, "Shortcuts")
        yy = self._shortcuts(surface, x0, yy + 26)

        self._section(surface, x0, yy + 2, "Good to know")
        grid_y = yy + 40        # clear the section rule (drawn at yy + 28)
        for i, (title, body) in enumerate(_EXTRAS):
            col, row = i % 2, i // 2
            x = x0 + col * 430
            card_y = grid_y + row * 84
            card = pygame.Rect(x, card_y, 410, 76)
            draw_panel(surface, card)
            text(surface, (x + 16, card_y + 10), title, 16, theme.ACCENT, bold=True)
            self._wrap(surface, body, pygame.Rect(x + 16, card_y + 32, 378, 40), 13)

        self.back_btn.draw(surface)

    def _section(self, surface: pygame.Surface, x: int, y: int,
                 title: str) -> None:
        f = fonts.font(20, bold=True, serif=True)
        surface.blit(f.render(title, True, theme.ACCENT), (x, y))
        pygame.draw.line(surface, theme.ACCENT_DIM,
                         (x, y + 26), (x + 840, y + 26), 1)

    def _shortcuts(self, surface: pygame.Surface, x: int, y: int) -> int:
        """Key-cap chips, wrapping inside the column; returns y below them."""
        cur_x, cy = x, y + 16
        for cap, label in _SHORTCUTS:
            cap_s = fonts.font(14, bold=True).render(cap, True, theme.TEXT)
            label_s = fonts.font(14, bold=False).render(label, True,
                                                        theme.TEXT_DIM)
            box = cap_s.get_rect().inflate(16, 8)
            chunk_w = box.w + 7 + label_s.get_width() + 26
            if cur_x + chunk_w - 26 > x + 840:   # wrap to a second chip row
                cur_x, cy = x, cy + 34
            box.topleft = (cur_x, cy)
            pygame.draw.rect(surface, theme.PANEL, box, border_radius=6)
            pygame.draw.rect(surface, theme.PANEL_LIGHT, box, 1,
                             border_radius=6)
            surface.blit(cap_s, cap_s.get_rect(center=box.center))
            surface.blit(label_s,
                         label_s.get_rect(midleft=(box.right + 7, box.centery)))
            cur_x += chunk_w
        return cy + 42

    @staticmethod
    def _wrap(surface, s: str, rect: pygame.Rect, size: int) -> None:
        f = fonts.font(size)
        words = s.split(" ")
        line = ""
        y = rect.y
        for word in words:
            trial = f"{line} {word}".strip()
            if f.size(trial)[0] > rect.width and line:
                surface.blit(f.render(line, True, theme.TEXT_DIM), (rect.x, y))
                y += size + 4
                line = word
            else:
                line = trial
        if line:
            surface.blit(f.render(line, True, theme.TEXT_DIM), (rect.x, y))
