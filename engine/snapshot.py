"""State snapshots: one canonical serialization shared by the UI, the local
connection, and the network protocol."""
from __future__ import annotations

from typing import Optional

from .base import GameEngine, Phase
from .players import Player, SeatStatus
from pokerlib import Card


_ACTION_VERBS = {
    "fold": "folded", "check": "checked", "call": "called",
    "bet": "bet", "raise": "raised to", "all_in": "went all-in for",
}


def humanize_events(engine: GameEngine, limit: int = 14) -> list[str]:
    """Human-readable log lines for the most recent engine events."""
    names = {p.id: p.name for p in engine.players}
    lines = []
    for e in engine.events[-limit:]:
        who = names.get(e.player_id, "?")
        if e.kind == "hand_start":
            lines.append(f"— Hand #{e.amount} —")
        elif e.kind == "blinds":
            lines.append(f"{who} posts blind {e.amount:,}")
        elif e.kind == "blinds_up":
            lines.append(e.text or "Blinds up!")
        elif e.kind == "deal":
            label = "Hole cards dealt" if e.text == "hole cards" \
                else f"{e.text.capitalize()} dealt"
            lines.append(label)
        elif e.kind == "action":
            if e.text == "all_in":
                continue  # the dedicated all_in event already logged it
            verb = _ACTION_VERBS.get(e.text, e.text)
            lines.append(f"{who} {verb} {e.amount:,}" if e.amount
                         else f"{who} {verb}")
        elif e.kind == "all_in":
            lines.append(f"{who} is all-in ({e.amount:,})")
        elif e.kind == "draw":
            lines.append(f"{who} draws {e.amount}"
                         if e.amount else f"{who} stands pat")
        elif e.kind == "showdown":
            lines.append("Showdown — hands revealed")
        elif e.kind == "win":
            why = f" ({e.text})" if e.text else ""
            lines.append(f"{who} wins {e.amount:,}{why}")
        elif e.kind == "mm_play":
            lines.append(f"{who} plays {e.text}")
        elif e.kind == "mm_draw":
            lines.append(f"{who} draws {e.amount}")
        elif e.kind == "mm_pass":
            lines.append(f"{who} passes")
        elif e.kind == "mm_suit":
            lines.append(f"{who} calls {e.text}")
        elif e.kind == "mm_skip":
            lines.append(f"{who} is skipped")
        elif e.kind == "mm_win":
            lines.append(f"{who} wins the hand!")
        elif e.kind == "game_over":
            lines.append("Game over — one player left with chips")
    return lines


def _raise_to(engine, legal, divisor: int) -> int:
    pot_after_call = engine.total_pot() + legal.to_call
    target = engine.current_bet + pot_after_call // divisor
    return max(legal.min_raise_to, min(target, legal.max_raise_to))


def snapshot(engine: GameEngine, viewer_id: Optional[str]) -> dict:
    """Serializable view of the engine for one viewer. Hole cards of other
    players are hidden unless revealed at showdown."""
    players = []
    for p in engine.players:
        show_hole = p.revealed or p.id == viewer_id
        entry = {
            "id": p.id,
            "name": p.name,
            "seat": p.seat,
            "stack": p.stack,
            "bet": p.street_bet,
            "status": p.status.value,
            "is_bot": p.is_bot,
            "style": p.style,
            "is_dealer": engine.button == p.seat,
            "last_action": p.last_action.kind.value if p.last_action else None,
            "last_amount": p.last_action.amount if p.last_action else 0,
            "has_drawn": p.has_drawn,
            "hand_label": engine.player_hand_labels.get(p.id, ""),
            "cards": [c.code for c in p.hole] if show_hole else [None] * len(p.hole),
        }
        players.append(entry)

    actor_id = engine.players[engine.actor].id if engine.actor is not None and engine.actor >= 0 else None
    viewer = next((p for p in engine.players if p.id == viewer_id), None)

    legal = None
    if actor_id == viewer_id and engine.phase == Phase.BETTING:
        l = engine.legal_actions(viewer)
        legal = {
            "to_call": l.to_call,
            "can_check": l.can_check,
            "can_call": l.can_call,
            "can_raise": l.can_raise,
            "min_raise_to": l.min_raise_to,
            "max_raise_to": l.max_raise_to,
            # bet-sizing presets as raise-to totals: the bet after calling,
            # plus that share of the pot (which includes the call)
            "half_pot_to": _raise_to(engine, l, 2),
            "pot_to": _raise_to(engine, l, 1),
        }
    can_discard = actor_id == viewer_id and engine.phase == Phase.DISCARD

    snap = {
        "mode": engine.mode_name,
        "hand_number": engine.hand_number,
        "phase": engine.phase.value,
        "street": engine.street,
        "blinds": [engine.small_blind, engine.big_blind],
        "blind_level": engine.blinds_level,
        "board": [c.code for c in engine.board],
        # After distribution the stacks already absorbed the pot, so a stale
        # total_pot() would double-count those chips.
        "pot": engine.total_pot() if engine.phase != Phase.HAND_OVER else 0,
        "players": players,
        "actor_id": actor_id,
        "viewer_id": viewer_id,
        "viewer_hole": [c.code for c in viewer.hole] if viewer else [],
        "legal": legal,
        "can_discard": can_discard,
        "results": engine.results,
        "over": engine.phase == Phase.HAND_OVER,
        "game_over": engine.tournament_over,
        "log": humanize_events(engine),
    }
    if hasattr(engine, "extra_snapshot"):
        snap.update(engine.extra_snapshot(viewer_id))
    return snap
