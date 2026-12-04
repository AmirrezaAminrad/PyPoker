"""Round 12: review fixes — Mau-Mau at big tables, no betting against
nobody, all-in players draw, a stalled LAN guest can't freeze the host."""
from __future__ import annotations

import socket
import threading
import time
import unittest

from engine import MODES, ActionKind, Player
from engine.base import Phase
from engine.local_conn import LocalConnection
from engine.players import Action, SeatStatus


def _actor(e):
    return e.players[e.actor].id if e.actor is not None and e.actor >= 0 else None


class MauMauBigTables(unittest.TestCase):
    def test_every_table_size_deals(self):
        for n in range(2, 10):
            for seed in range(60):
                conn = LocalConnection("maumau", num_players=n, seed=seed)
                e = conn.engine
                self.assertGreaterEqual(min(len(p.hole) for p in e.players), 3)
                self.assertEqual(len(e.board), 1)
                cards = [c for p in e.players for c in p.hole] + e.stock + e.board
                self.assertEqual(len(set(cards)), 32)


class NoBettingAgainstNobody(unittest.TestCase):
    def test_lone_player_is_not_prompted_after_all_ins(self):
        ps = [Player("a", "A", stack=1000), Player("b", "B", stack=100),
              Player("c", "C", stack=1000)]
        e = MODES["holdem"](ps, blinds=(10, 20), seed=3)
        e.start_hand()
        prompts = []
        for _ in range(20):
            if e.phase != Phase.BETTING:
                break
            a = _actor(e)
            if a == "b":
                e._act(Action(ActionKind.ALL_IN))
            elif a == "c":
                e._act(Action(ActionKind.FOLD))
            else:
                prompts.append(e.street)
                legal = e.legal_actions()
                e._act(Action(ActionKind.CALL if legal.can_call else ActionKind.CHECK))
        self.assertEqual(e.phase, Phase.HAND_OVER)
        self.assertEqual(len(e.board), 5)
        self.assertEqual(set(prompts), {"preflop"})

    def test_big_blind_gets_no_option_when_the_rest_are_all_in(self):
        # heads-up: the button's small blind is its whole stack
        ps = [Player("a", "A", stack=1000), Player("b", "B", stack=5)]
        e = MODES["holdem"](ps, blinds=(10, 20), seed=1)
        e.start_hand()
        self.assertEqual(e.phase, Phase.HAND_OVER)
        self.assertEqual(sum(p.stack for p in e.players), 1005)


class AllInPlayersDraw(unittest.TestCase):
    def test_all_in_player_exchanges_cards(self):
        ps = [Player("a", "A", stack=1000), Player("b", "B", stack=50),
              Player("c", "C", stack=1000)]
        e = MODES["draw"](ps, blinds=(10, 20), seed=5)
        e.start_hand()
        while e.phase == Phase.BETTING and e.street == "preflop":
            if _actor(e) == "b":
                e._act(Action(ActionKind.ALL_IN))
            else:
                legal = e.legal_actions()
                e._act(Action(ActionKind.CALL if legal.can_call else ActionKind.CHECK))
        drawers = []
        while e.phase == Phase.DISCARD:
            drawers.append(_actor(e))
            e.discard(())
        self.assertIn("b", drawers)
        self.assertEqual(e.players[1].status, SeatStatus.ALL_IN)

    def test_heads_up_all_in_runs_draw_then_showdown(self):
        ps = [Player("a", "A", stack=1000), Player("b", "B", stack=50)]
        e = MODES["draw"](ps, blinds=(10, 20), seed=2)
        e.start_hand()
        while e.phase == Phase.BETTING:
            if _actor(e) == "b":
                e._act(Action(ActionKind.ALL_IN))
            else:
                legal = e.legal_actions()
                e._act(Action(ActionKind.CALL if legal.can_call else ActionKind.CHECK))
        drawers = []
        while e.phase == Phase.DISCARD:
            drawers.append(_actor(e))
            e.discard(())
        self.assertEqual(sorted(drawers), ["a", "b"])
        self.assertEqual(e.phase, Phase.HAND_OVER)   # no lone post-draw betting
        self.assertEqual(sum(p.stack for p in e.players), 1050)


class StalledGuestDoesNotFreezeHost(unittest.TestCase):
    def test_host_frames_keep_running(self):
        from net.server import PokerServer
        srv = PokerServer("holdem", port=17017, num_bots=3, num_seats=8,
                          blinds=(10_000, 20_000), start_stack=1_000_000)
        srv.start()
        guest = socket.create_connection(("127.0.0.1", 17017))
        try:
            guest.sendall(b'{"type":"join","name":"Ghost"}\n')
            deadline = time.time() + 2
            while not srv.clients and time.time() < deadline:
                time.sleep(0.01)
            self.assertTrue(srv.clients)
            # the guest never reads; the host's frames must not block on it
            done = []

            def frames():
                for _ in range(20_000):
                    srv.update(1 / 60)
                done.append(True)

            t = threading.Thread(target=frames, daemon=True)
            t.start()
            t.join(30)
            self.assertTrue(done, "host frame loop blocked on a stalled guest")
        finally:
            guest.close()
            srv.stop()


if __name__ == "__main__":
    unittest.main()
