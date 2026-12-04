"""Side-pot calculation from players' total commitments."""
from __future__ import annotations

from dataclasses import dataclass

from .players import Player


@dataclass(frozen=True)
class Pot:
    amount: int
    eligible: frozenset[str]      # player ids who can win this pot

    def __str__(self) -> str:
        return f"Pot({self.amount}, {len(self.eligible)} eligible)"


def build_pots(players: list[Player]) -> tuple[list[Pot], dict[str, int]]:
    """Split committed chips into layered pots. All-in players are eligible
    only for pots their money reached. Uncalled bets are returned to their
    owner via the second return value (player id -> chips to give back)."""
    contributors = [p for p in players if p.total_committed > 0]
    if not contributors:
        return [], {}

    # Commitment levels to build layers from.
    levels = sorted({p.total_committed for p in contributors})
    pots: list[Pot] = []
    prev = 0
    for level in levels:
        layer_amount = sum(max(0, min(p.total_committed, level) - prev) for p in contributors)
        prev = level
        # Eligibility: players still in the hand who committed at least `level`
        eligible = {
            p.id for p in contributors
            if p.in_hand and p.total_committed >= level
        }
        pots.append(Pot(layer_amount, frozenset(eligible)))

    # Merge consecutive pots with identical eligibility sets.
    merged: list[Pot] = []
    for pot in pots:
        if merged and merged[-1].eligible == pot.eligible:
            merged[-1] = Pot(merged[-1].amount + pot.amount, pot.eligible)
        else:
            merged.append(pot)

    # Return uncalled bets: if only one player reached the top layer, that
    # excess was never matched, so it goes back to them.
    returned: dict[str, int] = {}
    top = merged[-1]
    if len(top.eligible) == 1:
        pid = next(iter(top.eligible))
        # Uncalled portion = top layer amount minus what others put in.
        others_max = max(
            (p.total_committed for p in contributors if p.id != pid),
            default=0,
        )
        top_player = next(p for p in contributors if p.id == pid)
        uncalled = top_player.total_committed - others_max
        if uncalled > 0:
            if top.amount - uncalled > 0:
                merged[-1] = Pot(top.amount - uncalled, top.eligible)
            else:
                merged.pop()
            returned[pid] = uncalled

    return [p for p in merged if p.amount > 0], returned
