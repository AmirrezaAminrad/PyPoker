"""Persisted game settings (config.json in the project root, or next to the exe)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from appinfo import APP_DIR

CONFIG_PATH = APP_DIR / "config.json"

ANIM_MODES = ("normal", "fast", "off")
# Money is film scale (x1000 the old 100..10,000 stacks / 4..200 blinds)
STACK_MIN, STACK_MAX, STACK_STEP = 100_000, 10_000_000, 100_000
BB_MIN, BB_MAX, BB_STEP = 4_000, 200_000, 2_000
OLD_SCALE_MAX = {"start_stack": 10_000, "big_blind": 200}  # saved values at or below predate it
DIFFICULTIES = ("easy", "normal", "hard")
# how the dealer shuffles on screen; cosmetic, the deck order is always uniform
SHUFFLE_STYLES = ("riffle", "overhand", "strip", "wash")


@dataclass
class Settings:
    player_name: str = "You"
    bots: int = 3
    start_stack: int = 1_000_000   # film-scale money (chips 5..100,000,
    big_blind: int = 20_000        # plaques 500,000 / 1,000,000)
    sound: bool = True
    music: bool = True             # background track loop
    volume: int = 70               # master volume, 0-100
    animations: str = "normal"     # normal | fast | off
    hints: bool = True
    tournament_blinds: bool = False  # blinds rise on a schedule
    difficulty: str = "normal"       # easy | normal | hard
    fullscreen: bool = False         # fullscreen via the SDL2 Window API
    barks: bool = True               # personality chat one-liners from bots
    felt_style: str = "royale"       # gfx.theme.FELT_STYLES key
    card_back: str = "royale"        # gfx.theme.CARD_BACKS key
    shuffle_style: str = "riffle"    # SHUFFLE_STYLES key

    @property
    def small_blind(self) -> int:
        return max(1, self.big_blind // 2)

    @property
    def anim_scale(self) -> float:
        """Duration multiplier for animations."""
        return {"normal": 1.0, "fast": 0.5, "off": 0.0}.get(self.animations, 1.0)

    def clamp(self) -> None:
        self.bots = min(8, max(1, int(self.bots)))
        self.start_stack = min(STACK_MAX, max(STACK_MIN, int(self.start_stack)))
        self.big_blind = min(BB_MAX, max(BB_MIN, int(self.big_blind)))
        self.volume = min(100, max(0, int(self.volume)))
        if self.animations not in ANIM_MODES:
            self.animations = "normal"
        if self.difficulty not in DIFFICULTIES:
            self.difficulty = "normal"
        if self.shuffle_style not in SHUFFLE_STYLES:
            self.shuffle_style = "riffle"
        try:
            from gfx.theme import CARD_BACKS, FELT_STYLES
            if self.felt_style not in FELT_STYLES:
                self.felt_style = "royale"
            if self.card_back not in CARD_BACKS:
                self.card_back = "royale"
        except Exception:   # theme unavailable: leave keys, app falls back
            pass


def load_settings() -> Settings:
    s = Settings()
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        for key in ("player_name", "bots", "start_stack", "big_blind",
                    "sound", "music", "volume", "animations", "hints",
                    "tournament_blinds", "difficulty", "fullscreen",
                    "barks", "felt_style", "card_back", "shuffle_style"):
            if key in data:
                setattr(s, key, data[key])
        # one-time migration: configs saved before film-scale money
        # (per key: old and new ranges don't overlap, so each is unambiguous)
        for key, old_max in OLD_SCALE_MAX.items():
            if key in data and int(data[key]) <= old_max:
                setattr(s, key, int(data[key]) * 1000)
    except (OSError, ValueError, TypeError):
        pass
    s.clamp()
    return s


def save_settings(s: Settings) -> None:
    s.clamp()
    try:
        CONFIG_PATH.write_text(json.dumps(asdict(s), indent=2), encoding="utf-8")
    except OSError:
        pass
