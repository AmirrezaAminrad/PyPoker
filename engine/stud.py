"""5-Card Stud (showdown-only mode): ante, deal 5 cards each, no betting —
quick hand comparison.

This mode intentionally skips betting: everyone antes (the big blind unless an
explicit ante is set), the best hand takes the pot. It is meant for fast play
and as the simplest entry point.
"""
from __future__ import annotations

from .base import GameEngine, Phase, EngineError
from pokerlib import evaluate


class StudShowdownEngine(GameEngine):
    mode_name = "5-Card Stud"
    mode_key = "stud"
    uses_board = False

    def _first_street(self) -> str:
        return "showdown"

    def _deal_hole_cards(self) -> None:
        for p in self._active_players():
            p.hole = self.deck.deal(5)
        self._emit("deal", text="hole cards")

    def act(self, action: ActionKind, amount: int = 0) -> list:
        raise EngineError("showdown mode has no betting")

    def current_ante(self) -> int:
        # tracks the big blind so rising blinds raise the ante too
        return self.ante or self.big_blind

    def _post_blinds_and_antes(self) -> None:
        # No blinds in showdown mode; antes only.
        ante = self.current_ante()
        for i, p in enumerate(self.players):
            if p.stack > 0:
                self._commit(i, min(ante, p.stack))

    def extra_snapshot(self, viewer_id) -> dict:
        return {"ante": self.current_ante()}

    def start_hand(self) -> None:
        super().start_hand()
        if self.phase == Phase.BETTING:
            self._run_showdown()

    def _next_street(self) -> None:
        self._run_showdown()

    def _run_showdown(self) -> None:
        # no betting round ends here to sweep the antes into the pot (they
        # stay counted in total_committed), so clear them off the seats
        for p in self.players:
            p.street_bet = 0
        self._score_showdown(lambda p: evaluate(p.hole))
