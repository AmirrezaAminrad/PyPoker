"""Core game engine: a headless state machine driving one poker hand.

Subclasses define the street structure and showdown rules. The engine knows
nothing about GUI or networking; it consumes Action objects and emits
Event objects describing what happened, which UI/network layers translate.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from pokerlib import Card, Deck

from .players import Action, ActionKind, LegalActions, Player, SeatStatus
from .pots import Pot, build_pots


class Phase(Enum):
    IDLE = "idle"                # waiting for hand to start
    BETTING = "betting"
    DISCARD = "discard"          # Five-Card Draw exchange
    SHOWDOWN = "showdown"
    HAND_OVER = "hand_over"


@dataclass(frozen=True)
class Event:
    kind: str                    # "hand_start", "blinds", "deal", "action", "street", "showdown", "win", "bust"
    player_id: Optional[str] = None
    amount: int = 0
    text: str = ""
    data: dict = field(default_factory=dict)


class EngineError(Exception):
    pass


BLIND_LEVEL_MULTIPLIERS = (1, 2, 3, 5, 8, 12)


def make_blind_schedule(small: int, big: int, levels: int = 6) -> list[tuple[int, int]]:
    """Classic tournament progression from a starting blind pair."""
    return [(max(1, small * m), big * m)
            for m in BLIND_LEVEL_MULTIPLIERS[:max(1, levels)]]


class GameEngine:
    mode_name = "Poker"
    hole_cards = 2
    uses_board = False

    def __init__(self, players: list[Player], *, blinds: tuple[int, int] = (10, 20),
                 ante: int = 0, seed=None, log_events: bool = False,
                 blind_schedule: Optional[list[tuple[int, int]]] = None,
                 hands_per_level: int = 8):
        if len(players) < 2:
            raise EngineError("need at least 2 players")
        self.players = players
        for i, p in enumerate(players):
            p.seat = i
        self.small_blind, self.big_blind = blinds
        self.blind_schedule = [tuple(lvl) for lvl in blind_schedule] \
            if blind_schedule else []
        self.hands_per_level = max(1, int(hands_per_level))
        self.blinds_level = 0
        self.ante = ante
        self.deck = Deck(seed=seed)
        self.board: list[Card] = []
        self.phase = Phase.IDLE
        self.button = -1                      # index of dealer button (-1: before first hand)
        self.actor: Optional[int] = None      # index of player to act
        self.current_bet = 0
        self.min_raise = self.big_blind
        self.last_aggressor: Optional[int] = None
        self.street = ""
        self.events: list[Event] = []
        self.log_events = log_events
        self.hand_number = 0
        self.results: list[dict] = []
        self.player_hand_labels: dict[str, str] = {}   # player id -> hand name at showdown
        self.player_best_five: dict[str, list[str]] = {}   # player id -> winning 5 card codes
        self.tournament_over = False

    # ---------- helpers ----------

    def _emit(self, kind: str, **kw) -> None:
        event = Event(kind, **kw)
        self.events.append(event)
        if self.log_events:
            print(f"[{self.mode_name}] {event}")

    def _active_players(self) -> list[Player]:
        return [p for p in self.players if p.in_hand]

    def _next_from(self, start: int, predicate) -> Optional[int]:
        n = len(self.players)
        for offset in range(1, n + 1):
            idx = (start + offset) % n
            if predicate(self.players[idx]):
                return idx
        return None

    def legal_actions(self, player: Optional[Player] = None) -> LegalActions:
        player = player or self.players[self.actor]
        to_call = max(0, self.current_bet - player.street_bet)
        max_raise_to = player.street_bet + player.stack
        min_raise_to = max(self.current_bet + self.min_raise, self.current_bet)
        can_raise = player.stack > to_call  # can't raise if call would bust
        return LegalActions(
            to_call=to_call,
            can_check=to_call == 0,
            can_call=to_call > 0,
            can_raise=can_raise,
            min_raise_to=min(min_raise_to, max_raise_to),
            max_raise_to=max_raise_to,
        )

    # ---------- hand lifecycle ----------

    def start_hand(self) -> None:
        if self.phase not in (Phase.IDLE, Phase.HAND_OVER):
            raise EngineError("hand already in progress")
        self.hand_number += 1
        self.board = []
        self.results = []
        self.player_hand_labels = {}
        self.player_best_five = {}
        self.events = []   # per-hand log; the UI shows only the current hand
        self.current_bet = 0
        self.min_raise = self.big_blind
        self.last_aggressor = None
        self.street = self._first_street()
        self.deck.reset()
        for p in self.players:
            p.reset_for_hand()
        alive = [p for p in self.players if p.stack > 0]
        if len(alive) < 2:
            self.phase = Phase.HAND_OVER
            self.tournament_over = True
            self._emit("game_over", text="tournament over")
            return
        self._advance_button()
        self._emit("hand_start", amount=self.hand_number)
        self._apply_blind_schedule()
        self._preflop_first_actor = self.button  # subclass blind posting may shift this
        self._post_blinds_and_antes()
        self._deal_hole_cards()
        self.phase = Phase.BETTING
        self._open_betting_preflop()

    def _apply_blind_schedule(self) -> None:
        """Tournament mode: move up a blind level every `hands_per_level` hands.

        Runs right after the hand_start event so the log reads naturally; the
        new big blind also resets min_raise for the coming betting round."""
        if not self.blind_schedule:
            return
        level = min((self.hand_number - 1) // self.hands_per_level,
                    len(self.blind_schedule) - 1)
        if level <= self.blinds_level:
            return
        self.blinds_level = level
        self.small_blind, self.big_blind = self.blind_schedule[level]
        self.min_raise = self.big_blind
        self._emit("blinds_up", amount=self.big_blind,
                   text=f"Blinds up: {self.small_blind:,}/{self.big_blind:,}")

    def _advance_button(self) -> None:
        nxt = self._next_from(self.button, lambda p: p.stack > 0)
        if nxt is not None:
            self.button = nxt

    def _post_blinds_and_antes(self) -> None:
        alive = [i for i, p in enumerate(self.players) if p.stack > 0]
        if self.ante:
            for i in alive:
                self._commit(i, min(self.ante, self.players[i].stack))
        if len(alive) == 2:
            # Heads-up: the button posts the small blind.
            sb_i = self.button if self.button in alive else alive[0]
            bb_i = alive[0] if alive[1] == sb_i else alive[1]
        else:
            sb_i = self._next_from(self.button, lambda p: p.stack > 0)
            bb_i = self._next_from(sb_i, lambda p: p.stack > 0)
        self._commit(sb_i, min(self.small_blind, self.players[sb_i].stack))
        self._commit(bb_i, min(self.big_blind, self.players[bb_i].stack))
        self._emit("blinds", player_id=self.players[sb_i].id, amount=self.small_blind)
        self._emit("blinds", player_id=self.players[bb_i].id, amount=self.big_blind)
        self._preflop_first_actor = bb_i
    def _commit(self, player_idx: int, amount: int) -> None:
        p = self.players[player_idx]
        amount = min(amount, p.stack)
        p.stack -= amount
        p.street_bet += amount
        p.total_committed += amount
        if p.stack == 0 and p.in_hand:
            p.status = SeatStatus.ALL_IN
            self._emit("all_in", player_id=p.id, amount=p.total_committed)
        self.current_bet = max(self.current_bet, p.street_bet)

    # ---------- betting ----------

    def _open_betting_preflop(self) -> None:
        self.current_bet = max(p.street_bet for p in self.players)
        self.actor = self._first_to_act_preflop()
        self._emit("street", text=self.street)
        if self.actor < 0 or self._betting_round_complete():
            # Everyone went all-in posting blinds/antes: skip straight to
            # the run-out instead of stalling with no one to act.
            self._end_betting_round()

    def _first_to_act_preflop(self) -> int:
        # First ACTIVE player after the big blind.
        idx = self._next_from(self._preflop_first_actor, lambda p: p.can_act)
        return idx if idx is not None else -1

    def _act(self, action: Action) -> list[Event]:
        """Apply an action for the current actor; returns new events."""
        if self.phase != Phase.BETTING:
            raise EngineError(f"cannot act in phase {self.phase}")
        if self.actor is None or self.actor < 0:
            raise EngineError("no player to act")
        p = self.players[self.actor]
        legal = self.legal_actions(p)
        new_events_start = len(self.events)

        if action.kind == ActionKind.FOLD:
            p.status = SeatStatus.FOLDED
            p.last_action = action
        elif action.kind == ActionKind.CHECK:
            if not legal.can_check:
                raise EngineError("cannot check, must call or fold")
            p.last_action = action
        elif action.kind == ActionKind.CALL:
            if not legal.can_call:
                raise EngineError("nothing to call")
            self._commit(self.actor, legal.to_call)
            p.last_action = Action(ActionKind.CALL, legal.to_call)
        elif action.kind in (ActionKind.BET, ActionKind.RAISE, ActionKind.ALL_IN):
            raise_to = self._resolve_raise_to(action, legal)
            add = raise_to - p.street_bet
            if add <= 0:
                raise EngineError("raise too small")
            prev_bet = self.current_bet
            self._commit(self.actor, add)
            if p.status == SeatStatus.ALL_IN:
                p.last_action = Action(ActionKind.ALL_IN, raise_to)
            else:
                p.last_action = Action(ActionKind.RAISE, raise_to)
            # Re-opening the action: only counts as aggression if it's a real raise
            if raise_to > prev_bet:
                self.min_raise = max(self.min_raise, raise_to - prev_bet)
                self.current_bet = raise_to
                self.last_aggressor = self.actor
        else:
            raise EngineError(f"invalid action in betting phase: {action.kind}")

        self._emit("action", player_id=p.id, amount=p.last_action.amount if p.last_action else 0,
                   text=p.last_action.kind.value if p.last_action else "")

        if self._betting_round_complete():
            self._end_betting_round()
        else:
            self.actor = self._next_from(self.actor, lambda q: q.can_act)
            if self.actor is None:
                self._end_betting_round()
        return self.events[new_events_start:]

    def _resolve_raise_to(self, action: Action, legal: LegalActions) -> int:
        if action.kind == ActionKind.ALL_IN:
            return legal.max_raise_to
        raise_to = action.amount
        if raise_to > legal.max_raise_to:
            raise_to = legal.max_raise_to
        if raise_to < legal.min_raise_to and raise_to < legal.max_raise_to:
            raise EngineError(
                f"raise to {raise_to} below min {legal.min_raise_to}")
        return raise_to

    def _betting_round_complete(self) -> bool:
        in_hand = [p for p in self._active_players() if p.status == SeatStatus.ACTIVE]
        if len(self._active_players()) < 2:
            return True  # everyone else folded or all-in
        if not in_hand:
            return True
        if len(in_hand) == 1 and in_hand[0].street_bet >= self.current_bet:
            return True  # the rest are all-in: nobody is left to bet against
        # Everyone active has acted and matched the current bet.
        return all(
            p.street_bet == self.current_bet and p.last_action is not None
            for p in in_hand
        )

    def _end_betting_round(self) -> None:
        for p in self.players:
            p.street_bet = 0
            p.last_action = None  # fresh round: everyone must act again
        self.current_bet = 0
        self.min_raise = self.big_blind
        self.last_aggressor = None
        active = self._active_players()
        if len(active) == 1:
            self._award_uncontested(active[0])
            return
        if sum(p.can_act for p in active) < 2:
            # At most one player still has chips: no more betting possible.
            self._run_out()
            return
        self._next_street()

    def _run_out(self) -> None:
        """Everyone all-in. Board games override this to deal remaining streets."""
        self._next_street()

    def _award_uncontested(self, winner: Player) -> None:
        total = sum(p.total_committed for p in self.players)
        winner.stack += total
        self._emit("win", player_id=winner.id, amount=total, text="uncontested")
        self.results = [{"player_id": winner.id, "amount": total,
                         "hand": "", "split": False, "pots": [],
                         "best_five": []}]
        self.phase = Phase.HAND_OVER

    # ---------- streets / showdown (mode-specific) ----------

    def _first_street(self) -> str:
        raise NotImplementedError

    def _next_street(self) -> None:
        raise NotImplementedError

    def _run_showdown(self) -> None:
        raise NotImplementedError

    # ---------- showdown helpers ----------

    def _score_showdown(self, eval_hand) -> dict[str, int]:
        """Reveal, score every live hand, record labels, distribute the pots."""
        self.phase = Phase.SHOWDOWN
        self.showdown_reveal_all()
        self._emit("showdown", text="showdown")
        scores = {}
        self._hand_labels = {}
        self.player_hand_labels = {}
        self.player_best_five: dict[str, list[str]] = {}
        for p in self._active_players():
            result = eval_hand(p)
            scores[p.id] = result.score
            self._hand_labels[result.score] = result.full_name
            self.player_hand_labels[p.id] = result.full_name
            # the exact 5 cards that made the hand (HandResult.cards), for
            # the winner-seat emphasis at showdown
            self.player_best_five[p.id] = [c.code for c in result.cards]
        self._distribute(scores)
        return scores

    def _distribute(self, scores: dict[str, int]) -> None:
        pots, returned = build_pots(self.players)
        for pid, amount in returned.items():
            self._player(pid).stack += amount
            self._emit("win", player_id=pid, amount=amount, text="uncalled bet returned")
        for pot in pots:
            eligible = {pid: scores[pid] for pid in pot.eligible}
            best = max(eligible.values())
            winners = [pid for pid, s in eligible.items() if s == best]
            share = pot.amount // len(winners)
            remainder = pot.amount - share * len(winners)
            for i, pid in enumerate(winners):
                amount = share + (1 if i < remainder else 0)
                self._player(pid).stack += amount
                self._emit("win", player_id=pid, amount=amount)
                self.results.append({
                    "player_id": pid, "amount": amount,
                    "hand": self._result_name(scores[pid]),
                    "split": len(winners) > 1,
                    "best_five": self.player_best_five.get(pid, []),
                })
        self.phase = Phase.HAND_OVER

    def _player(self, pid: str) -> Player:
        return next(p for p in self.players if p.id == pid)

    def _result_name(self, score: int) -> str:
        return self._hand_labels.get(score, "hand")

    def showdown_reveal_all(self) -> None:
        for p in self._active_players():
            p.revealed = True

    def total_pot(self) -> int:
        return sum(p.total_committed for p in self.players)
