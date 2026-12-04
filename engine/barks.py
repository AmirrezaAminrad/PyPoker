"""Bot table talk: personality-flavored one-liners injected into the chat.

The BarkDirector watches an engine's event stream and lets bots quip on
notable moments (going all-in, dragging a big pot, blinds going up). It is
pure engine-side logic — no pygame, no sockets — so local play and the LAN
server drive it identically. Barks are throttled (per-bot cooldown, chance
gate) so the chat reads as table flavor, not spam.
"""
from __future__ import annotations

import random

from .base import Event, GameEngine

# style -> trigger -> lines. Styles match bot.STYLE_PRESETS names.
LINES: dict[str, dict[str, list[str]]] = {
    "all_in": {
        "Rock": [
            "All in. The numbers were never close.",
            "Every chip in. I do not do half measures.",
            "This is what patience was saving for.",
        ],
        "Steady": [
            "Let's end the guessing — all of it.",
            "All in. Simplest decision left.",
            "Time to find out where we stand.",
        ],
        "Shark": [
            "All in. Your money was already mine.",
            "Everything. Come pay to see it.",
            "The door is that way — all in.",
        ],
        "Fish": [
            "ALL IN!! Every chip!! What could go wrong?",
            "Pushing everything! This is fine!",
            "All of it! I saw it in a movie once!",
        ],
    },
    "win": {
        "Rock": [
            "As played.",
            "Patience pays the table.",
            "Nothing flashy. It just holds.",
        ],
        "Steady": [
            "That is how it is done.",
            "The hand held. So do I.",
            "Thank you for the business.",
        ],
        "Shark": [
            "Pleasure doing business.",
            "Chip tribute gratefully accepted.",
            "Another one for the vault.",
        ],
        "Fish": [
            "Wait — I won?? I WON!",
            "Beginner's luck! Again! Still!",
            "Whoops, all the chips!",
        ],
    },
    "blinds_up": {
        "Rock": ["The table tightens.", "Prices rise. Discipline holds."],
        "Steady": ["Blinds up. Adjust accordingly.", "Levels up — stay calm."],
        "Shark": ["Prices just went up.", "The water rises. Swim or fold."],
        "Fish": ["More chips per hand?? I have fewer chips already!"],
    },
}

# bark chance per qualifying event, and the per-bot quiet period in hands
BARK_CHANCE = 0.4
COOLDOWN_HANDS = 2
# win events must drag at least this many big blinds to be worth a quip
WIN_BB_THRESHOLD = 4


class BarkDirector:
    """Turns notable engine events into at most a few chat lines."""

    def __init__(self, enabled: bool = True, rng: random.Random | None = None):
        self.enabled = enabled
        self.rng = rng or random.Random()
        self._last_bark_hand: dict[str, int] = {}   # player id -> hand number
        self._fired: set[tuple[int, str, str]] = set()  # (hand, kind, pid)

    def poll(self, engine: GameEngine) -> list[tuple[str, str]]:
        """Returns (player_id, line) pairs for barks triggered by the events
        of the current hand. Call every frame / update tick."""
        if not self.enabled:
            return []
        out: list[tuple[str, str]] = []
        for event in engine.events[-8:]:
            key = (engine.hand_number, event.kind, event.player_id or "")
            if key in self._fired:
                continue
            line = self._maybe_bark(engine, event)
            if line is None:
                continue
            self._fired.add(key)
            self._last_bark_hand[event.player_id] = engine.hand_number
            out.append((event.player_id, line))
        # keep the dedupe set bounded to recent hands
        if len(self._fired) > 64:
            self._fired = {k for k in self._fired
                           if k[0] >= engine.hand_number - 1}
        return out

    def _maybe_bark(self, engine: GameEngine, event: Event) -> str | None:
        pid = event.player_id
        if not pid:
            return None
        player = next((p for p in engine.players if p.id == pid), None)
        if player is None or not player.is_bot:
            return None
        trigger = self._trigger(engine, event)
        if trigger is None:
            return None
        if engine.hand_number - self._last_bark_hand.get(pid, -99) \
                < COOLDOWN_HANDS:
            return None
        if self.rng.random() > BARK_CHANCE:
            return None
        pool = LINES[trigger].get(player.style) or LINES[trigger]["Steady"]
        return self.rng.choice(pool)

    @staticmethod
    def _trigger(engine: GameEngine, event: Event) -> str | None:
        if event.kind == "all_in":
            return "all_in"
        if event.kind == "win" and event.text != "uncalled bet returned" \
                and event.amount >= WIN_BB_THRESHOLD * engine.big_blind:
            return "win"
        if event.kind == "blinds_up":
            return "blinds_up"
        return None
