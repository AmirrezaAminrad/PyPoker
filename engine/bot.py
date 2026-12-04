"""AI bots: hand-strength estimation + real pot odds, with occasional bluffs.

Bots have named personalities ("styles") that set their aggression / bluff /
looseness ranges, and a table-wide difficulty that scales those ranges.

decide() takes optional `pot` and `opponents` context; without them it falls
back to the stack-risk heuristic, so older callers keep working.
"""
from __future__ import annotations

import random
from collections import Counter

from pokerlib import Card, evaluate, evaluate_omaha

from .players import Action, ActionKind, LegalActions, Player

# Bot seats are named after the Casino Royale (2006) cast, in seat order.
BOT_NAMES = ("Le Chiffre", "Vesper", "Mathis", "Mr. White",
             "Felix", "Dimitrios", "Solange", "Valenka")


def bot_name(index: int) -> str:
    """Name for the bot in zero-based slot `index` (menu allows up to 8)."""
    return BOT_NAMES[index % len(BOT_NAMES)]

# style -> (aggression range, bluff range, looseness range)
# looseness widens the calling window: a loose bot chases more draws.
STYLE_PRESETS: dict[str, tuple[tuple[float, float], tuple[float, float],
                               tuple[float, float]]] = {
    "Rock":   ((0.15, 0.30), (0.00, 0.03), (0.00, 0.05)),
    "Steady": ((0.35, 0.55), (0.03, 0.08), (0.05, 0.15)),
    "Shark":  ((0.60, 0.85), (0.05, 0.12), (0.05, 0.15)),
    "Fish":   ((0.25, 0.45), (0.00, 0.05), (0.20, 0.35)),
}

# difficulty -> multipliers on (aggression, bluff, looseness)
DIFFICULTY_SCALE: dict[str, tuple[float, float, float]] = {
    "easy": (0.55, 0.30, 1.40),    # passive and transparent
    "normal": (1.0, 1.0, 1.0),
    "hard": (1.35, 1.90, 0.70),    # aggressive and tricky
}

DIFFICULTIES = tuple(DIFFICULTY_SCALE)


def make_brain(difficulty: str, rng: random.Random,
               style: str | None = None) -> "BotBrain":
    """Bot factory: pick (or take) a personality, scaled by table difficulty."""
    if style is None:
        style = rng.choice(sorted(STYLE_PRESETS))
    aggr_m, bluff_m, loose_m = DIFFICULTY_SCALE.get(
        difficulty, DIFFICULTY_SCALE["normal"])
    aggr, bluff, loose = STYLE_PRESETS.get(style, STYLE_PRESETS["Steady"])
    brain = BotBrain(style=style, seed=rng.randint(0, 10**9))
    brain.aggression = min(0.95, rng.uniform(*aggr) * aggr_m)
    brain.bluff = min(0.30, rng.uniform(*bluff) * bluff_m)
    brain.loose = min(0.45, rng.uniform(*loose) * loose_m)
    return brain


class BotBrain:
    def __init__(self, aggression: float | None = None,
                 bluff: float | None = None, loose: float | None = None,
                 style: str = "Steady", seed=None):
        self.rng = random.Random(seed)
        self.style = style if style in STYLE_PRESETS else "Steady"
        ranges = STYLE_PRESETS[self.style]
        self.aggression = self.rng.uniform(*ranges[0]) if aggression is None else aggression
        self.bluff = self.rng.uniform(*ranges[1]) if bluff is None else bluff
        self.loose = self.rng.uniform(*ranges[2]) if loose is None else loose

    def decide(self, player: Player, legal: LegalActions, board: list[Card],
               mode: str, hand_number: int, pot: int = 0,
               opponents: int = 0) -> Action:
        if mode == "maumau":
            return self._decide_maumau(player, legal)
        strength = self.hand_strength(player, board, mode)
        if opponents > 1:
            # every extra live opponent lowers the chance our hand is best
            strength = max(0.05, strength - 0.04 * (opponents - 1))

        # Preflop shove-call threshold etc.
        if strength >= 0.85 and legal.can_raise and self.rng.random() < self.aggression + 0.3:
            raise_to = min(legal.max_raise_to,
                           max(legal.min_raise_to, int(legal.to_call + self._pot_based_raise(legal))))
            return Action(ActionKind.RAISE, raise_to)

        if self.rng.random() < self.bluff and legal.can_raise:
            raise_to = min(legal.max_raise_to,
                           max(legal.min_raise_to, int(legal.to_call + self._pot_based_raise(legal))))
            return Action(ActionKind.RAISE, raise_to)

        pot_odds = self._pot_odds(legal, player, pot)
        if legal.can_check:
            if strength > 0.7 and legal.can_raise and self.rng.random() < self.aggression * 0.6:
                raise_to = min(legal.max_raise_to,
                               max(legal.min_raise_to, int(self._pot_based_raise(legal))))
                return Action(ActionKind.RAISE, raise_to)
            return Action(ActionKind.CHECK)

        # Facing a bet: call if strength justifies the pot odds.
        # Looser styles lower the bar and chase more.
        if strength >= pot_odds + 0.1 - self.loose * 0.35:
            if strength > 0.8 and legal.can_raise and self.rng.random() < self.aggression:
                raise_to = min(legal.max_raise_to,
                               max(legal.min_raise_to, int(legal.to_call + self._pot_based_raise(legal))))
                return Action(ActionKind.RAISE, raise_to)
            return Action(ActionKind.CALL)
        if legal.to_call <= self._small_relative(player):
            return Action(ActionKind.CALL)
        return Action(ActionKind.FOLD)

    def _decide_maumau(self, player: Player, legal) -> Action:
        """Shed specials only when useful, keep the suit we hold most of."""
        hole = player.hole
        if not legal.playable:
            return Action(ActionKind.DRAW if legal.can_draw else ActionKind.CHECK)
        suits = [int(c.suit) for c in hole]
        # prefer plain cards of our strongest suit; jacks and 7s/8s last
        idx = min(legal.playable, key=lambda i: (
            hole[i].rank in (7, 8, 11), -suits.count(int(hole[i].suit))))
        card = hole[idx]
        if card.rank == 11:
            rest = [s for i, s in enumerate(suits) if i != idx]
            best = max(range(4), key=lambda s: rest.count(s))
            return Action(ActionKind.PLAY, idx + 100 * (best + 1))
        return Action(ActionKind.PLAY, idx)

    def decide_discard(self, player: Player) -> tuple[int, ...]:
        """Five-card draw: which hole indices to KEEP (empty = stand pat).

        Standard exchange strategy: pat hands stay, two pair draws one, trips
        draw two, a pair draws three, made flush/straight draws stand, and
        four-to-a-flush / open-ended straight draws are kept before junk.
        """
        hole = player.hole
        if len(hole) != 5:
            return ()
        try:
            result = evaluate(hole)
        except Exception:
            return ()
        if result.category >= 4:            # straight or better: stand pat
            return ()

        keep: set[int] = set()
        counts = Counter(c.rank for c in hole)
        if any(n >= 2 for n in counts.values()):
            keep.update(i for i, c in enumerate(hole) if counts[c.rank] >= 2)
            return tuple(sorted(keep))

        by_suit: dict = {}
        for i, c in enumerate(hole):
            by_suit.setdefault(c.suit, []).append(i)
        for idxs in by_suit.values():
            if len(idxs) == 4:              # four to a flush
                return tuple(sorted(idxs))

        uniq = sorted(set(c.rank for c in hole))
        for i in range(len(uniq) - 3):
            if uniq[i + 3] - uniq[i] == 3:  # open-ended straight draw
                span = set(uniq[i:i + 4])
                return tuple(sorted(j for j, c in enumerate(hole)
                                    if c.rank in span))

        top2 = sorted(range(5), key=lambda i: -hole[i].rank)[:2]
        return tuple(sorted(top2))

    def _small_relative(self, player: Player) -> int:
        return max(20, int(player.stack * 0.04))

    def _pot_based_raise(self, legal: LegalActions) -> int:
        return max(legal.min_raise_to, 3 * legal.to_call + 20)

    def _pot_odds(self, legal: LegalActions, player: Player,
                  pot: int = 0) -> float:
        to_call = legal.to_call
        if to_call <= 0:
            return 0.0
        if pot > 0:
            # real pot odds: price of calling vs. what's already in there
            return min(0.95, max(0.05, to_call / (pot + to_call)))
        # no pot context: fall back to the stack-risk heuristic
        if player.stack <= 0:
            return 1.0
        risk = to_call / max(1, player.stack)
        return min(0.95, 0.25 + risk * 1.5)

    def hand_strength(self, player: Player, board: list[Card], mode: str) -> float:
        """0..1 heuristic strength of the current hand."""
        hole = player.hole
        if mode == "omaha":
            if board:
                result = evaluate_omaha(hole, board)
                category, top = result.category, result.tiebreak[0]
            else:
                ranks = sorted((c.rank for c in hole), reverse=True)
                category, top = 0, ranks[0]
        elif board:
            result = evaluate(hole + board)
            category, top = result.category, result.tiebreak[0]
        else:
            result = evaluate(hole[:min(5, len(hole))]) if len(hole) >= 5 else None
            if result is None:
                # preflop heuristics
                ranks = sorted((c.rank for c in hole), reverse=True)
                if len(set(c.suit for c in hole)) == 1:
                    ranks[0] = min(14, ranks[0] + 1)
                if ranks[0] == ranks[1]:
                    top = min(14, ranks[0] * 2 - 8)
                    category = 1
                else:
                    top = ranks[0] + (ranks[1] - 2) / 24
                    category = 0
            else:
                category, top = result.category, result.tiebreak[0]

        # Map category to base strength.
        base = [0.25, 0.45, 0.55, 0.68, 0.72, 0.78, 0.88, 0.94, 0.985][category]
        # Rank refinement within category.
        strength = base + (top / 14) * (1 - base) * (1 if category else 0.5)
        # Discount made hands by number of opponents still to act is ignored;
        # discount when board-based and category is low.
        if board and len(board) >= 4 and category <= 1:
            strength *= 0.8
        return min(1.0, strength)
