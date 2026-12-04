"""Hand-history screen: browse the hands recorded in history/history.jsonl.

Left: a scrollable list of recent hands (newest first). Right: the selected
hand's detail — winners with hand names, final stacks, and the action log
tail. Pure review; nothing here mutates the file.
"""
from __future__ import annotations

import pygame

from gfx import fonts, theme

from .backdrop import build as build_backdrop
from .history import load_history
from .widgets import Button, draw_panel, text

MODE_SHORT = {
    "Texas Hold'em": "Hold'em",
    "Omaha": "Omaha",
    "Five-Card Draw": "5-Draw",
    "5-Card Stud": "5-Stud",
    "Mau-Mau": "Mau-Mau",
}

ROW_H = 46
LIST_W = 300
DETAIL_W = 524
PANEL_TOP = 132
PANEL_H = 552


class HistoryScreen:
    def __init__(self, app, records: list | None = None):
        self.app = app
        self.records = records if records is not None \
            else load_history(limit=200)
        # newest first
        self.records = list(reversed(self.records))
        self.sel = 0 if self.records else -1
        self.scroll = 0
        self.back_btn = Button(pygame.Rect(0, 0, 200, 52),
                               "Back", self.app.pop_screen)
        self._relayout()

    # ---------- layout ----------

    def _relayout(self) -> None:
        w, h = self.app.size
        self._y_off = max(0, (h - 800) // 2)
        cx = w // 2
        self._x0 = cx - (LIST_W + 16 + DETAIL_W) // 2
        # short windows squeeze the panels instead of colliding with Back
        panel_h = max(300, min(PANEL_H, h - PANEL_TOP - 96))
        self.list_rect = pygame.Rect(self._x0, PANEL_TOP + self._y_off,
                                     LIST_W, panel_h)
        self.detail_rect = pygame.Rect(self._x0 + LIST_W + 16,
                                       PANEL_TOP + self._y_off,
                                       DETAIL_W, panel_h)
        self.back_btn.rect.topleft = (cx - 100, h - 76)

    def on_resize(self, size: tuple[int, int]) -> None:
        self._relayout()

    # ---------- events ----------

    def handle_event(self, event) -> None:
        self.back_btn.handle(event)
        if event.type == pygame.MOUSEWHEEL:
            if self.list_rect.collidepoint(pygame.mouse.get_pos()):
                self._scroll_by(int(event.y * 3))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.list_rect.collidepoint(event.pos):
                idx = (event.pos[1] - self.list_rect.y - 44) // ROW_H \
                    + self.scroll
                if 0 <= idx < len(self.records):
                    self.sel = int(idx)
        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_LEFT):
                self._select(self.sel - 1)
            elif event.key in (pygame.K_DOWN, pygame.K_RIGHT):
                self._select(self.sel + 1)
            elif event.key == pygame.K_HOME:
                self._select(0)
            elif event.key == pygame.K_END:
                self._select(len(self.records) - 1)

    def _select(self, idx: int) -> None:
        if not self.records:
            return
        self.sel = min(len(self.records) - 1, max(0, idx))
        self._scroll_to_selection()

    def _scroll_by(self, delta: int) -> None:
        self.scroll = self._clamp_scroll(self.scroll + delta)

    def _scroll_to_selection(self) -> None:
        visible = self._visible_rows()
        if self.sel < self.scroll:
            self.scroll = self.sel
        elif self.sel >= self.scroll + visible:
            self.scroll = self.sel - visible + 1

    def _visible_rows(self) -> int:
        return max(1, (self.list_rect.h - 44) // ROW_H)

    def _clamp_scroll(self, value: int) -> int:
        max_scroll = max(0, len(self.records) - self._visible_rows())
        return min(max_scroll, max(0, value))

    # ---------- drawing ----------

    def draw(self, surface: pygame.Surface) -> None:
        surface.blit(build_backdrop(*self.app.size), (0, 0))
        w, h = self.app.size
        y = self._y_off
        pygame.draw.line(surface,
                         theme.mix(theme.ACCENT_DIM, theme.BACKGROUND, 0.4),
                         (0, 0), (w, 0), 2)
        text(surface, (w // 2, 62 + y), "Hand History", 38, theme.ACCENT,
             bold=True, center=True, serif=True)
        text(surface, (w // 2, 94 + y),
             "Every finished hand, as the dealer saw it.", 14,
             theme.TEXT_DIM, center=True)

        if not self.records:
            draw_panel(surface, pygame.Rect(self._x0, PANEL_TOP + y,
                                            LIST_W + 16 + DETAIL_W, 220))
            text(surface, (self._x0 + (LIST_W + 16 + DETAIL_W) // 2,
                           PANEL_TOP + y + 92),
                 "No hands recorded yet.", 20, theme.TEXT, center=True)
            text(surface, (self._x0 + (LIST_W + 16 + DETAIL_W) // 2,
                           PANEL_TOP + y + 126),
                 "Play a few hands and they will show up here.", 14,
                 theme.TEXT_DIM, center=True)
            self.back_btn.draw(surface)
            return

        self.scroll = self._clamp_scroll(self.scroll)
        self._draw_list(surface)
        self._draw_detail(surface)
        self.back_btn.draw(surface)

    def _draw_list(self, surface: pygame.Surface) -> None:
        rect = self.list_rect
        draw_panel(surface, rect, title="Hands")
        visible = self._visible_rows()
        f_line = fonts.font(15, bold=True)
        f_sub = fonts.font(12, bold=False)
        for row in range(visible):
            idx = self.scroll + row
            if idx >= len(self.records):
                break
            rec = self.records[idx]
            row_rect = pygame.Rect(rect.x + 8, rect.y + 44 + row * ROW_H,
                                   rect.w - 16, ROW_H - 6)
            selected = idx == self.sel
            if selected:
                pygame.draw.rect(surface, theme.SELECTED_BG, row_rect,
                                 border_radius=8)
                pygame.draw.rect(surface, theme.ACCENT, row_rect, 1,
                                 border_radius=8)
            mode = MODE_SHORT.get(rec.get("mode", ""), rec.get("mode", "?"))
            pot = theme.fmt(rec.get("pot") or 0)
            main = f_line.render(f"#{rec.get('hand', '?')} · {mode} · "
                                 f"pot {pot}", True,
                                 theme.GOLD_PALE if selected else theme.TEXT)
            surface.blit(main, (row_rect.x + 10, row_rect.y + 5))
            sub = f_sub.render(str(rec.get("ts", "")), True,
                               theme.TEXT_DIM if not selected else
                               theme.mix(theme.TEXT_DIM, theme.GOLD_PALE, 0.4))
            surface.blit(sub, (row_rect.x + 10, row_rect.y + 24))
        if len(self.records) > visible:
            # slim scrollbar: gold thumb on the panel's right edge
            track = pygame.Rect(rect.right - 6, rect.y + 46, 3,
                                rect.h - 56)
            frac = visible / len(self.records)
            thumb_h = max(24, int(track.h * frac))
            t = self.scroll / max(1, len(self.records) - visible)
            thumb = track.copy()
            thumb.h = thumb_h
            thumb.y = track.y + int((track.h - thumb_h) * t)
            pygame.draw.rect(surface, theme.BORDER, track, border_radius=2)
            pygame.draw.rect(surface, theme.ACCENT_DIM, thumb,
                             border_radius=2)

    def _draw_detail(self, surface: pygame.Surface) -> None:
        rect = self.detail_rect
        draw_panel(surface, rect)
        if not (0 <= self.sel < len(self.records)):
            return
        rec = self.records[self.sel]
        clip_y = rect.y + 44
        surface.set_clip(pygame.Rect(rect.x, clip_y, rect.w,
                                     rect.bottom - clip_y - 10))
        x = rect.x + 18
        yy = clip_y + 8
        mode = rec.get("mode", "?")
        title = fonts.font(22, bold=True, serif=True).render(
            f"Hand #{rec.get('hand', '?')} — {mode}", True, theme.ACCENT)
        surface.blit(title, (x, yy))
        yy += 34
        blinds = rec.get("blinds") or []
        meta = str(rec.get("ts", ""))
        if blinds:
            meta += f"   ·   blinds {theme.fmt(blinds[0])}/{theme.fmt(blinds[1])}"
        surface.blit(fonts.font(13, bold=False).render(
            meta, True, theme.TEXT_DIM), (x, yy))
        yy += 28

        surface.blit(fonts.font(15, bold=True, serif=True).render(
            "Winners", True, theme.YOUR_TURN), (x, yy))
        yy += 24
        winners = rec.get("results") or []
        f_main = fonts.font(15, bold=True)
        f_sub = fonts.font(13, bold=False)
        if winners:
            for r in winners:
                split = "  (split)" if r.get("split") else ""
                main = f_main.render(
                    f"{r.get('player', '?')}   +{theme.fmt(r.get('amount', 0))}"
                    f"{split}", True, theme.GOLD_PALE)
                surface.blit(main, (x + 10, yy))
                hand = f_sub.render(str(r.get("hand", "")), True,
                                    theme.TEXT_DIM)
                surface.blit(hand, (x + 10 + main.get_width() + 14,
                                    yy + 2))
                yy += 22
        else:
            surface.blit(f_sub.render("—", True, theme.TEXT_DIM), (x + 10, yy))
            yy += 22
        yy += 12

        stacks = sorted((rec.get("stacks") or {}).items(),
                        key=lambda kv: -kv[1])[:5]
        surface.blit(fonts.font(15, bold=True, serif=True).render(
            "Final stacks", True, theme.YOUR_TURN), (x, yy))
        yy += 24
        for name, amount in stacks:
            line = f"{name}"
            surface.blit(f_sub.render(line, True, theme.TEXT),
                         (x + 10, yy))
            amount_s = theme.fmt(amount)
            surface.blit(f_main.render(amount_s, True, theme.ACCENT),
                         (rect.right - 18 - f_main.size(amount_s)[0], yy))
            yy += 20
        yy += 12

        surface.blit(fonts.font(15, bold=True, serif=True).render(
            "Action log", True, theme.YOUR_TURN), (x, yy))
        yy += 24
        log = rec.get("log") or []
        for i, line in enumerate(log[-10:]):
            col = theme.ACCENT if line.startswith("—") else theme.TEXT_DIM
            rendered = fonts.font(13, bold=False).render(line, True, col)
            rendered.set_alpha(int(120 + 135 * (i + 1) / max(1, len(log[-10:]))))
            surface.blit(rendered, (x + 10, yy))
            yy += 19
        surface.set_clip(None)
