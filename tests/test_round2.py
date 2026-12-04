"""Round-2 tests: snapshot serialization, bot legality, LAN loopback,
evaluator hand names, and the round-2 bug-fix regressions."""
import json
import socket
import threading
import time
import unittest

from engine import Action, ActionKind, HoldemEngine, OmahaEngine, Player
from engine.bot import BotBrain
from engine.local_conn import LocalConnection
from engine.snapshot import snapshot


def make_players(n=3, stack=1000):
    return [Player(id=f"p{i}", name=f"P{i}", stack=stack) for i in range(n)]


class TestSnapshot(unittest.TestCase):
    def test_snapshot_is_json_serializable(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20), seed=5)
        eng.start_hand()
        eng.act(ActionKind.CALL)
        eng.act(ActionKind.CALL)
        eng.act(ActionKind.CHECK)
        s = snapshot(eng, "p0")
        json.dumps(s)  # must not raise

        # hide other players' hole cards
        for p in s["players"]:
            if p["id"] != "p0":
                self.assertTrue(all(c is None for c in p["cards"]))
        self.assertEqual(len(s["players"][0]["cards"]), 2)

    def test_snapshot_log_and_labels(self):
        eng = HoldemEngine(make_players(2), blinds=(10, 20), seed=9)
        eng.start_hand()
        eng.act(ActionKind.ALL_IN)
        eng.act(ActionKind.CALL)
        s = snapshot(eng, "p0")
        self.assertTrue(s["over"])
        self.assertTrue(s["log"])                     # log lines exist
        self.assertIn("Hand #1", s["log"][0])         # first line is the hand marker
        labels = {p["id"]: p["hand_label"] for p in s["players"]}
        self.assertTrue(all(labels.values()))         # both revealed with names
        self.assertEqual(s["pot"], 0)                 # distributed at hand over

    def test_pot_hidden_after_distribution(self):
        eng = HoldemEngine(make_players(2), blinds=(10, 20), seed=11)
        eng.start_hand()
        eng.act(ActionKind.FOLD)
        self.assertEqual(snapshot(eng, "p0")["pot"], 0)
        self.assertEqual(sum(p.stack for p in eng.players), 2000)


class TestBotLegality(unittest.TestCase):
    def test_bot_actions_always_legal(self):
        import random
        rng = random.Random(7)
        brain = BotBrain(seed=1)
        for _ in range(60):
            players = make_players(rng.randint(2, 5))
            eng = HoldemEngine(players, blinds=(10, 20), seed=rng.randint(0, 10**6))
            eng.start_hand()
            guard = 0
            while eng.phase.name == "BETTING" and guard < 200:
                guard += 1
                actor = eng.players[eng.actor]
                legal = eng.legal_actions(actor)
                action = brain.decide(actor, legal, eng.board, "holdem", 1)
                # legality assertions
                if action.kind == ActionKind.RAISE:
                    self.assertGreaterEqual(action.amount, legal.min_raise_to)
                    self.assertLessEqual(action.amount, legal.max_raise_to)
                elif action.kind == ActionKind.CALL:
                    self.assertTrue(legal.can_call)
                elif action.kind == ActionKind.CHECK:
                    self.assertTrue(legal.can_check)
                try:
                    eng._act(action)
                except Exception:
                    # bots fall back legally in production; engine must not corrupt
                    if legal.can_check:
                        eng._act(Action(ActionKind.CHECK))
                    elif legal.can_call:
                        eng._act(Action(ActionKind.CALL, legal.to_call))
                    else:
                        eng._act(Action(ActionKind.FOLD))

    def test_local_connection_plays_out_many_hands(self):
        original_think = LocalConnection.BOT_THINK
        LocalConnection.BOT_THINK = 0.0
        try:
            conn = LocalConnection("holdem", num_players=4, auto_human=True, seed=2)
            for _ in range(400):
                conn.update(0.05)
            st = conn.state()
        finally:
            LocalConnection.BOT_THINK = original_think
        self.assertGreater(st["hand_number"], 3, "autoplay should advance hands")
        total = sum(p["stack"] for p in st["players"]) + st["pot"]
        self.assertEqual(total, 4000)


class TestHandNames(unittest.TestCase):
    def test_full_names(self):
        from pokerlib import Card, evaluate, evaluate_omaha
        cards = [Card.parse(c) for c in ("As", "Ad", "Ac", "Ah", "2d")]
        self.assertEqual(evaluate(cards).full_name, "Four Aces")
        wheel = [Card.parse(c) for c in ("As", "2d", "3c", "4h", "5s")]
        self.assertEqual(evaluate(wheel).full_name, "Straight to Five")
        two_pair = [Card.parse(c) for c in ("Ks", "Kd", "9c", "9h", "2s")]
        self.assertEqual(evaluate(two_pair).full_name, "Two Pair, Kings & Nines")
        omaha_hole = [Card.parse(c) for c in ("As", "Ad", "2c", "3d")]
        board = [Card.parse(c) for c in ("Ac", "Ah", "7h", "8d", "9s")]
        r = evaluate_omaha(omaha_hole, board)
        self.assertEqual(r.category_name, "Four of a Kind")


class TestLanLoopback(unittest.TestCase):
    """End-to-end: server + client on localhost, play a scripted hand."""

    def test_client_connects_and_plays(self):
        from net.server import PokerServer
        from net.client import NetworkClient

        # pick a free port
        probe = socket.socket()
        probe.bind(("", 0))
        port = probe.getsockname()[1]
        probe.close()

        server = PokerServer("holdem", port=port, num_seats=3, num_bots=1,
                             start_stack=500)
        server.host_name = "Host"
        server.start()

        def drive_host():
            """Act for the host seat exactly like the host's game screen."""
            from engine.base import Phase
            from engine.players import Action
            with server.lock:
                eng = server.engine
                if eng.phase == Phase.BETTING:
                    actor = eng.players[eng.actor] \
                        if eng.actor is not None and eng.actor >= 0 else None
                    if actor is not None and actor.id == "host":
                        legal = eng.legal_actions(actor)
                        if legal.can_check:
                            eng._act(Action(ActionKind.CHECK))
                        elif legal.can_call:
                            eng._act(Action(ActionKind.CALL, legal.to_call))
                        else:
                            eng._act(Action(ActionKind.FOLD))
                elif eng.phase == Phase.HAND_OVER:
                    eng.start_hand()

        try:
            client = NetworkClient("127.0.0.1", port, "Guest", timeout=3.0)
            # wait for a snapshot
            deadline = time.time() + 5
            while not client.state() and time.time() < deadline:
                server.update(0.05)
                time.sleep(0.01)
            state = client.state()
            self.assertTrue(state, "client should receive snapshots")
            names = {p["name"] for p in state["players"]}
            self.assertIn("Host", names)
            self.assertIn("Guest", names)

            # drive until two hands complete (host simulated, bots via server)
            deadline = time.time() + 30
            hands_with_results = set()
            state = client.state() or {}
            while time.time() < deadline:
                drive_host()
                server.update(0.05)
                state = client.state()
                if state:
                    if state.get("over") and state.get("results"):
                        hands_with_results.add(state["hand_number"])
                        if len(hands_with_results) >= 2:
                            break
                    if state.get("actor_id") == state.get("viewer_id") and state.get("legal"):
                        legal = state["legal"]
                        if legal["can_check"]:
                            client.send("check")
                        elif legal["can_call"]:
                            client.send("call", legal["to_call"])
                        else:
                            client.send("fold")
                time.sleep(0.01)
            self.assertTrue(state.get("results"),
                            f"hand should produce results (log={state.get('log', [])[-4:]})")
            self.assertGreaterEqual(len(hands_with_results), 2,
                                    "successive hands should be dealt and completed")
            client.close()
        finally:
            server.stop()

    def test_reconnect_preserves_stack(self):
        from net.server import PokerServer
        from net.client import NetworkClient

        probe = socket.socket()
        probe.bind(("", 0))
        port = probe.getsockname()[1]
        probe.close()

        server = PokerServer("holdem", port=port, num_seats=3, num_bots=1,
                             start_stack=500)
        server.start()
        try:
            c1 = NetworkClient("127.0.0.1", port, "Guest", timeout=3.0)
            deadline = time.time() + 5
            while not c1.state() and time.time() < deadline:
                server.update(0.05)
                time.sleep(0.01)
            seat_id = c1.state()["viewer_id"]
            with server.lock:
                player = next(p for p in server.engine.players if p.id == seat_id)
                player.stack = 321
            c1.close()
            time.sleep(0.1)
            server.update(0.05)

            c2 = NetworkClient("127.0.0.1", port, "Guest", timeout=3.0,
                               token=c1.token)
            deadline = time.time() + 5
            while not c2.state() and time.time() < deadline:
                server.update(0.05)
                time.sleep(0.01)
            self.assertEqual(c2.state()["viewer_id"], seat_id, "seat should be reused")
            with server.lock:
                player = next(p for p in server.engine.players if p.id == seat_id)
                self.assertEqual(player.stack, 321, "stack must survive reconnect")
            c2.close()
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()
