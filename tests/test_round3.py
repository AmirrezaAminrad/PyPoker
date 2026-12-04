"""Round-3 tests: per-hand event scoping, results schema, LAN reconnect
identity, table chat, smart draw discards, pot-odds decisions, and the
stats persistence layer."""
import json
import socket
import tempfile
import time
import unittest
from pathlib import Path

from engine import ActionKind, HoldemEngine, Player
from engine.bot import BotBrain
from engine.snapshot import snapshot
from pokerlib import Card


def make_players(n=3, stack=1000):
    return [Player(id=f"p{i}", name=f"P{i}", stack=stack) for i in range(n)]


def hole(codes):
    return [Card.parse(c) for c in codes]


class TestEventsPerHand(unittest.TestCase):
    def test_events_cleared_between_hands(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20), seed=3)
        for hand in range(1, 5):
            eng.start_hand()
            guard = 0
            while eng.phase.name == "BETTING" and guard < 30:
                guard += 1
                eng.act(ActionKind.FOLD)
            # per-hand scope: bounded length, hand marker first
            self.assertLess(len(eng.events), 40)
            self.assertEqual(eng.events[0].kind, "hand_start")
            self.assertEqual(snapshot(eng, "p0")["log"][0],
                             f"— Hand #{hand} —")

    def test_game_over_emitted_when_one_player_left(self):
        players = make_players(2, stack=15)
        eng = HoldemEngine(players, blinds=(10, 20))
        for _ in range(60):
            eng.start_hand()
            if eng.tournament_over:
                break
            guard = 0
            while eng.phase.name == "BETTING" and guard < 50:
                guard += 1
                legal = eng.legal_actions(eng.players[eng.actor])
                if legal.can_check:
                    eng.act(ActionKind.CHECK)
                else:
                    eng.act(ActionKind.ALL_IN)
            if any(p.stack == 0 for p in players):
                eng.start_hand()
                break
        self.assertTrue(eng.tournament_over)
        self.assertEqual(eng.events[-1].kind, "game_over")
        self.assertTrue(snapshot(eng, "p0")["game_over"])


class TestResultsSchema(unittest.TestCase):
    def test_uncontested_win_has_hand_and_split(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20), seed=5)
        eng.start_hand()
        eng.act(ActionKind.FOLD)
        eng.act(ActionKind.FOLD)
        self.assertTrue(eng.results)
        entry = eng.results[0]
        self.assertIn("hand", entry)
        self.assertIn("split", entry)
        self.assertEqual(entry["hand"], "")
        self.assertFalse(entry["split"])
        json.dumps(snapshot(eng, "p0"))  # stays serializable


class TestSmartDiscard(unittest.TestCase):
    def setUp(self):
        self.brain = BotBrain(seed=1)

    def discard_for(self, codes):
        p = Player(id="b", name="B", stack=100)
        p.hole = hole(codes)
        return self.brain.decide_discard(p)

    def test_made_hands_stand_pat(self):
        self.assertEqual(self.discard_for(
            ["Ah", "Kh", "Qh", "Jh", "2h"]), ())       # flush
        self.assertEqual(self.discard_for(
            ["9h", "Td", "Jc", "Qs", "Kh"]), ())       # straight
        self.assertEqual(self.discard_for(
            ["7h", "7d", "7c", "Ks", "2h"]), (0, 1, 2))  # trips draw two

    def test_pairs_are_kept(self):
        keep = self.discard_for(["Ah", "Ad", "Kh", "Kd", "2c"])
        self.assertEqual(keep, (0, 1, 2, 3))           # two pair draws one
        keep = self.discard_for(["5h", "5d", "Kc", "7s", "2h"])
        self.assertEqual(keep, (0, 1))                 # pair draws three

    def test_flush_and_straight_draws(self):
        self.assertEqual(self.discard_for(["Ah", "Kh", "Qh", "2h", "9d"]),
                         (0, 1, 2, 3))                 # four to a flush
        self.assertEqual(self.discard_for(["5h", "6d", "7c", "8s", "Kh"]),
                         (0, 1, 2, 3))                 # open-ended

    def test_junk_keeps_top_ranks(self):
        self.assertEqual(self.discard_for(["2h", "7d", "9c", "Js", "Ad"]),
                         (3, 4))


class TestBotPotOdds(unittest.TestCase):
    """decide() with pot context uses real pot odds; legacy calls still work."""

    def legal(self, to_call):
        from engine.players import LegalActions
        return LegalActions(to_call=to_call, can_check=to_call == 0,
                            can_call=to_call > 0, can_raise=True,
                            min_raise_to=to_call + 40, max_raise_to=2000)

    def setUp(self):
        self.brain = BotBrain(aggression=0.0, bluff=0.0, seed=1)
        self.weak = Player(id="w", name="W", stack=1000)
        self.weak.hole = hole(["2c", "7d"])

    def test_big_bet_with_weak_hand_folds(self):
        action = self.brain.decide(self.weak, self.legal(500), [], "holdem", 1,
                                   pot=500, opponents=0)
        self.assertEqual(action.kind, ActionKind.FOLD)

    def test_cheap_call_taken(self):
        action = self.brain.decide(self.weak, self.legal(20), [], "holdem", 1,
                                   pot=200, opponents=0)
        self.assertEqual(action.kind, ActionKind.CALL)

    def test_pot_context_encourages_good_price(self):
        # 100 into 1000 is a great price (~9% pot odds): must call, even with
        # a weak holding — the legacy stack-risk heuristic would fold here.
        action = self.brain.decide(self.weak, self.legal(100), [], "holdem", 1,
                                   pot=1000, opponents=0)
        self.assertEqual(action.kind, ActionKind.CALL)

    def test_legacy_callers_still_work(self):
        action = self.brain.decide(self.weak, self.legal(500), [], "holdem", 1)
        self.assertIn(action.kind, (ActionKind.FOLD, ActionKind.CALL))


class TestLanIdentityAndChat(unittest.TestCase):
    def _free_port(self):
        probe = socket.socket()
        probe.bind(("", 0))
        port = probe.getsockname()[1]
        probe.close()
        return port

    def _wait(self, predicate, server, timeout=6.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            server.update(0.02)
            if predicate():
                return True
            time.sleep(0.01)
        return False

    def test_reconnect_restores_seat_identity(self):
        from net.client import NetworkClient
        from net.server import PokerServer

        port = self._free_port()
        server = PokerServer("holdem", port=port, num_seats=5, num_bots=1,
                             start_stack=500)
        server.start()
        try:
            a1 = NetworkClient("127.0.0.1", port, "Alice", timeout=3.0)
            b1 = NetworkClient("127.0.0.1", port, "Bob", timeout=3.0)
            self.assertTrue(self._wait(
                lambda: a1.state() and b1.state(), server))
            id_a, id_b = a1.viewer_id, b1.viewer_id
            self.assertTrue(id_a and id_b and id_a != id_b)
            a1.close()
            b1.close()
            time.sleep(0.2)
            server.update(0.05)

            # a stranger using Bob's name gets a seat of their own
            mallory = NetworkClient("127.0.0.1", port, "Bob", timeout=3.0)
            self.assertTrue(self._wait(lambda: mallory.state(), server))
            self.assertNotIn(mallory.viewer_id, (id_a, id_b))
            names = {p["id"]: p["name"] for p in mallory.state()["players"]}
            self.assertEqual(names[mallory.viewer_id], "Bob 2")
            self.assertNotIn(b1.token, json.dumps(mallory.state()))
            mallory.close()

            # the seat key restores the right seats, in reverse order
            b2 = NetworkClient("127.0.0.1", port, "Bob", timeout=3.0,
                               token=b1.token)
            self.assertTrue(self._wait(lambda: b2.state(), server))
            self.assertEqual(b2.viewer_id, id_b, "Bob should get his own seat")
            with server.lock:
                bob = next(p for p in server.engine.players if p.id == id_b)
                self.assertEqual(bob.stack + bob.total_committed, 500)

            a2 = NetworkClient("127.0.0.1", port, "Alice", timeout=3.0,
                               token=a1.token)
            self.assertTrue(self._wait(lambda: a2.state(), server))
            self.assertEqual(a2.viewer_id, id_a, "seat key should be honored")

            # a public player id is not a seat key
            spoof = NetworkClient("127.0.0.1", port, "Alice", timeout=3.0,
                                  token=id_a)
            self.assertTrue(self._wait(
                lambda: spoof.state() or spoof.join_error, server))
            self.assertNotEqual(spoof.viewer_id, id_a)
            spoof.close()
            b2.close()
            a2.close()
        finally:
            server.stop()

    def test_chat_flows_to_clients_and_host(self):
        from net.client import NetworkClient
        from net.server import PokerServer

        port = self._free_port()
        server = PokerServer("holdem", port=port, num_seats=3, num_bots=1,
                             start_stack=500)
        server.start()
        try:
            guest = NetworkClient("127.0.0.1", port, "Guest", timeout=3.0)
            self.assertTrue(self._wait(lambda: guest.state(), server))

            guest.send("chat", text="hello table")
            got = self._wait(
                lambda: any("hello table" in line
                            for line in (guest.state().get("chat") or [])),
                server)
            self.assertTrue(got, "guest should see their own chat line")
            self.assertTrue(any(line.startswith("Guest: hello table")
                                for line in server.host_state()["chat"]),
                            "host snapshot should include chat")

            guest.send("chat", text="x" * 300)
            self.assertTrue(self._wait(
                lambda: any("x" * 20 in line
                            for line in (guest.state().get("chat") or [])),
                server))
            for line in server.chat:
                name_len = len("Guest: ")
                self.assertLessEqual(len(line), name_len + 140)

            before = len(server.chat)
            guest.send("chat", text="   ")   # blank: ignored
            server.update(0.05)
            self.assertEqual(len(server.chat), before)
            guest.close()
        finally:
            server.stop()


class TestStats(unittest.TestCase):
    def test_roundtrip_and_recording(self):
        from ui.stats import Stats, load_stats, record_hand, save_stats, summary_line
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stats.json"
            s = load_stats(path)
            self.assertEqual(s, Stats())
            record_hand(s, won=True, amount=250)
            record_hand(s, won=True, amount=80)
            record_hand(s, won=False, amount=0)
            save_stats(s, path)
            s2 = load_stats(path)
            self.assertEqual(s2.hands, 3)
            self.assertEqual(s2.wins, 2)
            self.assertEqual(s2.biggest_pot, 250)

            path.write_text("not json", encoding="utf-8")
            self.assertEqual(load_stats(path), Stats())

    def test_summary_line(self):
        from ui.stats import Stats, summary_line
        self.assertEqual(summary_line(Stats()), "no hands recorded yet")
        line = summary_line(Stats(hands=4, wins=1, biggest_pot=120))
        self.assertIn("4 hands", line)
        self.assertIn("biggest pot 120", line)


if __name__ == "__main__":
    unittest.main()
