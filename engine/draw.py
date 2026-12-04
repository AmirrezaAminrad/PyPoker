"""Five-Card Draw: 5 hole cards, one betting round, draw phase, final betting."""
from __future__ import annotations

from .base import GameEngine, Phase, EngineError
from .players import Action, ActionKind, LegalActions
from pokerlib import evaluate


class FiveCardDrawEngine(GameEngine):
    mode_name = "Five-Card Draw"
    mode_key = "draw"
    uses_board = False

    _STREETS = ("preflop", "draw", "postdraw")

    def _first_street(self) -> str:
        return "preflop"

    def _deal_hole_cards(self) -> None:
        for p in self._active_players():
            p.hole = self.deck.deal(5)
        self._emit("deal", text="hole cards")

    def act(self, action: ActionKind, amount: int = 0) -> list:
        if action == ActionKind.DRAW:
            return self.stand_pat()
        return self._act(Action(action, amount))

    def stand_pat(self) -> list:
        """Keep the whole hand during the discard phase."""
        return self.discard(tuple(range(len(self.players[self.actor].hole))))

    def legal_actions(self, player=None) -> LegalActions:
        legal = super().legal_actions(player)
        if self.phase == Phase.DISCARD:
            return LegalActions(
                to_call=0, can_check=False, can_call=False, can_raise=False,
                min_raise_to=0, max_raise_to=0,
                can_discard=True, min_discards=0, max_discards=5,
            )
        return legal

    def discard(self, keep_indices: tuple[int, ...] = ()) -> list:
        """Exchange cards: keep the cards at keep_indices, replace the rest."""
        if self.phase != Phase.DISCARD:
            raise EngineError("not in discard phase")
        p = self.players[self.actor]
        keep_indices = tuple(sorted(set(keep_indices)))
        if any(i < 0 or i >= len(p.hole) for i in keep_indices):
            raise EngineError("keep index out of range")
        kept = [p.hole[i] for i in keep_indices]
        count = len(p.hole) - len(kept)
        if count > self.deck.remaining():
            self.deck.recycle(exclude=[c for pl in self.players for c in pl.hole])
        new_cards = self.deck.deal(count)
        p.hole = kept + new_cards
        p.has_drawn = True
        self._emit("draw", player_id=p.id, amount=count)
        self.actor = self._next_from(self.actor, self._still_to_draw)
        if self.actor is None:
            self._end_discard_phase()
        return []

    @staticmethod
    def _still_to_draw(p) -> bool:
        # all-in players draw too; they just can't bet any more
        return p.in_hand and not p.has_drawn

    def _end_discard_phase(self) -> None:
        for p in self.players:
            p.street_bet = 0
            p.last_action = None
        self.current_bet = 0
        self.min_raise = self.big_blind
        self.last_aggressor = None
        self.phase = Phase.BETTING
        self.street = "postdraw"
        self._emit("street", text=self.street)
        if sum(p.can_act for p in self.players) < 2:
            self.actor = None      # nobody left to bet against: straight to showdown
            self._run_showdown()
            return
        self.actor = self._next_from(self.button, lambda p: p.can_act)

    def _next_street(self) -> None:
        if self.street == "preflop":
            self.phase = Phase.DISCARD
            self.street = "draw"
            self.actor = self._next_from(self.button, self._still_to_draw)
            self._emit("street", text=self.street)
            if self.actor is None:
                self._end_discard_phase()
        else:
            self._run_showdown()

    def _run_showdown(self) -> None:
        self._score_showdown(lambda p: evaluate(p.hole))
