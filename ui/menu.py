"""Main menu: choose a mode, play locally with bots, or host/join a LAN game.

Settings (name, bots, stack, blinds, difficulty, tournament blinds) persist
via ui.config.
"""
from __future__ import annotations

import time

import pygame

from appinfo import VERSION
from engine import make_blind_schedule
from engine.local_conn import LocalConnection
from gfx import fonts, theme
from net.client import NetworkClient

from .backdrop import build as build_backdrop
from .config import DIFFICULTIES, save_settings
from .game_screen import GameScreen
from .help import HelpScreen
from .history_screen import HistoryScreen
from .settings import SettingsScreen
from .stats import load_stats, summary_line
from .widgets import Button, TextInput, draw_panel, text, text_tracked

MODE_LABELS = [
    ("holdem", "Texas Hold'em"),
    ("omaha", "Omaha"),
    ("draw", "Five-Card Draw"),
    ("stud", "5-Card Stud"),
    ("maumau", "Mau-Mau"),
]

MODE_HINTS = {
    "holdem": "2 hole cards + 5 community cards",
    "omaha": "4 hole cards, exactly 2 must play",
    "draw": "Draw once to replace your cards",
    "stud": "Ante, 5 cards, instant showdown",
    "maumau": "Shed your hand: match suit or rank, no betting",
}

# content column (single aligned grid for everything below the hero)
COL_W = 800


class MenuScreen:
    def __init__(self, app):
        self.app = app
        s = app.settings
        self.mode_index = 0
        # widgets first (rects are (re)filled by _relayout)
        self.mode_btns = [
            Button(pygame.Rect(0, 0, 152, 48), label,
                   lambda idx=i: self._pick_mode(idx))
            for i, (_, label) in enumerate(MODE_LABELS)]
        self.name_input = TextInput(pygame.Rect(0, 0, 280, 44),
                                    s.player_name or "Player")
        self.bots_minus = Button(pygame.Rect(0, 0, 36, 44), "-",
                                 lambda: self._bump_bots(-1))
        self.bots_plus = Button(pygame.Rect(0, 0, 36, 44), "+",
                                lambda: self._bump_bots(1))
        self.diff_btn = Button(pygame.Rect(0, 0, 165, 44), "",
                               self._cycle_difficulty)
        self.blinds_btn = Button(pygame.Rect(0, 0, 165, 44), "",
                                 self._cycle_blinds)
        self.play_btn = Button(pygame.Rect(0, 0, 350, 56),
                               "Play vs Bots", self._play, primary=True)
        self.settings_btn = Button(pygame.Rect(0, 0, 150, 44),
                                   "Settings", self._settings)
        self.help_btn = Button(pygame.Rect(0, 0, 150, 44),
                               "How to play", self._help)
        self.history_btn = Button(pygame.Rect(0, 0, 150, 44),
                                  "Hand history", self._history)
        self.host_btn = Button(pygame.Rect(0, 0, 350, 52),
                               "Host LAN game", self._host, primary=True)
        self.join_btn = Button(pygame.Rect(0, 0, 88, 44),
                               "Join", self._join)
        self.ip_input = TextInput(pygame.Rect(0, 0, 160, 44), "127.0.0.1")
        self.error = ""
        self._pending_join: tuple | None = None   # (NetworkClient, deadline)
        self._stats_refresh = 0.0
        self._stats_line = summary_line(load_stats())
        self._relayout()
        self._bg = self._build_background(*self.app.size)

    def _relayout(self) -> None:
        """Place every widget for the current canvas. The column is designed
        on an 800-tall grid; taller windows pad it top and bottom evenly."""
        w, h = self.app.size
        self._y_off = max(0, (h - 800) // 2)
        x0 = w // 2 - COL_W // 2
        cx = w // 2
        y = self._y_off
        for i, btn in enumerate(self.mode_btns):
            btn.rect.topleft = (x0 + i * 162, 200 + y)
        self.name_input.rect.topleft = (x0, 312 + y)
        self.bots_minus.rect.topleft = (x0 + 300, 312 + y)
        self.bots_plus.rect.topleft = (x0 + 394, 312 + y)
        self.diff_btn.rect.topleft = (x0 + 460, 312 + y)
        self.blinds_btn.rect.topleft = (x0 + 635, 312 + y)
        self.play_btn.rect.topleft = (x0 + 20, 466 + y)
        # screen shortcuts share a centered row under the two panels
        self.settings_btn.rect.topleft = (cx - 241, 622 + y)
        self.help_btn.rect.topleft = (cx - 75, 622 + y)
        self.history_btn.rect.topleft = (cx + 91, 622 + y)
        self.host_btn.rect.topleft = (x0 + 430, 480 + y)
        self.ip_input.rect.topleft = (x0 + 500, 546 + y)
        self.join_btn.rect.topleft = (x0 + 672, 546 + y)

    def on_resize(self, size: tuple[int, int]) -> None:
        self._relayout()
        self._bg = self._build_background(*size)

    def _build_background(self, w: int, h: int) -> pygame.Surface:
        """Shared backdrop + a radial gold glow behind the hero title."""
        bg = build_backdrop(w, h).copy()
        glow = pygame.Surface((w, h), pygame.SRCALPHA)
        warm = theme.mix(theme.ACCENT, (0, 0, 0), 0.72)
        for r, a in ((300, 26), (220, 30), (150, 30)):
            pygame.draw.circle(glow, (*warm, a), (w // 2, 96), r)
        bg.blit(glow, (0, 0))
        return bg

    # ---------- actions ----------

    def _pick_mode(self, idx: int) -> None:
        self.mode_index = idx

    def _bump_bots(self, delta: int) -> None:
        s = self.app.settings
        s.bots = min(8, max(1, s.bots + delta))
        save_settings(s)

    def _cycle_difficulty(self) -> None:
        s = self.app.settings
        idx = DIFFICULTIES.index(s.difficulty) if s.difficulty in DIFFICULTIES else 1
        s.difficulty = DIFFICULTIES[(idx + 1) % len(DIFFICULTIES)]
        save_settings(s)

    def _cycle_blinds(self) -> None:
        s = self.app.settings
        s.tournament_blinds = not s.tournament_blinds
        save_settings(s)

    def _blind_schedule(self) -> list | None:
        s = self.app.settings
        return make_blind_schedule(s.small_blind, s.big_blind) \
            if s.tournament_blinds else None

    def _remember_name(self) -> None:
        s = self.app.settings
        if s.player_name != self.name_input.value:
            s.player_name = self.name_input.value
            save_settings(s)

    def _play(self) -> None:
        self._remember_name()
        s = self.app.settings
        mode_key = MODE_LABELS[self.mode_index][0]
        conn = LocalConnection(mode_key,
                               human_name=self.name_input.value or "You",
                               num_players=s.bots + 1,
                               blinds=(s.small_blind, s.big_blind),
                               start_stack=s.start_stack,
                               difficulty=s.difficulty,
                               blind_schedule=self._blind_schedule(),
                               barks=s.barks)
        self.app.push_screen(GameScreen(self.app, conn, rematch=self._play))

    def _settings(self) -> None:
        self._remember_name()
        self.app.push_screen(SettingsScreen(self.app))

    def _help(self) -> None:
        self.app.push_screen(HelpScreen(self.app))

    def _history(self) -> None:
        self.app.push_screen(HistoryScreen(self.app))

    def _host(self) -> None:
        self._remember_name()
        s = self.app.settings
        mode_key = MODE_LABELS[self.mode_index][0]
        err = self.app.start_hosting(mode_key, name=self.name_input.value or "Host",
                                     num_bots=s.bots, num_seats=s.bots + 5,
                                     blinds=(s.small_blind, s.big_blind),
                                     start_stack=s.start_stack,
                                     difficulty=s.difficulty,
                                     blind_schedule=self._blind_schedule(),
                                     barks=s.barks)
        if err:
            self.error = err

    def _join(self) -> None:
        if self._pending_join:          # the button doubles as Cancel
            self._pending_join[0].close()
            self._pending_join = None
            self.error = ""
            return
        ip = self.ip_input.value.strip() or "127.0.0.1"
        self._remember_name()
        # draw the connecting feedback before the blocking connect
        self.error = f"Connecting to {ip}…"
        self.draw(self.app.screen)
        pygame.display.flip()
        pygame.event.pump()
        try:
            conn = NetworkClient(ip, 7007,
                                 self.name_input.value or "Player",
                                 token=self.app.lan_token)
        except Exception:
            self.error = f"Could not reach {ip}:7007 — check the host IP."
            return
        # the server accepts or refuses within 1.5 s; update() polls for it
        self._pending_join = (conn, time.monotonic() + 1.5)

    def _poll_join(self) -> None:
        conn, deadline = self._pending_join
        if conn.connected and not conn.viewer_id and not conn.join_error \
                and time.monotonic() < deadline:
            return
        self._pending_join = None
        if conn.join_error:
            conn.close()
            self.error = f"Join refused: {conn.join_error}"
            return
        self.error = ""
        self.app.push_screen(GameScreen(self.app, conn))

    # ---------- events / loop ----------

    def handle_event(self, event) -> None:
        for btn in self.mode_btns:
            btn.handle(event)
        for btn in (self.play_btn, self.settings_btn, self.help_btn,
                    self.history_btn, self.host_btn, self.join_btn,
                    self.bots_minus, self.bots_plus, self.diff_btn,
                    self.blinds_btn):
            btn.handle(event)
        self.name_input.handle(event)
        self.ip_input.handle(event)

    def update(self, dt: float) -> None:
        if self._pending_join:
            self._poll_join()
        # stats.json changes while a game screen is open; refresh lazily
        self._stats_refresh -= dt
        if self._stats_refresh <= 0:
            self._stats_refresh = 2.0
            self._stats_line = summary_line(load_stats())

    @staticmethod
    def _ornament(surface, cx: int, y: int) -> None:
        """Gold flourish rules flanking a small diamond."""
        col = theme.ACCENT_DIM
        pygame.draw.line(surface, col, (cx - 190, y), (cx - 34, y), 1)
        pygame.draw.line(surface, col, (cx + 34, y), (cx + 190, y), 1)
        pygame.draw.polygon(surface, theme.ACCENT,
                            ((cx, y - 5), (cx + 5, y), (cx, y + 5), (cx - 5, y)))

    def draw(self, surface: pygame.Surface) -> None:
        surface.blit(self._bg, (0, 0))
        w, h = self.app.size
        x0 = w // 2 - COL_W // 2
        cx = w // 2
        y = self._y_off
        s = self.app.settings

        # top gold hairline, matching the in-game bar
        pygame.draw.line(surface,
                         theme.mix(theme.ACCENT_DIM, theme.BACKGROUND, 0.4),
                         (0, 0), (w, 0), 2)

        # hero: letterspaced champagne serif over a warm ink shadow
        text_tracked(surface, (cx + 2, 82 + y), theme.TABLE_TITLE, 64, theme.INK,
                     bold=True, tracking=6, center=True)
        text_tracked(surface, (cx, 80 + y), theme.TABLE_TITLE, 64, theme.ACCENT,
                     bold=True, tracking=6, center=True)
        self._ornament(surface, cx, 122 + y)
        suits = fonts.font(15).render("♠  ♥  ♦  ♣", True, theme.ACCENT_DIM)
        surface.blit(suits, suits.get_rect(center=(cx, 140 + y)))
        text(surface, (cx, 164 + y),
             "High-stakes poker · Texas Hold'em · Omaha · Five-Card Draw "
             "· 5-Card Stud · Mau-Mau",
             17, theme.TEXT_DIM, center=True)

        # mode picker row
        text(surface, (x0, 182 + y), "Game mode", 16, theme.TEXT_DIM)
        for i, (btn, (_, label)) in enumerate(zip(self.mode_btns, MODE_LABELS)):
            btn.selected = i == self.mode_index
            btn.draw(surface)
        hint = MODE_HINTS[MODE_LABELS[self.mode_index][0]]
        text(surface, (x0, 262 + y), hint, 15, theme.TEXT_DIM)

        # options row on a shared baseline
        text(surface, (x0, 290 + y), "Your name", 16, theme.TEXT_DIM)
        text(surface, (x0 + 300, 290 + y), "Bots", 16, theme.TEXT_DIM)
        text(surface, (x0 + 460, 290 + y), "Bot difficulty", 16, theme.TEXT_DIM)
        text(surface, (x0 + 635, 290 + y), "Blinds", 16, theme.TEXT_DIM)
        self.name_input.draw(surface)
        self.bots_minus.draw(surface)
        self.bots_plus.draw(surface)
        text(surface, (x0 + 365, 334 + y), str(s.bots), 23, theme.TEXT,
             bold=True, center=True)
        self.diff_btn.text = f"Level: {s.difficulty.capitalize()}"
        self.diff_btn.draw(surface)
        self.blinds_btn.text = "Blinds: " + \
            ("Rising" if s.tournament_blinds else "Static")
        self.blinds_btn.selected = s.tournament_blinds
        self.blinds_btn.draw(surface)

        # two equal option panels
        draw_panel(surface, pygame.Rect(x0, 386 + y, 390, 216), title="Local game")
        self.play_btn.draw(surface)

        draw_panel(surface, pygame.Rect(x0 + 410, 386 + y, 390, 216),
                   title="LAN multiplayer")
        text(surface, (x0 + 430, 436 + y),
             "One player hosts on port 7007 and shares", 14, theme.TEXT_DIM)
        text(surface, (x0 + 430, 454 + y),
             "their IP; others join.", 14, theme.TEXT_DIM)
        self.host_btn.draw(surface)
        text(surface, (x0 + 430, 559 + y), "Host IP:", 15, theme.TEXT_DIM)  # centred on the 44px input
        self.ip_input.draw(surface)
        self.join_btn.text = "Cancel" if self._pending_join else "Join"
        self.join_btn.draw(surface)

        # screen shortcuts under the panels
        self.settings_btn.draw(surface)
        self.help_btn.draw(surface)
        self.history_btn.draw(surface)

        if self.error:
            err = fonts.font(15, bold=True).render(self.error, True,
                                                   theme.BAD)
            box = err.get_rect().inflate(24, 12)
            box.midtop = (cx, 686 + y)
            theme.draw_pill(surface, box, border=theme.BAD,
                            bg=theme.DANGER_BG)
            surface.blit(err, err.get_rect(center=box.center))

        # footer strip
        footer = pygame.Rect(0, h - 52, w, 52)
        pygame.draw.rect(surface, theme.BACKDROP_TOP, footer)
        pygame.draw.line(surface,
                         theme.mix(theme.BORDER, theme.BACKDROP_TOP, 0.4),
                         (0, footer.top), (w, footer.top))
        text(surface, (18, h - 26), f"All-time: {self._stats_line}",
             14, theme.TEXT_DIM)
        blinds_txt = f"{theme.fmt(s.small_blind)}/{theme.fmt(s.big_blind)}"
        if s.tournament_blinds:
            blinds_txt += " rising"
        text(surface, (cx, h - 26),
             "Blinds {} · stack {} · bots {} · sound {} · music {} · animations {}".format(
                 blinds_txt, theme.fmt(s.start_stack), s.difficulty,
                 "on" if s.sound else "off", "on" if s.music else "off",
                 s.animations),
             14, theme.TEXT_DIM, center=True)
        hint_font = fonts.font(14)
        hint = hint_font.render(f"v{VERSION}  ·  F11 fullscreen", True, theme.TEXT_DIM)
        surface.blit(hint, hint.get_rect(topright=(w - 18, h - 26)))
