"""Connection abstraction: identical interface for local play and LAN play.

- LocalConnection wraps an engine directly and drives bots itself.
- NetworkClient (net.client) speaks TCP to a PokerServer and exposes the
  same interface, so the GameScreen never knows which one it uses.
"""
from __future__ import annotations

import random
from typing import Optional

from . import MODES
from .base import GameEngine, Phase
from .barks import BarkDirector
from .bot import bot_name, make_brain
from .players import Action, ActionKind, Player
from .snapshot import snapshot

CHAT_TAIL = 8          # chat lines embedded in each snapshot
CHAT_MAX_LEN = 140


class Connection:
    def state(self) -> dict: ...
    def send(self, kind: str, amount: int = 0, keep: tuple[int, ...] = (),
             text: str | None = None) -> None: ...
    def update(self, dt: float) -> None: ...
    def close(self) -> None: ...
    def start_next_hand(self) -> None: ...


class LocalConnection(Connection):
    """Single-machine play: the local player plus bots, driven directly.

    With auto_human=True the "human" seat is also driven by a bot brain —
    used by demo mode and the QA harness.
    """

    BOT_THINK = 0.7        # seconds between bot actions in real play
    AUTO_NEW_HAND = 2.2    # pause between hands in demo/autoplay mode

    def __init__(self, mode_key: str, human_name: str = "You",
                 num_players: int = 4, blinds: tuple[int, int] = (10, 20),
                 start_stack: int = 1000, seed=None, auto_human: bool = False,
                 difficulty: str = "normal",
                 blind_schedule: list | None = None,
                 hands_per_level: int = 8, barks: bool = True):
        rng = random.Random(seed)
        self.auto_human = auto_human
        self.human_name = human_name
        players = [Player(id="you", name=human_name, stack=start_stack, seat=0)]
        for i in range(num_players - 1):
            players.append(Player(
                id=f"bot{i+1}", name=bot_name(i),
                stack=start_stack, is_bot=True,
            ))
        engine_cls = MODES[mode_key]
        self.engine = engine_cls(players, blinds=blinds, seed=seed,
                                 blind_schedule=blind_schedule,
                                 hands_per_level=hands_per_level)
        self.brains = {}
        for p in players:
            if p.is_bot or auto_human:
                brain = make_brain(difficulty, rng)
                if p.is_bot:
                    p.style = brain.style
                self.brains[p.id] = brain
        # table chat: the human's lines plus throttled bot barks (demo/QA
        # autoplay stays silent — it is a show, not a conversation)
        self.chat: list[str] = []
        self._barks = BarkDirector(enabled=barks and not auto_human, rng=rng)
        self.engine.start_hand()
        self._bot_think_timer = 0.0
        self._auto_new_hand_timer = 0.0

    def _add_chat(self, name: str, text: str) -> None:
        text = text.strip()[:CHAT_MAX_LEN]
        if not text:
            return
        self.chat.append(f"{name}: {text}")
        del self.chat[:-50]

    def _bot_context(self, engine) -> tuple[int, int]:
        """(pot, live opponents) for the acting bot's decision."""
        pot = engine.total_pot()
        opponents = sum(1 for p in engine.players if p.in_hand) - 1
        return pot, max(0, opponents)

    def state(self) -> dict:
        snap = snapshot(self.engine, "you")
        snap["chat"] = self.chat[-CHAT_TAIL:]
        return snap

    def send(self, kind: str, amount: int = 0, keep: tuple[int, ...] = (),
             text: str | None = None) -> None:
        engine = self.engine
        if kind == "chat":
            self._add_chat(self.human_name, text or "")
            return
        if kind == "discard":
            if engine.phase == Phase.DISCARD:
                engine.discard(tuple(keep))
            return
        if kind == "new_hand":
            self.start_next_hand()
            return
        engine.act(ActionKind(kind), amount)

    def start_next_hand(self) -> None:
        if self.engine.phase == Phase.HAND_OVER and not self.engine.tournament_over:
            self.engine.start_hand()

    def update(self, dt: float) -> None:
        """Advance bot thinking with a small delay so humans can follow."""
        engine = self.engine
        for pid, line in self._barks.poll(engine):
            name = next((p.name for p in engine.players if p.id == pid), pid)
            self._add_chat(name, line)
        if engine.phase == Phase.HAND_OVER:
            if self.auto_human and not engine.tournament_over:
                self._auto_new_hand_timer += dt
                if self._auto_new_hand_timer >= self.AUTO_NEW_HAND:
                    self._auto_new_hand_timer = 0.0
                    self.start_next_hand()
            return
        if engine.phase not in (Phase.BETTING, Phase.DISCARD):
            return
        actor = engine.players[engine.actor] if engine.actor is not None and engine.actor >= 0 else None
        if actor is None:
            return
        human_actor = not actor.is_bot
        if human_actor and not self.auto_human:
            return
        self._bot_think_timer += dt
        if self._bot_think_timer < self.BOT_THINK:
            return
        self._bot_think_timer = 0.0
        if engine.phase == Phase.DISCARD:
            engine.discard(self.brains[actor.id].decide_discard(actor))
            return
        legal = engine.legal_actions(actor)
        pot, opponents = self._bot_context(engine)
        action = self.brains[actor.id].decide(actor, legal, engine.board,
                                              engine.mode_key, engine.hand_number,
                                              pot=pot, opponents=opponents)
        try:
            engine._act(action)
        except Exception:
            # Never let a bot crash the game: fall back to a legal action.
            if legal.can_check:
                engine._act(Action(ActionKind.CHECK))
            elif legal.can_call:
                engine._act(Action(ActionKind.CALL))
            else:
                engine._act(Action(ActionKind.FOLD))

    def close(self) -> None:
        pass
