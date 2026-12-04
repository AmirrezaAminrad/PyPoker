"""Small UI widgets: buttons, sliders, toggles, text input, text helper.

Buttons ease their hover/press transitions over ~130ms using tick deltas
captured on state changes, so no per-frame update plumbing is needed.
"""
from __future__ import annotations

import pygame

from gfx import fonts, theme

_HOVER_MS = 130

_btn_fill_cache: dict[tuple, pygame.Surface] = {}


def _button_fill(w: int, h: int, r: int) -> pygame.Surface:
    """Rounded vertical sheen (white fading down) that gives buttons depth."""
    key = (w, h, r)
    surf = _btn_fill_cache.get(key)
    if surf is None:
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        steps = max(2, h // 3)
        for i in range(steps):
            a = int(26 * (1 - i / (steps - 1)))
            pygame.draw.rect(surf, (255, 255, 255, a),
                             (0, i * h // steps, w, h // steps + 1),
                             border_radius=r)
        _btn_fill_cache[key] = surf
    return surf


class Button:
    def __init__(self, rect: pygame.Rect, text: str, on_click=None,
                 enabled: bool = True, danger: bool = False,
                 primary: bool = False, hotkey: str | None = None):
        self.rect = rect
        self.hotkey = hotkey          # key-cap chip shown inside the button
        self.text = text
        self.on_click = on_click
        self.enabled = enabled
        self.danger = danger
        self.primary = primary
        self.hover = False
        self.selected = False
        self._pressed = False
        self._anim_from = (0, 0, 0)
        self._anim_start = -10_000

    # ---- color state ----

    def _target_bg(self) -> tuple[int, int, int]:
        if not self.enabled:
            return theme.BTN_DISABLED_BG
        if self.primary:
            return theme.ACCENT if self.hover else theme.ACCENT_DIM
        if self.danger:
            return theme.DANGER_BTN if self.hover else theme.DANGER_BTN_DIM
        if self.selected:
            return theme.SELECTED_BG if self.hover else theme.SELECTED_DIM
        return (theme.mix(theme.PANEL_LIGHT, (255, 255, 255), 0.12)
                if self.hover else theme.PANEL_LIGHT)

    def _current_bg(self, now: int) -> tuple[int, int, int]:
        target = self._target_bg()
        t = min(1.0, (now - self._anim_start) / _HOVER_MS)
        return theme.mix(self._anim_from, target, t)

    # ---- events ----

    def handle(self, event) -> bool:
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.rect.collidepoint(event.pos)
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 \
                and self.enabled and self.rect.collidepoint(event.pos):
            self._pressed = True
            if self.on_click:
                self.on_click()
            return True
        if event.type == pygame.MOUSEBUTTONUP:
            self._pressed = False
        return False

    def draw(self, surface: pygame.Surface) -> None:
        now = pygame.time.get_ticks()
        bg = self._current_bg(now)
        r = theme.RADIUS_BTN
        if not self._pressed:
            shadow = pygame.Surface(self.rect.size, pygame.SRCALPHA)
            pygame.draw.rect(shadow, (0, 0, 0, 90), shadow.get_rect(),
                             border_radius=r)
            surface.blit(shadow, self.rect.move(2, 3).topleft)
        pygame.draw.rect(surface, bg, self.rect, border_radius=r)
        surface.blit(_button_fill(self.rect.w, self.rect.h, r),
                     self.rect.topleft)
        if self.primary:
            border = theme.GOLD_PALE if self.hover else theme.ACCENT
        elif self.selected:
            border = theme.ACCENT
        elif self.enabled and self.danger:
            border = (theme.DANGER_BORDER if self.hover
                      else theme.mix(theme.DANGER_BORDER, (0, 0, 0), 0.15))
        elif self.enabled:
            border = theme.ACCENT if self.hover else theme.BORDER
        else:
            border = theme.BTN_DISABLED_BORDER
        pygame.draw.rect(surface, border, self.rect, 2, border_radius=r)
        if self.primary:
            color = (theme.BTN_TEXT_DARK if self.enabled
                     else theme.mix(theme.BTN_TEXT_DARK, theme.TEXT_DIM, 0.3))
        else:
            color = theme.TEXT_DIM if not self.enabled else theme.TEXT
        # key-cap chip on the left edge; the label centres in what remains
        pad = 0
        if self.hotkey and self.enabled:
            cap = fonts.font(12, bold=True).render(self.hotkey, True,
                                                   theme.BTN_TEXT_DARK if self.primary
                                                   else theme.TEXT_DIM)
            chip = pygame.Rect(0, 0, max(18, cap.get_width() + 10), 18)
            chip.midleft = (self.rect.x + 9, self.rect.centery)
            pygame.draw.rect(surface,
                             theme.mix(bg, (255, 255, 255), 0.30) if self.primary
                             else theme.mix(bg, (0, 0, 0), 0.38),
                             chip, border_radius=5)
            pygame.draw.rect(surface, theme.mix(bg, (255, 255, 255), 0.22), chip,
                             1, border_radius=5)
            surface.blit(cap, cap.get_rect(center=chip.center))
            pad = chip.w + 8
        size = 20
        while size > 14 and fonts.font(size, bold=True).size(self.text)[0] > self.rect.w - 16 - pad:
            size -= 1
        label = fonts.font(size, bold=True).render(self.text, True, color)
        pos = label.get_rect(center=(self.rect.centerx + pad // 2, self.rect.centery))
        if self._pressed:
            pos = pos.move(0, 1)
        surface.blit(label, pos)


class Toggle:
    """Pill-style switch: the knob slides right and the track turns gold."""

    _SLIDE_MS = 100

    def __init__(self, rect: pygame.Rect, value: bool = False, on_change=None):
        self.rect = rect
        self.value = value
        self.on_change = on_change
        self._slide_from = 0.0
        self._slide_start = -10_000

    def handle(self, event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 \
                and self.rect.collidepoint(event.pos):
            self.value = not self.value
            self._slide_from = float(self.knob_x())
            self._slide_start = pygame.time.get_ticks()
            if self.on_change:
                self.on_change(self.value)
            return True
        return False

    def knob_x(self) -> int:
        track = self.rect.inflate(0, -8)
        r = track.h // 2
        return track.right - r if self.value else track.left + r

    def draw(self, surface: pygame.Surface) -> None:
        track = self.rect.inflate(0, -8)
        r = track.h // 2
        # eased knob slide (~100 ms) after a click, instant otherwise
        t = min(1.0, (pygame.time.get_ticks() - self._slide_start)
                / self._SLIDE_MS)
        t = 1 - (1 - t) ** 3
        kx = int(self._slide_from + (self.knob_x() - self._slide_from) * t)
        if self.value:
            # two-step shading so the gold track reads as lit, not flat
            grad = pygame.Surface(track.size, pygame.SRCALPHA)
            pygame.draw.rect(grad,
                             theme.mix(theme.ACCENT, (52, 40, 16), 0.5),
                             grad.get_rect(), border_radius=r)
            pygame.draw.rect(grad, theme.ACCENT,
                             (0, 0, track.w, track.h - 4), border_radius=r)
            surface.blit(grad, track.topleft)
            pygame.draw.rect(surface,
                             theme.mix(theme.ACCENT, (255, 255, 255), 0.35),
                             track, 1, border_radius=r)
        else:
            pygame.draw.rect(surface, theme.PANEL_DARK, track, border_radius=r)
            pygame.draw.rect(surface, theme.BORDER, track, 1, border_radius=r)
        # knob: right when on, left when off
        kr = r - 3
        pygame.draw.circle(surface, theme.BACKGROUND,
                           (kx + 1, track.centery + 1), kr)
        pygame.draw.circle(surface, theme.TEXT, (kx, track.centery), kr)
        pygame.draw.circle(surface, theme.TEXT_DIM, (kx, track.centery), kr, 1)


class Slider:
    """Horizontal integer slider with drag handling and a value label."""

    def __init__(self, rect: pygame.Rect, min_value: int, max_value: int,
                 value: int, step: int = 1, on_change=None, suffix: str = "",
                 label_above: bool = False):
        self.rect = rect
        self.min_value = min_value
        self.max_value = max_value
        self.step = step
        self.suffix = suffix
        self.label_above = label_above   # value rides over the handle
        self.on_change = on_change
        self.value = min(max_value, max(min_value, value))
        self._dragging = False
        self._hover = False

    @property
    def dragging(self) -> bool:
        return self._dragging

    def _value_from_x(self, x: int) -> int:
        frac = (x - self.rect.x) / max(1, self.rect.w)
        raw = self.min_value + frac * (self.max_value - self.min_value)
        return min(self.max_value,
                   max(self.min_value, round(raw / self.step) * self.step))

    def handle(self, event) -> bool:
        if event.type == pygame.MOUSEMOTION:
            self._hover = self.rect.inflate(0, 16).collidepoint(event.pos)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 \
                and self.rect.inflate(0, 16).collidepoint(event.pos):
            self._dragging = True
            self._set(self._value_from_x(event.pos[0]))
            return True
        if event.type == pygame.MOUSEMOTION and self._dragging:
            self._set(self._value_from_x(event.pos[0]))
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 \
                and self._dragging:
            self._dragging = False
            return True
        return False

    def _set(self, value: int) -> None:
        if value != self.value:
            self.value = value
            if self.on_change:
                self.on_change(value)

    @property
    def handle_x(self) -> int:
        frac = (self.value - self.min_value) / max(1, self.max_value - self.min_value)
        return int(self.rect.x + frac * self.rect.w)

    def draw(self, surface: pygame.Surface) -> None:
        track = pygame.Rect(0, 0, self.rect.w, 8)
        track.midleft = (self.rect.x, self.rect.centery)
        pygame.draw.rect(surface, theme.mix(theme.PANEL_DARK, theme.BORDER, 0.6),
                         track, border_radius=4)
        fill = pygame.Rect(track)
        fill.width = max(8, self.handle_x - self.rect.x)
        active = self._dragging or self._hover
        pygame.draw.rect(surface, theme.ACCENT if active else theme.ACCENT_DIM,
                         fill, border_radius=4)
        # handle with grip lines
        hx, hy = self.handle_x, self.rect.centery
        r = 12 if active else 11
        pygame.draw.circle(surface, theme.BACKGROUND, (hx + 1, hy + 2), r)
        pygame.draw.circle(surface, theme.ACCENT, (hx, hy), r)
        pygame.draw.circle(surface, theme.GOLD_PALE, (hx, hy), r, 2)
        for gx in (-3, 1):
            pygame.draw.line(surface,
                             theme.mix(theme.ACCENT_DIM, (0, 0, 0), 0.25),
                             (hx + gx, hy - 5), (hx + gx, hy + 5), 2)
        # value label: over the handle (bar sliders) or after the track
        f = fonts.font(16, bold=True)
        if self.label_above:
            label = f.render(f"{theme.fmt(self.value)}{self.suffix}", True, theme.ACCENT)
            surface.blit(label, label.get_rect(
                midbottom=(hx, hy - r - 4)))
        else:
            label = f.render(f"{theme.fmt(self.value)}{self.suffix}", True, theme.TEXT)
            surface.blit(label, label.get_rect(midleft=(self.rect.right + 12,
                                                        self.rect.centery)))


def text(surface, pos, s, size=18, color=theme.TEXT, bold=False,
         center=False, serif=False):
    f = fonts.font(size, bold=bold, serif=serif)
    t = f.render(s, True, color)
    rect = t.get_rect(center=pos) if center else t.get_rect(topleft=pos)
    surface.blit(t, rect)
    return rect


def text_tracked(surface, pos, s, size=18, color=theme.TEXT, bold=False,
                 serif=True, tracking=0, center=False):
    """Letterspaced display text — the Royale title treatment. Draw it twice
    (shadow pass, then main pass) for the double-rendered hero look."""
    f = fonts.font(size, bold=bold, serif=serif)
    if tracking <= 0 or len(s) < 2:
        return text(surface, pos, s, size, color, bold, center, serif)
    widths = [f.render(ch, True, color).get_width() for ch in s]
    total = sum(widths) + tracking * (len(s) - 1)
    x = pos[0] - total // 2 if center else pos[0]
    y = pos[1] - f.get_height() // 2 if center else pos[1]
    for ch, w in zip(s, widths):
        surface.blit(f.render(ch, True, color), (x, y))
        x += w + tracking
    rect = pygame.Rect(0, 0, total, f.get_height())
    if center:
        rect.center = pos
    else:
        rect.topleft = pos
    return rect


_panel_grad_cache: dict[tuple, pygame.Surface] = {}


def draw_panel(surface, rect: pygame.Rect, title: str | None = None) -> None:
    """Standard rounded panel: vertical shading, lit top edge, hairline
    border, optional titled header rule."""
    key = (rect.w, rect.h)
    grad = _panel_grad_cache.get(key)
    if grad is None:
        grad = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
        steps = max(2, rect.h // 4)
        for i in range(steps):
            col = theme.mix(theme.PANEL, theme.PANEL_DARK, i / (steps - 1))
            pygame.draw.rect(grad, col, (0, i * rect.h // steps,
                                         rect.w, rect.h // steps + 1),
                             border_radius=theme.RADIUS_PANEL)
        _panel_grad_cache[key] = grad
    surface.blit(grad, rect.topleft)
    pygame.draw.line(surface, theme.mix(theme.PANEL, (255, 255, 255), 0.10),
                     (rect.x + 12, rect.y + 1), (rect.right - 12, rect.y + 1))
    pygame.draw.rect(surface, theme.PANEL_LIGHT, rect, 1,
                     border_radius=theme.RADIUS_PANEL)
    if title:
        f = fonts.font(19, bold=True, serif=True)
        surface.blit(f.render(title, True, theme.ACCENT),
                     (rect.x + 18, rect.y + 12))
        pygame.draw.line(surface, theme.BORDER, (rect.x + 14, rect.y + 42),
                         (rect.right - 14, rect.y + 42), 1)


class TextInput:
    def __init__(self, rect: pygame.Rect, initial: str = "", numeric: bool = False):
        self.rect = rect
        self.value = initial
        self.numeric = numeric
        self.focused = False

    def handle(self, event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.focused = self.rect.collidepoint(event.pos)
            return False
        if event.type == pygame.KEYDOWN and self.focused:
            if event.key == pygame.K_BACKSPACE:
                self.value = self.value[:-1]
                return True
            if event.key == pygame.K_RETURN:
                return True
            ch = event.unicode
            if ch and (ch.isdigit() if self.numeric else ch.isprintable()) and len(self.value) < 24:
                self.value += ch
                return True
        return False

    def draw(self, surface: pygame.Surface) -> None:
        pygame.draw.rect(surface, theme.PANEL_DARK, self.rect, border_radius=6)
        if self.focused:
            glow = pygame.Surface(self.rect.inflate(6, 6).size, pygame.SRCALPHA)
            pygame.draw.rect(glow, (*theme.ACCENT, 60), glow.get_rect(), 2,
                             border_radius=8)
            surface.blit(glow, self.rect.inflate(6, 6).topleft)
        border = theme.ACCENT if self.focused else theme.BORDER
        pygame.draw.rect(surface, border, self.rect, 2, border_radius=6)
        caret = "|" if (self.focused and
                        (pygame.time.get_ticks() // 500) % 2 == 0) else ""
        t = fonts.font(20).render(self.value + caret, True, theme.TEXT)
        inner = self.rect.inflate(-12, 0)
        if t.get_width() > inner.w:
            # overflow: pin the tail (with the caret) to the right edge
            surface.set_clip(inner)
            surface.blit(t, (self.rect.right - 6 - t.get_width(),
                             self.rect.centery - t.get_height() // 2))
            surface.set_clip(None)
        else:
            surface.blit(t, (self.rect.x + 6,
                             self.rect.centery - t.get_height() // 2))
