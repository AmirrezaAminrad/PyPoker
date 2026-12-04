"""Player state and action types. Pure data, no GUI/network dependencies."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from pokerlib import Card


class ActionKind(Enum):
    FOLD = "fold"
    CHECK = "check"
    CALL = "call"
    BET = "bet"
    RAISE = "raise"
    ALL_IN = "all_in"
    DRAW = "draw"          # Five-Card Draw discard phase
    SHOW = "show"
    MUCK = "muck"
    PLAY = "play"          # Mau-Mau: amount = hand index + 100 * (chosen suit + 1) for a Jack


@dataclass(frozen=True)
class Action:
    kind: ActionKind
    amount: int = 0                # chips for BET/RAISE (raise-to total, like online poker)
    discards: tuple[int, ...] = () # indices into hole cards for DRAW


class SeatStatus(Enum):
    EMPTY = "empty"
    WAITING = "waiting"      # sits out this hand
    ACTIVE = "active"
    FOLDED = "folded"
    ALL_IN = "all_in"
    OUT = "out"              # busted


@dataclass
class Player:
    id: str
    name: str
    stack: int = 1000
    is_bot: bool = False
    style: str = ""                # bot personality tag (Rock, Shark, ...)
    seat: int = 0
    hole: list[Card] = field(default_factory=list)
    street_bet: int = 0            # committed on current street
    total_committed: int = 0       # committed across the whole hand (for side pots)
    status: SeatStatus = SeatStatus.ACTIVE
    last_action: Optional[Action] = None
    revealed: bool = False         # showdown reveal
    has_drawn: bool = False        # completed the discard exchange

    @property
    def in_hand(self) -> bool:
        return self.status in (SeatStatus.ACTIVE, SeatStatus.ALL_IN)

    @property
    def can_act(self) -> bool:
        return self.status == SeatStatus.ACTIVE

    def reset_for_hand(self) -> None:
        self.hole = []
        self.street_bet = 0
        self.total_committed = 0
        self.last_action = None
        self.revealed = False
        self.has_drawn = False
        if self.stack <= 0:
            self.status = SeatStatus.OUT
        else:
            self.status = SeatStatus.ACTIVE


@dataclass(frozen=True)
class LegalActions:
    to_call: int
    can_check: bool
    can_call: bool
    can_raise: bool
    min_raise_to: int
    max_raise_to: int
    can_discard: bool = False
    min_discards: int = 0
    max_discards: int = 0
