"""Mau-Mau: shedding game on a 32-card deck (7..A), no chips or betting.

Play a card matching the top card's suit or rank. 7: next player draws 2
(stackable); 8: next player is skipped; Jack: wild, the player names a suit
(and may not be the winning card). Can't play: draw one and play it if you
can, otherwise pass. First empty hand wins.

Reuses Phase.BETTING as "playing" so every connection that drives bots in
that phase works unchanged; actions are Action(PLAY, idx + 100*(suit+1)) and
Action(DRAW). CHECK/CALL/FOLD are accepted as "draw, else pass" so the generic
bot-failure fallbacks stay harmless.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from pokerlib import Card, Rank, Suit
from pokerlib.cards import make_deck

from .base import EngineError, GameEngine, Phase
from .players import Action, ActionKind, LegalActions, Player, SeatStatus

HAND_SIZE = 5
STOCK_RESERVE = 4      # cards kept out of the deal: the starter plus a small stock
SEVEN, EIGHT, JACK = Rank.SEVEN, Rank.EIGHT, Rank.JACK


@dataclass(frozen=True)
class MauLegal(LegalActions):
    playable: tuple = ()     # hand indices that may be played
    pending: int = 0         # cards the actor must draw unless a 7 is played
    suit: int = 0            # suit currently in force
    top: str = ""            # code of the top discard
    can_draw: bool = False
    can_pass: bool = False


class MauMauEngine(GameEngine):
    mode_name = "Mau-Mau"
    mode_key = "maumau"
    uses_board = True

    def __init__(self, players: list[Player], *, seed=None, **kw):
        super().__init__(players, seed=seed, **kw)
        self._rng = random.Random(seed)
        self.stock: list[Card] = []
        self.suit = Suit.CLUBS
        self.pending = 0
        self.drawn = False

    # ---------- queries ----------

    @property
    def top(self) -> Card:
        return self.board[-1]

    def _playable(self, player: Player, card: Card) -> bool:
        if self.pending:
            return card.rank == SEVEN
        if card.rank == JACK:
            return len(player.hole) > 1
        return card.suit == self.suit or card.rank == self.top.rank

    def legal_actions(self, player: Player | None = None) -> MauLegal:
        player = player or self.players[self.actor]
        playable = tuple(i for i, c in enumerate(player.hole)
                         if self._playable(player, c))
        return MauLegal(
            to_call=0, can_check=False, can_call=False, can_raise=False,
            min_raise_to=0, max_raise_to=0, playable=playable,
            pending=self.pending, suit=int(self.suit), top=self.top.code,
            can_draw=not self.drawn, can_pass=self.drawn)

    def total_pot(self) -> int:
        return 0

    # ---------- lifecycle ----------

    def start_hand(self) -> None:
        if self.phase not in (Phase.IDLE, Phase.HAND_OVER):
            raise EngineError("hand already in progress")
        self.hand_number += 1
        self.results, self.events = [], []
        self.player_hand_labels, self.player_best_five = {}, {}
        self.street = "play"
        self.stock = [c for c in make_deck() if c.rank >= SEVEN]
        self._rng.shuffle(self.stock)
        # 32 cards: big tables get smaller hands so a starter and a stock remain
        hand_size = min(HAND_SIZE, (len(self.stock) - STOCK_RESERVE) // len(self.players))
        for p in self.players:
            p.reset_for_hand()
            p.hole = [self.stock.pop() for _ in range(hand_size)]
        # a special starter would apply to nobody; bury it and take the next
        # (if only specials are left, the top card starts with no effect)
        i = next((i for i in range(len(self.stock) - 1, -1, -1)
                  if self.stock[i].rank not in (SEVEN, EIGHT, JACK)),
                 len(self.stock) - 1)
        self.board = [self.stock.pop(i)]
        self.suit, self.pending, self.drawn = self.top.suit, 0, False
        self.button = (self.button + 1) % len(self.players)
        self.actor = (self.button + 1) % len(self.players)
        self.phase = Phase.BETTING
        self._emit("hand_start", amount=self.hand_number)
        self._emit("deal", text="hole cards")

    # ---------- actions ----------

    def act(self, kind: ActionKind, amount: int = 0) -> list:
        if self.phase != Phase.BETTING:
            raise EngineError("not playing")
        self._act(Action(kind, amount))
        return self.events

    def _act(self, action: Action) -> None:
        if self.phase != Phase.BETTING or self.actor is None:
            raise EngineError("not playing")
        p = self.players[self.actor]
        if action.kind == ActionKind.PLAY:
            self._play(p, action.amount)
        elif action.kind in (ActionKind.CHECK, ActionKind.CALL, ActionKind.FOLD,
                             ActionKind.DRAW):
            if self.drawn:
                self._pass(p)
            else:
                self._draw(p)
        else:
            raise EngineError(f"illegal action {action.kind.value}")

    def _refill(self) -> None:
        if not self.stock and len(self.board) > 1:
            top = self.board.pop()
            self.stock, self.board = self.board, [top]
            self._rng.shuffle(self.stock)

    def _take(self, p: Player, n: int) -> int:
        got = 0
        for _ in range(n):
            self._refill()
            if not self.stock:
                break
            p.hole.append(self.stock.pop())
            got += 1
        return got

    def _draw(self, p: Player) -> None:
        n = self.pending or 1
        got = self._take(p, n)
        p.last_action = Action(ActionKind.DRAW, got)
        self._emit("mm_draw", player_id=p.id, amount=got)
        if self.pending or not got or not self._playable(p, p.hole[-1]):
            self.pending = 0
            self._advance(1)
        else:
            self.drawn = True   # may play the drawn card, or pass

    def _pass(self, p: Player) -> None:
        p.last_action = Action(ActionKind.CHECK)
        self._emit("mm_pass", player_id=p.id)
        self._advance(1)

    def _play(self, p: Player, amount: int) -> None:
        idx, suit_code = amount % 100, amount // 100
        if not 0 <= idx < len(p.hole) or not self._playable(p, p.hole[idx]):
            raise EngineError("illegal card")
        card = p.hole.pop(idx)
        if card.rank == JACK:
            if not 1 <= suit_code <= 4:
                p.hole.insert(idx, card)
                raise EngineError("choose a suit")
            self.suit = Suit(suit_code - 1)
        else:
            self.suit = card.suit
        self.board.append(card)
        p.last_action = Action(ActionKind.PLAY, idx)
        self._emit("mm_play", player_id=p.id, text=card.code)
        if card.rank == JACK:
            self._emit("mm_suit", player_id=p.id, text=self.suit.symbol)
        if not p.hole:
            return self._win(p)
        skip = 1
        if card.rank == SEVEN:
            self.pending += 2
        elif card.rank == EIGHT:
            skip = 2
            self._emit("mm_skip", player_id=self._next_id(1))
        self._advance(skip)

    def _seat_after(self, i: int, steps: int) -> int:
        """Seat index `steps` turns after i; players who joined mid-hand
        (WAITING, no cards) are not in this hand and get no turn."""
        for _ in range(steps):
            i = (i + 1) % len(self.players)
            while self.players[i].status == SeatStatus.WAITING:
                i = (i + 1) % len(self.players)
        return i

    def _next_id(self, steps: int) -> str:
        return self.players[self._seat_after(self.actor, steps)].id

    def _advance(self, steps: int) -> None:
        self.drawn = False
        self.actor = self._seat_after(self.actor, steps)

    def _win(self, p: Player) -> None:
        self._emit("mm_win", player_id=p.id)
        for q in self.players:
            q.revealed = True      # show what everyone was left holding
        self.results = [{"player_id": p.id, "amount": 0, "hand": "Emptied their hand",
                         "split": False, "pots": [], "best_five": []}]
        self.phase = Phase.HAND_OVER
        self.actor = None

    # ---------- snapshot hook ----------

    def extra_snapshot(self, viewer_id) -> dict:
        legal = None
        viewer = next((p for p in self.players if p.id == viewer_id), None)
        if (viewer and self.phase == Phase.BETTING and self.actor is not None
                and self.players[self.actor] is viewer):
            l = self.legal_actions(viewer)
            legal = {"playable": list(l.playable), "can_draw": l.can_draw,
                     "can_pass": l.can_pass}
        return {"legal": None, "blinds": None, "mau": {"suit": int(self.suit), "pending": self.pending,
                        "stock": len(self.stock), "legal": legal},
                "board": [c.code for c in self.board[-1:]]}
