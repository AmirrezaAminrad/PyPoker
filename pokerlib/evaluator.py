"""Hand evaluator for 5, 6, and 7 card hands.

evaluate() returns a HandResult whose .score is a single integer: bigger wins.
Category occupies the top nibble, then the tie-breaking ranks in order,
so plain integer comparison implements full poker ordering.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Sequence

from .cards import Card, Rank, Suit

_CATEGORY_NAMES = (
    "High Card", "Pair", "Two Pair", "Three of a Kind",
    "Straight", "Flush", "Full House", "Four of a Kind", "Straight Flush",
)

_RANK_WORDS = {
    2: "Twos", 3: "Threes", 4: "Fours", 5: "Fives", 6: "Sixes", 7: "Sevens",
    8: "Eights", 9: "Nines", 10: "Tens", 11: "Jacks", 12: "Queens",
    13: "Kings", 14: "Aces",
}
_SINGULAR = {
    2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven",
    8: "Eight", 9: "Nine", 10: "Ten", 11: "Jack", 12: "Queen", 13: "King",
    14: "Ace",
}

# Hand category, high bits of the score.
HIGH_CARD, PAIR, TWO_PAIR, TRIPS, STRAIGHT, FLUSH, FULL_HOUSE, QUADS, STRAIGHT_FLUSH = range(9)


@dataclass(frozen=True)
class HandResult:
    score: int
    category: int
    tiebreak: tuple[int, ...]          # ranks that break ties, high first
    cards: tuple[Card, ...]            # the 5 cards making the hand

    @property
    def category_name(self) -> str:
        return _CATEGORY_NAMES[self.category]

    @property
    def full_name(self) -> str:
        """Human-readable name incl. key ranks, e.g. 'Two Pair, Kings & Nines'."""
        tb = self.tiebreak
        c = self.category
        if c == HIGH_CARD:
            return f"High Card {_SINGULAR[tb[0]]}"
        if c == PAIR:
            return f"Pair of {_RANK_WORDS[tb[0]]}"
        if c == TWO_PAIR:
            return f"Two Pair, {_RANK_WORDS[tb[0]]} & {_RANK_WORDS[tb[1]]}"
        if c == TRIPS:
            return f"Three {_RANK_WORDS[tb[0]]}"
        if c == STRAIGHT:
            return f"Straight to {_SINGULAR[tb[0]]}"
        if c == FLUSH:
            return f"Flush, {_RANK_WORDS[tb[0]]} high"
        if c == FULL_HOUSE:
            return f"Full House, {_RANK_WORDS[tb[0]]} over {_RANK_WORDS[tb[1]]}"
        if c == QUADS:
            return f"Four {_RANK_WORDS[tb[0]]}"
        return f"Straight Flush to {_SINGULAR[tb[0]]}"


def hand_name(cards: Sequence[Card]) -> str:
    return evaluate(cards).category_name


def _straight_high(ranks: set[int]) -> int | None:
    """Return top rank of best straight in a rank set, or None. Ace plays low."""
    if Rank.ACE in ranks:
        ranks = ranks | {1}
    high = None
    run = 0
    for v in range(1, 15):
        if v in ranks:
            run += 1
            if run >= 5:
                high = v
        else:
            run = 0
    return high


def _pack(category: int, tiebreak: Sequence[int]) -> int:
    """Fixed-width packing: 4-bit category, then 5 four-bit ranks padded with zeros.
    All scores are comparable as plain integers because they share the same width."""
    padded = list(tiebreak)[:5] + [0] * (5 - len(tiebreak))
    score = category
    for value in padded:
        score = (score << 4) | value
    return score


def evaluate(cards: Sequence[Card]) -> HandResult:
    """Evaluate the best 5-card hand from 5-7 cards."""
    n = len(cards)
    if not 5 <= n <= 7:
        raise ValueError(f"evaluate expects 5-7 cards, got {n}")
    if len(set(cards)) != n:
        raise ValueError("duplicate cards in evaluation")
    return _best_of(list(cards))


def _best_of(cards: list[Card]) -> HandResult:
    n = len(cards)
    if n > 5:
        best = None
        for combo in itertools.combinations(cards, 5):
            r = _eval_five(list(combo))
            if best is None or r.score > best.score:
                best = r
        return best
    return _eval_five(cards)


def _eval_five(cards: list[Card]) -> HandResult:
    ranks = sorted((c.rank for c in cards), reverse=True)
    counts: dict[int, int] = {}
    for r in ranks:
        counts[r] = counts.get(r, 0) + 1
    by_count = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    is_flush = len({c.suit for c in cards}) == 1
    s_high = _straight_high({r for r in ranks})

    if is_flush and s_high is not None:
        return HandResult(_pack(STRAIGHT_FLUSH, [s_high]), STRAIGHT_FLUSH, (s_high,), tuple(cards))
    if by_count[0][1] == 4:
        quad, kicker = by_count[0][0], by_count[1][0]
        return HandResult(_pack(QUADS, [quad, kicker]), QUADS, (quad, kicker), tuple(cards))
    if by_count[0][1] == 3 and by_count[1][1] == 2:
        trips, pair = by_count[0][0], by_count[1][0]
        return HandResult(_pack(FULL_HOUSE, [trips, pair]), FULL_HOUSE, (trips, pair), tuple(cards))
    if is_flush:
        return HandResult(_pack(FLUSH, ranks), FLUSH, tuple(ranks), tuple(cards))
    if s_high is not None:
        return HandResult(_pack(STRAIGHT, [s_high]), STRAIGHT, (s_high,), tuple(cards))
    if by_count[0][1] == 3:
        trips = by_count[0][0]
        kickers = [r for r in ranks if r != trips]
        return HandResult(_pack(TRIPS, [trips, *kickers]), TRIPS, (trips, *kickers), tuple(cards))
    if by_count[0][1] == 2 and by_count[1][1] == 2:
        hi, lo = by_count[0][0], by_count[1][0]
        kicker = next(r for r in ranks if r != hi and r != lo)
        return HandResult(_pack(TWO_PAIR, [hi, lo, kicker]), TWO_PAIR, (hi, lo, kicker), tuple(cards))
    if by_count[0][1] == 2:
        pair = by_count[0][0]
        kickers = [r for r in ranks if r != pair]
        return HandResult(_pack(PAIR, [pair, *kickers]), PAIR, (pair, *kickers), tuple(cards))
    return HandResult(_pack(HIGH_CARD, ranks), HIGH_CARD, tuple(ranks), tuple(cards))


def evaluate_omaha(hole: Sequence[Card], board: Sequence[Card]) -> HandResult:
    """Omaha: exactly 2 of the 4 hole cards + exactly 3 board cards."""
    if len(hole) != 4:
        raise ValueError(f"Omaha hole must be 4 cards, got {len(hole)}")
    if not 3 <= len(board) <= 5:
        raise ValueError(f"Omaha board must be 3-5 cards, got {len(board)}")
    best = None
    for h in itertools.combinations(hole, 2):
        for b in itertools.combinations(board, 3):
            r = _eval_five(list(h) + list(b))
            if best is None or r.score > best.score:
                best = r
    return best
