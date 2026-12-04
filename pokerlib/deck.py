"""Deck with shuffled dealing. Supports seeded RNG for reproducible games."""
from __future__ import annotations

import random

from .cards import Card, make_deck


class Deck:
    def __init__(self, seed=None):
        self._rng = random.Random(seed)
        self.reset()

    def reset(self) -> None:
        self._cards: list[Card] = make_deck()
        self._rng.shuffle(self._cards)

    def deal(self, count: int = 1) -> list[Card]:
        if count < 0:
            raise ValueError("count must be non-negative")
        if count > len(self._cards):
            raise ValueError(f"cannot deal {count} cards, only {len(self._cards)} left")
        if count == 0:
            return []
        dealt = self._cards[-count:]
        del self._cards[-count:]
        return dealt

    def burn(self) -> None:
        self.deal(1)

    def recycle(self, exclude) -> None:
        """Rebuild the deck from every card not in `exclude` and reshuffle.
        Used by draw games when the stub runs out."""
        from .cards import make_deck
        excluded = set(exclude)
        self._cards = [c for c in make_deck() if c not in excluded]
        self._rng.shuffle(self._cards)

    def remaining(self) -> int:
        return len(self._cards)

    def __len__(self) -> int:
        return len(self._cards)


def deal_to(players: int, deck: Deck, cards_each: int) -> list[list[Card]]:
    """Deal hole cards round-robin, the way a real dealer does."""
    hands: list[list[Card]] = [[] for _ in range(players)]
    for _ in range(cards_each):
        for hand in hands:
            hand.extend(deck.deal(1))
    return hands

