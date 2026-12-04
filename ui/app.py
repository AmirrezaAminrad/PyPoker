"""Application: pygame main loop and screen stack."""
from __future__ import annotations

import os
import secrets
import time

import pygame

# Being per-monitor DPI aware lets SDL see real desktop pixels: the window
# surface then matches the physical resolution and nothing is bitmap-stretched
# by the OS.
os.environ.setdefault("SDL_WINDOWS_DPI_AWARENESS", "permonitorv2")

from gfx import fonts, theme
from gfx.cardart import CardRenderer
from gfx.icon import make_icon
from gfx.sound import Music, SoundKit
from ui.backdrop import clear as clear_backdrop
from ui.config import Settings, save_settings

from net.server import PokerServer

from .menu import MenuScreen


MIN_WINDOW = (1366, 768)   # smallest client size: every screen is laid out to fit it

class App:
    def __init__(self, size=theme.WINDOW_SIZE, settings: Settings | None = None,
                 demo: bool = False):
        pygame.init()
        # cached Font/surface objects from a previous SDL session would
        # segfault; rebuild every cache that outlives a pygame restart
        fonts.clear_cache()
        clear_backdrop()
        pygame.display.set_caption(theme.TABLE_TITLE)
        # 32 px, as before: the exe's own .ico supplies the larger sizes
        pygame.display.set_icon(make_icon(32))
        self.size = size
        self.settings = settings or Settings()
        self.apply_theme()
        self.screens: list = []          # before _make_display: refit fires on_resize hooks
        self._sdl_window = None          # see _window()
        self.screen = self._make_display()
        self.clock = pygame.time.Clock()
        self.sound = SoundKit(enabled=self.settings.sound,
                              volume=self.settings.volume)
        self.music = Music(enabled=self.settings.music)
        self.music.set_volume(self.settings.volume)
        self.card_renderer: CardRenderer = _make_renderer()
        self.server: PokerServer | None = None
        # one LAN seat key per running game: rejoining a host reclaims the seat
        self.lan_token = secrets.token_hex(16)
        self.running = True
        self.demo = demo
        self._fade_alpha = 0.0   # screen-transition fade (0 = settled)
        # debounced re-fit after the OS window is resized
        self._pending_size: tuple[int, int] | None = None
        self._resize_deadline = 0.0
        # fullscreen switch requested by an event handler, applied on a later
        # frame once the requesting click has fully settled
        self._pending_fs: bool | None = None
        self._fs_requested_at = 0.0

    # ---------- display ----------

    def apply_theme(self) -> None:
        """Push the persisted felt / card-back choices into the theme so the
        next (re)build of every cached surface picks them up."""
        theme.set_felt_style(self.settings.felt_style)
        theme.set_card_back(self.settings.card_back)

    def apply_volume(self) -> None:
        """Push the master volume to the sound kit and the music stream."""
        self.sound.set_volume(self.settings.volume)
        self.music.set_volume(self.settings.volume)

    def _make_display(self) -> pygame.Surface:
        # Render 1:1 at the real window size: the display surface IS the
        # window client area, so there are no letterbox bars and text stays
        # crisp at any resolution. (The old SCALED approach kept a fixed
        # logical surface and letterboxed whenever the aspects differed.)
        try:
            if self.settings.fullscreen:
                desktop = pygame.display.get_desktop_sizes()[0]
                self.size = desktop
                return pygame.display.set_mode(desktop, pygame.FULLSCREEN)
        except pygame.error:
            self.settings.fullscreen = False
        self.size = tuple(self.size)
        screen = pygame.display.set_mode(self.size, pygame.RESIZABLE)
        self._fit_window()
        return pygame.display.get_surface()

    def _window(self):
        """The display's _sdl2 Window, created once and kept for the app's
        life. pygame stores a raw pointer to this object on the SDL window and
        fills every event's .window from it: a dropped temporary left events
        pointing at freed memory, which crashed the game at random (worst in
        the packaged exe)."""
        if self._sdl_window is None:
            from pygame._sdl2.video import Window

            self._sdl_window = Window.from_display_module()
        return self._sdl_window

    def _fit_window(self) -> None:
        """Maximize the OS window, then adopt its real client size so the
        render surface covers it edge to edge."""
        try:
            self._window().maximize()
        except Exception:
            pass   # a mis-sized window is never worth crashing the game
        real = self._client_size()
        if real:
            self.refit_to(real)

    def _client_size(self) -> tuple[int, int] | None:
        """Current OS-window client area in pixels (None if unreadable)."""
        try:
            w, h = self._window().size
            return (w, h) if w >= 320 and h >= 240 else None
        except Exception:
            return None

    def refit_to(self, size: tuple[int, int]) -> None:
        """Resize the render surface to the window's client area and let the
        open screens re-derive their layout. No-op when it already matches."""
        size = (max(MIN_WINDOW[0], int(size[0])), max(MIN_WINDOW[1], int(size[1])))
        if size == tuple(self.size):
            return
        try:
            self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
        except pygame.error:
            return
        self.size = size
        self._refit_hooks()

    def _refit_hooks(self) -> None:
        for screen in list(self.screens):
            hook = getattr(screen, "on_resize", None)
            if hook:
                hook(self.size)

    def set_fullscreen(self, enabled: bool) -> None:
        """Request a fullscreen switch; the window transition itself runs in
        a later frame (_apply_fullscreen) — never while the OS click that
        requested it is still being processed."""
        if bool(self.settings.fullscreen) == enabled:
            return
        self.settings.fullscreen = enabled
        self._pending_fs = enabled
        self._fs_requested_at = time.monotonic()

    def _apply_fullscreen(self, enabled: bool) -> None:
        # SDL2's own window-state switch, via the _sdl2 Window API: no window
        # re-creation, no display-mode churn. Hand-rolled transitions
        # (display.quit()/init(), set_mode flag changes, borderless restyles)
        # all corrupt the heap on Windows and segfault a few frames later,
        # mid-draw; display.toggle_fullscreen() survives but silently fails
        # about half the time going back to windowed.
        #
        # This must NOT run inside the event handler that requested it:
        # changing window state while Windows is dispatching the click/
        # keydown message re-enters SDL's message pump and corrupts the heap
        # the same way — hence the deferral.
        try:
            win = self._window()
            if enabled:
                win.set_fullscreen(True)   # at the desktop resolution
            else:
                win.set_windowed()
        except Exception:
            self.settings.fullscreen = not enabled
            return
        surf = pygame.display.get_surface()
        if surf is None:
            self.settings.fullscreen = not enabled
            return
        self.screen = surf
        self.size = surf.get_size()
        if not enabled:
            self._fit_window()   # back to a maximized window
        self._refit_hooks()
        # the canvas changed layout: drop stale pending resizes, and any
        # trailing click events so they can't fall through onto a widget in
        # the new layout (observed: a mouse-up re-hit the Music toggle)
        pygame.event.clear()
        self._pending_size = None
        pygame.display.set_caption(theme.TABLE_TITLE)
        save_settings(self.settings)

    # ---------- screens ----------

    def push_screen(self, screen) -> None:
        self.screens.append(screen)
        self._start_fade()

    def pop_screen(self) -> None:
        if self.screens:
            leaving = self.screens.pop()
            closer = getattr(leaving, "on_pop", None)
            if closer:
                closer()
        if not self.screens:
            self.running = False
        else:
            self._start_fade()

    def _start_fade(self) -> None:
        """Quick fade-in of the incoming screen (skipped when anims are off)."""
        self._fade_alpha = 235.0 if self.settings.anim_scale > 0 else 0.0

    def current(self):
        return self.screens[-1] if self.screens else None

    def start_hosting(self, mode_key: str, name: str, *, num_bots: int = 1,
                      num_seats: int = 5, blinds: tuple[int, int] = (10, 20),
                      start_stack: int = 1000, difficulty: str = "normal",
                      blind_schedule: list | None = None,
                      barks: bool = True) -> str | None:
        """Start a LAN host and open its table. Returns an error message when
        the port cannot be bound (another program or game is using 7007)."""
        from .game_screen import GameScreen

        server = PokerServer(mode_key, num_bots=num_bots, num_seats=num_seats,
                             blinds=blinds, start_stack=start_stack,
                             difficulty=difficulty, blind_schedule=blind_schedule,
                             barks=barks)
        server.host_name = name
        server.engine.players[0].name = name
        try:
            server.start()
        except OSError as e:
            server.stop()
            return f"Could not host on port {server.port}: {e.strerror or e}"
        self.server = server

        class _HostConn:
            """Connection view for the host: snapshots 'host' player, feeds updates."""

            def __init__(self, server):
                self.server = server

            def state(self) -> dict:
                return self.server.host_state()

            def send(self, kind: str, amount: int = 0, keep=(),
                     text: str | None = None) -> None:
                from engine.base import Phase
                engine = self.server.engine
                if kind == "chat":
                    self.server.add_chat("host", text or "")
                    return
                actor = engine.players[engine.actor] \
                    if engine.actor is not None and engine.actor >= 0 else None
                if actor is None or actor.id != "host":
                    if kind == "new_hand" and engine.phase == Phase.HAND_OVER:
                        engine.start_hand()
                    return
                from engine.players import Action, ActionKind
                if kind == "discard" and engine.phase == Phase.DISCARD:
                    engine.discard(tuple(keep))
                elif kind == "new_hand" and engine.phase == Phase.HAND_OVER:
                    engine.start_hand()
                else:
                    try:
                        engine._act(Action(ActionKind(kind), amount))
                    except Exception:
                        pass

            def update(self, dt: float) -> None:
                self.server.update(dt)

            def start_next_hand(self) -> None:
                self.send("new_hand")

            def close(self) -> None:
                self.server.stop()

        self.push_screen(GameScreen(self, _HostConn(server), is_host=True))
        return None

    # ---------- loop ----------

    def run(self, first_screen=None) -> None:
        self.push_screen(first_screen or MenuScreen(self))
        while self.running:
            dt = self.clock.tick(theme.FPS) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                elif event.type in (pygame.WINDOWRESIZED,
                                    pygame.VIDEORESIZE):
                    # Re-fit the render surface once the window stops moving
                    # (drag-resize fires a storm of events; recreating the
                    # surface on each would stutter).
                    self.screen = pygame.display.get_surface()
                    if not self.settings.fullscreen:
                        size = getattr(event, "size", None) or self._client_size()
                        if size:
                            # the table layout is only verified down to MIN_WINDOW
                            # the deferred refit below applies the floor to the OS window
                            self._pending_size = (max(size[0], MIN_WINDOW[0]),
                                                  max(size[1], MIN_WINDOW[1]))
                            self._resize_deadline = time.monotonic() + 0.12
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
                    self.set_fullscreen(not self.settings.fullscreen)
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE \
                        and len(self.screens) > 1:
                    consume = getattr(self.current(), "consume_esc", None)
                    if consume and consume():
                        pass          # the screen used Esc itself (chat input)
                    else:
                        self.pop_screen()
                elif self.current():
                    self.current().handle_event(event)
            if self._pending_fs is not None \
                    and time.monotonic() - self._fs_requested_at > 0.25 \
                    and not any(pygame.mouse.get_pressed()):
                self._apply_fullscreen(self._pending_fs)
                self._pending_fs = None
            if self._pending_size is not None \
                    and time.monotonic() >= self._resize_deadline:
                size = self._pending_size
                self._pending_size = None
                self.refit_to(size)   # already clamped to MIN_WINDOW
            if self.current():
                self.current().update(dt)
                self.current().draw(self.screen)
            if self._fade_alpha > 0:
                self._fade_alpha = max(0.0, self._fade_alpha - dt * 1500)
                overlay = pygame.Surface(self.size, pygame.SRCALPHA)
                overlay.fill((*theme.FADE, int(self._fade_alpha)))
                self.screen.blit(overlay, (0, 0))
            pygame.display.flip()
        if self.server:
            self.server.stop()
        pygame.quit()


def _make_renderer() -> CardRenderer:
    """Swap ProgrammaticCardRenderer for an image-based renderer later:
    implement gfx.cardart.CardRenderer and return it here instead."""
    return _Programmatic()


class _Programmatic(CardRenderer):
    def __init__(self):
        # pygame must be initialized before fonts; defer heavy setup.
        self._impl = None

    def _ensure(self):
        if self._impl is None:
            from gfx.cardart import ProgrammaticCardRenderer
            self._impl = ProgrammaticCardRenderer()
        return self._impl

    def face(self, card, size):
        return self._ensure().face(card, size)

    def back(self, size):
        return self._ensure().back(size)
