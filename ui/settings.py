"""Settings screen: sound, music, volume, animations, hints, difficulty,
tournament blinds, bot table talk, felt & card-back style, shuffle style,
stacks, blinds."""
from __future__ import annotations

import pygame

from gfx import fonts, theme
from gfx.theme import CARD_BACKS, FELT_STYLES
from ui.config import (BB_MAX, BB_MIN, BB_STEP, DIFFICULTIES, SHUFFLE_STYLES,
                       STACK_MAX, STACK_MIN, STACK_STEP, save_settings)

from .backdrop import build as build_backdrop
from .widgets import Button, Slider, Toggle, draw_panel, text


class SettingsScreen:
    def __init__(self, app):
        self.app = app
        s = app.settings
        # grid: labels live in the left column, controls start at CTRL_X.
        # The panel is designed on an 800-tall grid; taller windows pad it
        # top and bottom evenly (see _relayout).
        self.widgets: list = []
        self._design(s)

        self._relayout()

    def _design(self, s) -> None:
        """Create widgets (value wiring); rects come from _relayout."""

        def toggle(value: bool, on_change) -> Toggle:
            t = Toggle(pygame.Rect(0, 0, 56, 30), value,
                       on_change=on_change)
            self.widgets.append(t)
            return t

        self.sound_toggle = toggle(s.sound, self._set_sound)
        self.fs_toggle = toggle(s.fullscreen, self._set_fullscreen)
        self.hints_toggle = toggle(s.hints, self._set_hints)
        self.music_toggle = toggle(s.music, self._set_music)
        self.tour_toggle = toggle(s.tournament_blinds, self._set_tournament)
        self.barks_toggle = toggle(s.barks, self._set_barks)

        self.diff_buttons = {}
        for level in DIFFICULTIES:
            btn = Button(pygame.Rect(0, 0, 118, 40), level.capitalize(),
                         lambda m=level: self._set_difficulty(m))
            self.diff_buttons[level] = btn
            self.widgets.append(btn)

        self.anim_buttons = {}
        for mode in ("normal", "fast", "off"):
            btn = Button(pygame.Rect(0, 0, 118, 40), mode.capitalize(),
                         lambda m=mode: self._set_anim(m))
            self.anim_buttons[mode] = btn
            self.widgets.append(btn)

        self.stack_slider = Slider(pygame.Rect(0, 0, 380, 30),
                                   STACK_MIN, STACK_MAX, s.start_stack,
                                   step=STACK_STEP)
        self.widgets.append(self.stack_slider)

        self.blind_slider = Slider(pygame.Rect(0, 0, 380, 30),
                                   BB_MIN, BB_MAX, s.big_blind, step=BB_STEP)
        self.widgets.append(self.blind_slider)

        self.volume_slider = Slider(pygame.Rect(0, 0, 380, 30),
                                    0, 100, s.volume, step=5, suffix="%",
                                    on_change=self._set_volume)
        self.widgets.append(self.volume_slider)

        self.felt_buttons = {}
        for key, style in FELT_STYLES.items():
            btn = Button(pygame.Rect(0, 0, 110, 36), style["label"],
                         lambda k=key: self._set_felt(k))
            self.felt_buttons[key] = btn
            self.widgets.append(btn)

        self.back_buttons = {}
        for key, style in CARD_BACKS.items():
            btn = Button(pygame.Rect(0, 0, 110, 36), style["label"],
                         lambda k=key: self._set_card_back(k))
            self.back_buttons[key] = btn
            self.widgets.append(btn)

        self.shuffle_buttons = {}
        for key in SHUFFLE_STYLES:
            btn = Button(pygame.Rect(0, 0, 110, 36), key.capitalize(),
                         lambda k=key: self._set_shuffle(k))
            self.shuffle_buttons[key] = btn
            self.widgets.append(btn)

        self.back_btn = Button(pygame.Rect(0, 0, 200, 46),
                               "Save & Back", self._save, primary=True)
        self.widgets.append(self.back_btn)

    def _relayout(self) -> None:
        w, h = self.app.size
        self._y_off = max(0, (h - 800) // 2)
        cx = w // 2
        y = self._y_off
        ctrl_x = cx - 150
        self.label_x = cx - 330
        self.sound_toggle.rect.topleft = (ctrl_x, 162 + y)
        self.fs_toggle.rect.topleft = (cx + 230, 162 + y)
        self.hints_toggle.rect.topleft = (ctrl_x, 214 + y)
        self.music_toggle.rect.topleft = (cx + 230, 214 + y)
        self.tour_toggle.rect.topleft = (ctrl_x, 260 + y)
        self.barks_toggle.rect.topleft = (cx + 230, 260 + y)
        for i, btn in enumerate(self.diff_buttons.values()):
            btn.rect.topleft = (ctrl_x + i * 130, 320 + y)
        for i, btn in enumerate(self.anim_buttons.values()):
            btn.rect.topleft = (ctrl_x + i * 130, 370 + y)
        self.stack_slider.rect.topleft = (ctrl_x, 440 + y)
        self.blind_slider.rect.topleft = (ctrl_x, 482 + y)
        self.volume_slider.rect.topleft = (ctrl_x, 524 + y)
        for i, btn in enumerate(self.felt_buttons.values()):
            btn.rect.topleft = (ctrl_x + i * 118, 580 + y)
        for i, btn in enumerate(self.back_buttons.values()):
            btn.rect.topleft = (ctrl_x + i * 118, 622 + y)
        for i, btn in enumerate(self.shuffle_buttons.values()):
            btn.rect.topleft = (ctrl_x + i * 118, 664 + y)
        self.back_btn.rect.center = (cx, 731 + y)

    def on_resize(self, size: tuple[int, int]) -> None:
        self._relayout()

    def _set_sound(self, value: bool) -> None:
        self.app.settings.sound = value
        if self.app.sound:
            self.app.sound.enabled = value

    def _set_music(self, value: bool) -> None:
        self.app.settings.music = value
        if self.app.music:
            self.app.music.set_enabled(value)

    def _set_volume(self, value: int) -> None:
        self.app.settings.volume = value
        self.app.apply_volume()

    def _set_hints(self, value: bool) -> None:
        self.app.settings.hints = value

    def _set_fullscreen(self, value: bool) -> None:
        self.app.set_fullscreen(value)

    def _set_difficulty(self, level: str) -> None:
        self.app.settings.difficulty = level

    def _set_anim(self, mode: str) -> None:
        self.app.settings.animations = mode

    def _set_tournament(self, value: bool) -> None:
        self.app.settings.tournament_blinds = value

    def _set_barks(self, value: bool) -> None:
        self.app.settings.barks = value

    def _set_felt(self, key: str) -> None:
        self.app.settings.felt_style = key
        self.app.apply_theme()
        self.app._refit_hooks()   # rebuild any open table renderers

    def _set_card_back(self, key: str) -> None:
        self.app.settings.card_back = key
        self.app.apply_theme()
        self.app._refit_hooks()

    def _set_shuffle(self, key: str) -> None:
        self.app.settings.shuffle_style = key

    def _save(self) -> None:
        self.app.pop_screen()   # on_pop stores the values, same as Esc

    def on_pop(self) -> None:
        s = self.app.settings
        s.start_stack = self.stack_slider.value
        s.big_blind = self.blind_slider.value
        s.volume = self.volume_slider.value
        save_settings(s)

    def handle_event(self, event) -> None:
        for w in self.widgets:
            w.handle(event)

    def update(self, dt: float) -> None:
        pass

    def draw(self, surface: pygame.Surface) -> None:
        surface.blit(build_backdrop(*self.app.size), (0, 0))
        w, h = self.app.size
        cx = w // 2
        y = self._y_off
        lx, cxp = self.label_x, cx - 150
        panel = pygame.Rect(0, 0, 820, 640)   # fits a 768-tall window
        panel.center = (cx, 440 + y)
        draw_panel(surface, panel)
        pygame.draw.line(surface,
                         theme.mix(theme.ACCENT_DIM, theme.BACKGROUND, 0.4),
                         (0, 0), (w, 0), 2)

        text(surface, (cx, 96 + y), "Settings", 38, theme.ACCENT, bold=True,
             center=True, serif=True)

        # toggle rows: title and caption share the toggle's vertical midline
        self.sound_toggle.draw(surface)
        self._row(surface, lx, self.sound_toggle, "Sound effects",
                  cxp + 70, "card & chip sounds")
        self.fs_toggle.value = self.app.settings.fullscreen
        self.fs_toggle.draw(surface)
        self._row(surface, cx + 110, self.fs_toggle, "Fullscreen",
                  cx + 300, "or F11")

        self.hints_toggle.draw(surface)
        self._row(surface, lx, self.hints_toggle, "Hand hints",
                  cxp + 70, "made hand & pot odds")
        self.music_toggle.value = self.app.settings.music
        self.music_toggle.draw(surface)
        self._row(surface, cx + 110, self.music_toggle, "Music",
                  cx + 300, "background track")

        self.tour_toggle.draw(surface)
        self._row(surface, lx, self.tour_toggle, "Tournament blinds",
                  cxp + 70, "blinds rise every 8 hands")
        self.barks_toggle.value = self.app.settings.barks
        self.barks_toggle.draw(surface)
        self._row(surface, cx + 110, self.barks_toggle, "Bot table talk",
                  cx + 300, "chat quips")

        self._rule(surface, panel, 306 + y)
        text(surface, (lx, 326 + y), "Bot difficulty", 18, theme.TEXT)
        text(surface, (lx, 350 + y), "scales bluffs & calls", 14, theme.TEXT_DIM)
        for level, btn in self.diff_buttons.items():
            btn.selected = self.app.settings.difficulty == level
            btn.draw(surface)

        text(surface, (lx, 380 + y), "Animations", 18, theme.TEXT)
        for mode, btn in self.anim_buttons.items():
            btn.selected = self.app.settings.animations == mode
            btn.draw(surface)

        self._rule(surface, panel, 424 + y)
        text(surface, (lx, 444 + y), "Starting stack", 18, theme.TEXT)
        self.stack_slider.draw(surface)

        text(surface, (lx, 486 + y), "Big blind (small = half)", 18, theme.TEXT)
        self.blind_slider.draw(surface)

        text(surface, (lx, 528 + y), "Master volume", 18, theme.TEXT)
        self.volume_slider.draw(surface)

        self._rule(surface, panel, 568 + y)
        text(surface, (lx, 587 + y), "Table felt", 18, theme.TEXT)
        for key, btn in self.felt_buttons.items():
            btn.selected = self.app.settings.felt_style == key
            btn.draw(surface)

        text(surface, (lx, 629 + y), "Card back", 18, theme.TEXT)
        for key, btn in self.back_buttons.items():
            btn.selected = self.app.settings.card_back == key
            btn.draw(surface)

        text(surface, (lx, 671 + y), "Shuffle style", 18, theme.TEXT)
        for key, btn in self.shuffle_buttons.items():
            btn.selected = self.app.settings.shuffle_style == key
            btn.draw(surface)

        self.back_btn.draw(surface)

    @staticmethod
    def _row(surface: pygame.Surface, x: int, toggle: Toggle, title: str,
             caption_x: int, caption: str) -> None:
        """Title + caption centred on a toggle's midline."""
        cy = toggle.rect.centery
        t = fonts.font(18).render(title, True, theme.TEXT)
        surface.blit(t, t.get_rect(midleft=(x, cy)))
        c = fonts.font(14).render(caption, True, theme.TEXT_DIM)
        surface.blit(c, c.get_rect(midleft=(caption_x, cy)))

    @staticmethod
    def _rule(surface: pygame.Surface, panel: pygame.Rect, y: int) -> None:
        pygame.draw.line(surface, theme.BORDER,
                         (panel.x + 20, y), (panel.right - 20, y), 1)
