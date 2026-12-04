"""Texas Hold'em: 2 hole cards, 5 community cards, 4 betting streets."""
from __future__ import annotations

from .base import GameEngine, Phase, EngineError
from .players import Action, ActionKind
from pokerlib import evaluate


class HoldemEngine(GameEngine):
    mode_name = "Texas Hold'em"
    mode_key = "holdem"
    uses_board = True

    _STREETS = ("preflop", "flop", "turn", "river")

    def _first_street(self) -> str:
        return "preflop"

    def _deal_hole_cards(self) -> None:
        for p in self._active_players():
            p.hole = self.deck.deal(2)
        self._emit("deal", text="hole cards")

    def _deal_street_cards(self) -> None:
        """Deal the community cards for the current street (burn first)."""
        self.deck.burn()
        count = 3 if self.street == "flop" else 1
        self.board.extend(self.deck.deal(count))

    def _next_street(self) -> None:
        idx = self._STREETS.index(self.street)
        if idx == 3:
            self._run_showdown()
            return
        self.street = self._STREETS[idx + 1]
        self._deal_street_cards()
        self._emit("deal", text=self.street, data={"board": [c.code for c in self.board]})
        # First active player left of button acts first.
        self.actor = self._next_from(self.button, lambda p: p.can_act)
        if self.actor is None:
            # All remaining players all-in: run out the board.
            self._run_out()
        # If only one player can act and nobody needs to, betting completes
        # naturally via their check.

    def _run_out(self) -> None:
        """Everyone all-in: reveal and deal remaining streets, then showdown."""
        self.showdown_reveal_all()
        while self.street != "river":
            self.street = self._STREETS[self._STREETS.index(self.street) + 1]
            self._deal_street_cards()
            self._emit("deal", text=self.street, data={"board": [c.code for c in self.board]})
        self._run_showdown()

    def act(self, action: ActionKind, amount: int = 0) -> list:
        """Convenience wrapper around _act."""
        return self._act(Action(action, amount))

    def _run_showdown(self) -> None:
        self._score_showdown(lambda p: evaluate(p.hole + self.board))
