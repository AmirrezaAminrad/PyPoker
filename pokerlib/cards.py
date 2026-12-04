"""Card primitives: Suit, Rank, Card. Zero dependencies, immutable values."""
from __future__ import annotations

import enum
from functools import total_ordering


class ParseError(ValueError):
    pass


@enum.unique
class Suit(enum.IntEnum):
    CLUBS = 0
    DIAMONDS = 1
    HEARTS = 2
    SPADES = 3

    @property
    def symbol(self) -> str:
        return ("♣", "♦", "♥", "♠")[self.value]

    @property
    def is_red(self) -> bool:
        return self in (Suit.DIAMONDS, Suit.HEARTS)

    def __str__(self) -> str:
        return self.symbol

    @classmethod
    def parse(cls, text: str) -> "Suit":
        try:
            return _SUIT_FROM_CHAR[text.strip().lower()]
        except KeyError:
            raise ParseError(f"unknown suit {text!r}") from None


_SUIT_FROM_CHAR = {
    "c": Suit.CLUBS, "♣": Suit.CLUBS,
    "d": Suit.DIAMONDS, "♦": Suit.DIAMONDS,
    "h": Suit.HEARTS, "♥": Suit.HEARTS,
    "s": Suit.SPADES, "♠": Suit.SPADES,
}


@enum.unique
class Rank(enum.IntEnum):
    TWO = 2
    THREE = 3
    FOUR = 4
    FIVE = 5
    SIX = 6
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13
    ACE = 14

    @property
    def symbol(self) -> str:
        return _RANK_SYMBOLS[self]

    @property
    def short(self) -> str:
        """Single-char symbol; 10 compresses to 'T'."""
        return _RANK_SHORT[self]

    def __str__(self) -> str:
        return self.symbol

    @classmethod
    def parse(cls, text: str) -> "Rank":
        t = text.strip().lower()
        if t.isdigit():
            v = int(t)
            if cls.TWO <= v <= cls.ACE:
                return cls(v)
            raise ParseError(f"rank out of range: {text!r}")
        try:
            return _RANK_FROM_CHAR[t]
        except KeyError:
            raise ParseError(f"unknown rank {text!r}") from None


_RANK_SYMBOLS = {
    Rank.TWO: "2", Rank.THREE: "3", Rank.FOUR: "4", Rank.FIVE: "5",
    Rank.SIX: "6", Rank.SEVEN: "7", Rank.EIGHT: "8", Rank.NINE: "9",
    Rank.TEN: "10", Rank.JACK: "J", Rank.QUEEN: "Q", Rank.KING: "K",
    Rank.ACE: "A",
}

_RANK_FROM_CHAR = {
    "t": Rank.TEN, "j": Rank.JACK, "q": Rank.QUEEN,
    "k": Rank.KING, "a": Rank.ACE,
}

_RANK_SHORT = {r: _RANK_SYMBOLS[r][0] if r != Rank.TEN else "T" for r in Rank}


@total_ordering
class Card:
    """A single playing card. Immutable and hashable; orderable by rank then suit."""

    __slots__ = ("rank", "suit")

    def __init__(self, rank: Rank, suit: Suit):
        if not isinstance(rank, Rank) or not isinstance(suit, Suit):
            raise TypeError("Card expects Rank and Suit")
        self.rank = rank
        self.suit = suit

    @classmethod
    def parse(cls, text: str) -> "Card":
        """Parse from a 2-char string like 'As', 'Th', '2c'."""
        t = text.strip()
        if len(t) == 2:
            try:
                return cls(Rank.parse(t[0]), Suit.parse(t[1]))
            except ParseError:
                pass
        raise ParseError(f"invalid card {text!r} (expected e.g. 'As', 'Th')")

    @property
    def code(self) -> str:
        """Two-char canonical code, e.g. 'As'. Round-trips with parse()."""
        return f"{self.rank.short}{self.suit.symbol}"

    def __str__(self) -> str:
        return self.code

    def __repr__(self) -> str:
        return f"Card({self.code!r})"

    def __eq__(self, other) -> bool:
        if not isinstance(other, Card):
            return NotImplemented
        return self.rank == other.rank and self.suit == other.suit

    def __lt__(self, other) -> bool:
        if not isinstance(other, Card):
            return NotImplemented
        return (self.rank, self.suit) < (other.rank, other.suit)

    def __hash__(self) -> int:
        return hash((self.rank, self.suit))


def make_deck() -> list[Card]:
    """Full 52-card deck, ordered."""
    return [Card(rank, suit) for suit in Suit for rank in Rank]
