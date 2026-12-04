"""Mau-Mau rules and autoplay."""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from engine.base import EngineError, Phase  # noqa: E402
from engine.local_conn import LocalConnection  # noqa: E402
from engine.maumau import MauMauEngine  # noqa: E402
from engine.players import Action, ActionKind, Player  # noqa: E402
from pokerlib import Card  # noqa: E402


def make(top: str, hands: list[str], suit: str | None = None) -> MauMauEngine:
    e = MauMauEngine([Player(id=f"p{i}", name=f"p{i}") for i in range(len(hands))],
                     seed=1)
    e.start_hand()
    e.board = [Card.parse(top)]
    e.suit = Card.parse(suit or top).suit
    for p, h in zip(e.players, hands):
        p.hole = [Card.parse(c) for c in h.split()]
    e.actor, e.pending, e.drawn = 0, 0, False
    return e


class MauMauRules(unittest.TestCase):
    def test_must_match_suit_or_rank(self):
        e = make("9h", ["Kh 9s Ac", "7c 7d"])
        self.assertEqual(e.legal_actions().playable, (0, 1))
        with self.assertRaises(EngineError):
            e._act(Action(ActionKind.PLAY, 2))

    def test_seven_stacks_then_draw(self):
        e = make("9h", ["7h Ac", "7d Kc", "Qc Qd"])
        e._act(Action(ActionKind.PLAY, 0))
        self.assertEqual((e.actor, e.pending), (1, 2))
        self.assertEqual(e.legal_actions().playable, (0,))   # only a 7 answers
        e._act(Action(ActionKind.PLAY, 0))
        self.assertEqual((e.actor, e.pending), (2, 4))
        e._act(Action(ActionKind.DRAW))
        self.assertEqual(len(e.players[2].hole), 6)
        self.assertEqual((e.actor, e.pending), (0, 0))

    def test_eight_skips(self):
        e = make("9h", ["8h Ac", "Kc", "Qc"])
        e._act(Action(ActionKind.PLAY, 0))
        self.assertEqual(e.actor, 2)

    def test_jack_needs_suit_and_sets_it(self):
        e = make("9h", ["Jc Ac", "Kc"])
        with self.assertRaises(EngineError):
            e._act(Action(ActionKind.PLAY, 0))
        self.assertEqual(len(e.players[0].hole), 2)
        e._act(Action(ActionKind.PLAY, 0 + 100 * (3 + 1)))   # spades
        self.assertEqual(e.suit.symbol, "♠")

    def test_cannot_win_on_jack(self):
        e = make("9h", ["Jc", "Kc"])
        self.assertEqual(e.legal_actions().playable, ())

    def test_empty_hand_wins(self):
        e = make("9h", ["Kh", "Kc"])
        e._act(Action(ActionKind.PLAY, 0))
        self.assertEqual(e.phase, Phase.HAND_OVER)
        self.assertEqual(e.results[0]["player_id"], "p0")

    def test_draw_then_play_or_pass(self):
        e = make("9h", ["Ac Ad", "Kc"])
        e.stock = [Card.parse("Kh")]          # drawn card is playable
        e._act(Action(ActionKind.DRAW))
        self.assertEqual((e.actor, e.drawn), (0, True))
        e._act(Action(ActionKind.CHECK))      # pass
        self.assertEqual(e.actor, 1)

    def test_reshuffle_when_stock_empty(self):
        e = make("9h", ["Ac", "Kc"])
        e.board = [Card.parse("7s"), Card.parse("8s"), Card.parse("9h")]
        e.stock = []
        e._act(Action(ActionKind.DRAW))
        self.assertEqual(len(e.players[0].hole), 2)
        self.assertEqual(len(e.board), 1)


class MauMauAutoplay(unittest.TestCase):
    def test_autoplay_finishes(self):
        for seed in range(5):
            conn = LocalConnection("maumau", num_players=4, seed=seed,
                                   auto_human=True)
            for _ in range(20000):
                conn.update(0.05)
                if conn.state()["over"]:
                    break
            else:
                self.fail(f"seed {seed}: hand never finished")
            self.assertTrue(conn.state()["results"])


if __name__ == "__main__":
    unittest.main()
