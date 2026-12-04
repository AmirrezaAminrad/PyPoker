"""Round 13: open review items — full hand names in results, pot-sized
presets, Stud antes, Mau-Mau mid-hand joiners."""
from __future__ import annotations

import socket
import unittest

from engine import MODES, ActionKind, Player
from engine.base import Phase
from engine.players import SeatStatus
from engine.snapshot import snapshot
from pokerlib.cards import Rank


def _players(n, stack=1000):
    return [Player(id=f"p{i}", name=f"P{i}", stack=stack) for i in range(n)]


class ResultsNameTheHand(unittest.TestCase):
    def test_result_hand_is_the_full_name(self):
        for seed in range(20):
            e = MODES["stud"](_players(4), blinds=(10, 20), seed=seed)
            e.start_hand()
            for r in e.results:
                self.assertEqual(r["hand"], e.player_hand_labels[r["player_id"]])
                self.assertIn(" ", r["hand"])     # "Pair of Kings", not "Pair"


class PotPresets(unittest.TestCase):
    def test_big_blind_facing_a_raise(self):
        e = MODES["holdem"](_players(3), blinds=(10, 20), seed=1)
        e.start_hand()
        from engine.players import Action
        e._act(Action(ActionKind.RAISE, 60))      # button opens to 60
        e._act(Action(ActionKind.FOLD))           # small blind folds
        bb = e.players[e.actor]
        self.assertEqual(bb.street_bet, 20)
        legal = snapshot(e, bb.id)["legal"]
        # pot 90 + call 40 = 130: pot raise to 60 + 130, half to 60 + 65
        self.assertEqual(legal["pot_to"], 190)
        self.assertEqual(legal["half_pot_to"], 125)

    def test_presets_clamp_to_min_and_max(self):
        e = MODES["holdem"](_players(3, stack=100), blinds=(10, 20), seed=1)
        e.start_hand()
        from engine.players import Action
        e._act(Action(ActionKind.RAISE, 60))
        e._act(Action(ActionKind.FOLD))
        legal = snapshot(e, e.players[e.actor].id)["legal"]
        self.assertEqual(legal["pot_to"], legal["max_raise_to"])   # 100 stack
        self.assertGreaterEqual(legal["half_pot_to"], legal["min_raise_to"])
        self.assertLessEqual(legal["half_pot_to"], legal["max_raise_to"])


class StudAntes(unittest.TestCase):
    def test_ante_builds_a_pot_the_winner_takes(self):
        e = MODES["stud"](_players(3), blinds=(10, 20), seed=4)
        e.start_hand()
        self.assertEqual(e.phase, Phase.HAND_OVER)
        self.assertTrue(e.results)
        self.assertEqual(sum(p.stack for p in e.players), 3000)
        won = sum(r["amount"] for r in e.results)
        self.assertEqual(won, 60)                   # 3 antes of the big blind
        self.assertEqual(snapshot(e, "p0")["ante"], 20)
        self.assertTrue(all(p["bet"] == 0 for p in snapshot(e, "p0")["players"]))

    def test_short_stacks_and_all_in_antes_award_once(self):
        for stacks in ([5, 1000, 1000], [15, 20, 8], [20, 20, 20]):
            for seed in range(15):
                ps = [Player(id=f"p{i}", name=f"P{i}", stack=s)
                      for i, s in enumerate(stacks)]
                e = MODES["stud"](ps, blinds=(10, 20), seed=seed)
                e.start_hand()
                self.assertEqual(e.phase, Phase.HAND_OVER)
                self.assertEqual(sum(p.stack for p in e.players), sum(stacks))
                self.assertTrue(all(p.stack >= 0 for p in e.players))

    def test_stud_can_end_the_game(self):
        e = MODES["stud"](_players(2, stack=40), blinds=(10, 20), seed=2)
        for _ in range(200):
            e.start_hand()
            if e.tournament_over:
                break
        self.assertTrue(e.tournament_over)


class MauMauJoiners(unittest.TestCase):
    def test_mid_hand_joiner_never_gets_a_turn(self):
        for seed in range(25):
            e = MODES["maumau"](_players(3), seed=seed)
            e.start_hand()
            joiner = Player(id="late", name="Late", stack=1000)
            joiner.status = SeatStatus.WAITING
            e.players.append(joiner)
            for _ in range(400):
                if e.phase != Phase.BETTING:
                    break
                self.assertNotEqual(e.players[e.actor].id, "late")
                legal = e.legal_actions()
                if legal.playable:
                    idx = legal.playable[0]
                    card = e.players[e.actor].hole[idx]
                    suit = 1 if card.rank == Rank.JACK else 0
                    e.act(ActionKind.PLAY, idx + 100 * suit)
                else:
                    e.act(ActionKind.DRAW)
            self.assertEqual(joiner.hole, [])
            self.assertNotEqual((e.results or [{}])[0].get("player_id"), "late")


class LanTurnClock(unittest.TestCase):
    """An idle host or a dropped guest can't stall the table (no sockets:
    the clock runs on update(dt), so tests jump time)."""

    def _server(self):
        from net.server import PokerServer
        server = PokerServer("holdem", num_seats=4, num_bots=1, blinds=(10, 20),
                             start_stack=1000, seed=5, turn_limit=5.0,
                             disconnect_grace=2.0, barks=False)
        guest = Player(id="guest0", name="G", stack=1000)
        guest.seat = len(server.engine.players)
        server.engine.players.append(guest)        # seated, not connected
        server.engine.start_hand()
        return server

    def test_humans_are_acted_for_when_time_runs_out(self):
        server = self._server()
        timed = set()
        for _ in range(300):
            actor = server._actor()
            if actor is None:
                break
            if actor.is_bot:
                server.update(0.8)
                continue
            limit = 2.0 if actor.id == "guest0" else 5.0
            server.update(0.0)                     # settle the clock
            self.assertEqual(server.turn_left(), limit)
            before = len(server.engine.events)
            server.update(limit - 0.1)
            self.assertEqual(len(server.engine.events), before, "acted early")
            server.update(0.2)
            self.assertGreater(len(server.engine.events), before)
            timed.add(actor.id)
        self.assertEqual(server.engine.phase, Phase.HAND_OVER)
        self.assertEqual(timed, {"host", "guest0"})
        self.assertTrue(any("ran out of time" in c for c in server.chat))

    def test_no_clock_for_bots_or_between_hands(self):
        server = self._server()
        for _ in range(300):
            actor = server._actor()
            if actor is None:
                break
            if actor.is_bot:
                server.update(0.0)
                self.assertIsNone(server.turn_left())
            server.update(10.0 if not actor.is_bot else 0.8)
        self.assertIsNone(server.turn_left())


class LanSeatKey(unittest.TestCase):
    def test_reclaim_mid_hand_keeps_cards_and_bets(self):
        from net.server import PokerServer
        server = PokerServer("holdem", num_seats=4, num_bots=1, blinds=(10, 20),
                             start_stack=1000, seed=7, barks=False)
        a, b = socket.socketpair()
        c, d = socket.socketpair()
        try:
            pid = server._register("Ann", a, "secret-key")
            self.assertEqual(server.engine.phase, Phase.IDLE)
            server.engine.start_hand()
            ann = next(p for p in server.engine.players if p.id == pid)
            hole, bet, status = list(ann.hole), ann.street_bet, ann.status
            self.assertEqual(len(hole), 2)
            # the old connection is still "alive" when the client comes back
            self.assertEqual(server._register("Ann", c, "secret-key"), pid)
            self.assertEqual(ann.hole, hole)
            self.assertEqual(ann.street_bet, bet)
            self.assertEqual(ann.status, status)
            # a new seat joining mid-hand sits out
            e, f = socket.socketpair()
            late = server._register("Ann", e, None)
            seat = next(p for p in server.engine.players if p.id == late)
            self.assertEqual(seat.status, SeatStatus.WAITING)
            self.assertEqual(seat.name, "Ann 2")
            for s_ in (e, f):
                s_.close()
        finally:
            server.stop()
            for s_ in (a, b, c, d):
                s_.close()


if __name__ == "__main__":
    unittest.main()
