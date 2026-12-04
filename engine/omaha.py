"""Omaha: 4 hole cards, exactly 2 must be used with exactly 3 board cards."""
from __future__ import annotations

from .holdem import HoldemEngine
from .players import Action, ActionKind
from pokerlib import evaluate_omaha


class OmahaEngine(HoldemEngine):
    mode_name = "Omaha"
    mode_key = "omaha"

    def _deal_hole_cards(self) -> None:
        for p in self._active_players():
            p.hole = self.deck.deal(4)
        self._emit("deal", text="hole cards")

    def act(self, action: ActionKind, amount: int = 0) -> list:
        return self._act(Action(action, amount))

    def _run_showdown(self) -> None:
        self._score_showdown(lambda p: evaluate_omaha(p.hole, self.board))
