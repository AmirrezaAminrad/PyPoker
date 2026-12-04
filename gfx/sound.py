"""Programmatic sound effects — synthesized at startup, no audio assets.

All effects are short synthesized one-shots (sine pings, noise bursts).
If no audio device is available (headless machines), everything degrades to
silent no-ops. Background music is the one real audio asset (music/*.mp3),
streamed through pygame.mixer.music.
"""
from __future__ import annotations

import array
import math
import random
import struct

import pygame

from appinfo import APP_DIR

_SAMPLE_RATE = 22050
_MUSIC_TRACK = "background.mp3"


def _render(samples: list[float]) -> bytes:
    """Floats in [-1, 1] -> interleaved stereo 16-bit buffer."""
    out = array.array("h")
    for s in samples:
        v = int(max(-1.0, min(1.0, s)) * 32767)
        out.append(v)
        out.append(v)
    return out.tobytes()


def _tone(freq: float, ms: float, volume: float = 0.5,
          decay: float = 6.0, rate: int = _SAMPLE_RATE) -> list[float]:
    n = int(rate * ms / 1000)
    return [
        volume * math.sin(2 * math.pi * freq * i / rate)
        * math.exp(-decay * i / n)
        for i in range(n)
    ]


def _noise(ms: float, volume: float = 0.4, decay: float = 9.0,
           rng: random.Random | None = None,
           rate: int = _SAMPLE_RATE) -> list[float]:
    rng = rng or random.Random(7)
    n = int(rate * ms / 1000)
    return [
        volume * (rng.random() * 2 - 1) * math.exp(-decay * i / n)
        for i in range(n)
    ]


def _mix(*layers: list[float]) -> list[float]:
    n = max(len(l) for l in layers)
    return [sum(l[i] for l in layers if i < len(l)) for i in range(n)]


def _concat(*parts: list[float], gap_ms: float = 30,
            rate: int = _SAMPLE_RATE) -> list[float]:
    gap = [0.0] * int(rate * gap_ms / 1000)
    out: list[float] = []
    for p in parts:
        out += p + gap
    return out


def build_sounds(rate: int = _SAMPLE_RATE) -> dict[str, pygame.mixer.Sound]:
    """Synthesize every effect at the mixer's sample rate (buffers are
    interpreted at whatever rate pygame.mixer was initialized with)."""
    rng = random.Random(7)
    cards = _mix(_noise(50, 0.5, 10, rng, rate), _tone(5200, 40, 0.10, 8, rate))
    chips = _concat(
        _mix(_tone(1850, 45, 0.30, 7, rate), _tone(2450, 40, 0.18, 9, rate)),
        _mix(_tone(2100, 40, 0.22, 8, rate),),
        rate=rate,
    )
    fold = _mix(_tone(150, 110, 0.45, 5, rate), _noise(60, 0.12, 12, rng, rate))
    # check: a soft double knuckle-knock on the table — distinct from the
    # chip clink of a call so the action is audible without looking
    check = _concat(
        _mix(_tone(175, 50, 0.50, 9, rate), _noise(25, 0.10, 14, rng, rate)),
        _mix(_tone(140, 65, 0.55, 8, rate), _noise(25, 0.10, 14, rng, rate)),
        gap_ms=55, rate=rate,
    )
    turn = _mix(_tone(880, 160, 0.30, 4, rate), _tone(1320, 120, 0.12, 5, rate))
    win = _concat(
        _tone(523, 110, 0.32, 3.5, rate),   # C5
        _tone(659, 110, 0.32, 3.5, rate),   # E5
        _tone(784, 200, 0.36, 2.5, rate),   # G5
        rate=rate,
    )
    allin = _concat(
        _tone(220, 140, 0.42, 3, rate),
        _tone(110, 260, 0.45, 2, rate),
        rate=rate,
    )
    deal = _noise(35, 0.30, 12, rng, rate)
    return {
        "card": pygame.mixer.Sound(buffer=_render(cards)),
        "chip": pygame.mixer.Sound(buffer=_render(chips)),
        "fold": pygame.mixer.Sound(buffer=_render(fold)),
        "check": pygame.mixer.Sound(buffer=_render(check)),
        "turn": pygame.mixer.Sound(buffer=_render(turn)),
        "win": pygame.mixer.Sound(buffer=_render(win)),
        "all_in": pygame.mixer.Sound(buffer=_render(allin)),
        "deal": pygame.mixer.Sound(buffer=_render(deal)),
    }


class SoundKit:
    """Plays named effects; safe to use with no audio device at all."""

    def __init__(self, enabled: bool = True, volume: int = 70):
        self.enabled = enabled
        self.ok = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(_SAMPLE_RATE, -16, 2, 512)
            # pygame.init() may already have started the mixer at its own
            # rate; synthesize at whatever rate buffers will be played at.
            self.sounds = build_sounds(pygame.mixer.get_init()[0])
            self.ok = True
        except (pygame.error, SystemError):
            self.ok = False
        self.set_volume(volume)

    def set_volume(self, percent: int) -> None:
        """Master volume 0-100, applied to every synthesized effect."""
        level = min(100, max(0, int(percent))) / 100
        if not self.ok:
            return
        try:
            for snd in self.sounds.values():
                snd.set_volume(level)
        except pygame.error:
            pass

    def play(self, name: str) -> None:
        if self.ok and self.enabled and name in self.sounds:
            try:
                self.sounds[name].play()
            except pygame.error:
                pass


class Music:
    """Loops the background track through pygame.mixer.music.

    Kept quiet (background level under the synthesized effects) and fully
    optional: with no audio device or a missing track this is a silent
    no-op, never a crash.
    """

    def __init__(self, enabled: bool = True, volume: float = 0.35):
        self.enabled = enabled
        self.ok = False
        self.path = APP_DIR / "music" / _MUSIC_TRACK
        self.volume = volume
        try:
            if pygame.mixer.get_init():
                pygame.mixer.music.load(str(self.path))
                self.ok = True
        except (pygame.error, OSError):
            self.ok = False
        self._start_if_enabled()

    def set_volume(self, percent: int) -> None:
        """Master volume 0-100 under the effects bed (music rides lower)."""
        self.volume = 0.35 * (min(100, max(0, int(percent))) / 100)
        if not (self.ok and self.enabled):
            return
        try:
            pygame.mixer.music.set_volume(self.volume)
        except pygame.error:
            pass

    def _start_if_enabled(self) -> None:
        if not (self.ok and self.enabled):
            return
        pygame.mixer.music.set_volume(self.volume)
        try:
            pygame.mixer.music.play(loops=-1)
        except pygame.error:
            self.ok = False

    def set_enabled(self, on: bool) -> None:
        self.enabled = on
        if not self.ok:
            return
        try:
            if on:
                if not pygame.mixer.music.get_busy():
                    self._start_if_enabled()
            else:
                pygame.mixer.music.stop()
        except pygame.error:
            self.ok = False
