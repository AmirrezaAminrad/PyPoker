"""Round-4 tests: tournament blind schedule, bot personalities + difficulty,
LAN seat caps + guest error feedback, and the hand-history export layer."""
import json
import random
import socket
import tempfile
import time
import unittest
from pathlib import Path

from engine import ActionKind, HoldemEngine, Player, make_blind_schedule
from engine.bot import DIFFICULTIES, STYLE_PRESETS, BotBrain, make_brain
from engine.snapshot import snapshot
from pokerlib import Card


def make_players(n=3, stack=1000):
    return [Player(id=f"p{i}", name=f"P{i}", stack=stack) for i in range(n)]


def fold_out(eng, limit=40):
    """Finish the current betting round with folds so the hand can end."""
    guard = 0
    while eng.phase.name == "BETTING" and guard < limit:
        guard += 1
        eng.act(ActionKind.FOLD)


class TestBlindSchedule(unittest.TestCase):
    def test_make_blind_schedule_progression(self):
        self.assertEqual(make_blind_schedule(10, 20, levels=4),
                         [(10, 20), (20, 40), (30, 60), (50, 100)])

    def test_blinds_escalate_on_schedule(self):
        eng = HoldemEngine(make_players(4), blinds=(10, 20),
                           blind_schedule=make_blind_schedule(10, 20, levels=3),
                           hands_per_level=2)
        eng.start_hand()
        self.assertEqual((eng.small_blind, eng.big_blind), (10, 20))
        self.assertEqual(eng.blinds_level, 0)
        fold_out(eng)
        eng.start_hand()                       # hand 2: still level 0
        self.assertEqual((eng.small_blind, eng.big_blind), (10, 20))
        fold_out(eng)
        eng.start_hand()                       # hand 3: level up
        self.assertEqual((eng.small_blind, eng.big_blind), (20, 40))
        self.assertEqual(eng.blinds_level, 1)
        kinds = [e.kind for e in eng.events]
        self.assertEqual(kinds[:2], ["hand_start", "blinds_up"])
        up = next(e for e in eng.events if e.kind == "blinds_up")
        self.assertEqual(up.text, "Blinds up: 20/40")
        self.assertEqual(up.amount, 40)

    def test_min_raise_follows_new_big_blind(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20),
                           blind_schedule=make_blind_schedule(10, 20),
                           hands_per_level=1)
        eng.start_hand()
        self.assertEqual(eng.min_raise, 20)
        fold_out(eng)
        eng.start_hand()                       # hand 2: blinds 20/40
        self.assertEqual((eng.small_blind, eng.big_blind), (20, 40))
        self.assertEqual(eng.min_raise, 40)
        legal = eng.legal_actions(eng.players[eng.actor])
        self.assertEqual(legal.min_raise_to, 80)   # BB + min raise

    def test_schedule_caps_at_last_level(self):
        eng = HoldemEngine(make_players(4), blinds=(10, 20),
                           blind_schedule=make_blind_schedule(10, 20, levels=3),
                           hands_per_level=1)
        for _ in range(6):
            eng.start_hand()
            fold_out(eng)
        # schedule has 3 levels; hand 6 stays pinned at the last one
        self.assertEqual((eng.small_blind, eng.big_blind), (30, 60))
        self.assertEqual(eng.blinds_level, 2)

    def test_snapshot_reports_blinds_and_log_line(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20),
                           blind_schedule=make_blind_schedule(10, 20),
                           hands_per_level=1)
        eng.start_hand()
        self.assertEqual(snapshot(eng, "p0")["blinds"], [10, 20])
        fold_out(eng)
        eng.start_hand()
        snap = snapshot(eng, "p0")
        self.assertEqual(snap["blinds"], [20, 40])
        self.assertEqual(snap["blind_level"], 1)
        self.assertTrue(any("Blinds up: 20/40" in line for line in snap["log"]))
        json.dumps(snap)     # must stay serializable


class TestPersonalities(unittest.TestCase):
    def test_preset_ranges_and_explicit_override(self):
        self.assertEqual(set(STYLE_PRESETS), {"Rock", "Steady", "Shark", "Fish"})
        self.assertEqual(DIFFICULTIES, ("easy", "normal", "hard"))
        for style, ranges in STYLE_PRESETS.items():
            for seed in range(20):
                brain = BotBrain(style=style, seed=seed)
                self.assertEqual(brain.style, style)
                self.assertGreaterEqual(brain.aggression, ranges[0][0] - 1e-9)
                self.assertLessEqual(brain.aggression, ranges[0][1] + 1e-9)
                self.assertGreaterEqual(brain.bluff, ranges[1][0] - 1e-9)
                self.assertLessEqual(brain.bluff, ranges[1][1] + 1e-9)
        # explicit knobs still win (backward-compatible constructor)
        brain = BotBrain(aggression=0.9, bluff=0.2, style="Rock", seed=0)
        self.assertEqual((brain.aggression, brain.bluff), (0.9, 0.2))
        # unknown style names fall back to Steady
        self.assertEqual(BotBrain(style="Wizard").style, "Steady")

    def test_make_brain_difficulty_scaling(self):
        rng = random.Random(7)
        easy = [make_brain("easy", rng) for _ in range(30)]
        hard = [make_brain("hard", rng) for _ in range(30)]
        self.assertLess(sum(b.aggression for b in easy) / 30,
                        sum(b.aggression for b in hard) / 30)
        self.assertLess(sum(b.bluff for b in easy) / 30,
                        sum(b.bluff for b in hard) / 30)
        self.assertTrue(all(b.style in STYLE_PRESETS for b in easy + hard))

    def test_local_connection_wires_styles(self):
        from engine.local_conn import LocalConnection
        conn = LocalConnection("holdem", num_players=4, blinds=(10, 20),
                               difficulty="hard", seed=11)
        bots = [p for p in conn.engine.players if p.is_bot]
        self.assertEqual(len(bots), 3)
        self.assertTrue(all(p.style in STYLE_PRESETS for p in bots))
        self.assertEqual(set(conn.brains), {p.id for p in bots})
        # styles surface in the snapshot for the nameplate tags
        snap = conn.state()
        styles = {p["id"]: p["style"] for p in snap["players"]}
        self.assertTrue(all(styles[p.id] == p.style for p in bots))

    def test_looseness_widens_the_calling_window(self):
        from engine.players import LegalActions
        tight = BotBrain(aggression=0.0, bluff=0.0, loose=0.0, seed=3)
        loose = BotBrain(aggression=0.0, bluff=0.0, loose=0.35, seed=3)
        player = Player(id="w", name="W", stack=1000)
        player.hole = [Card.parse("2c"), Card.parse("7d")]
        legal = LegalActions(to_call=60, can_check=False, can_call=True,
                             can_raise=True, min_raise_to=120, max_raise_to=2000)
        pot = 90                      # pot odds ~40%: a junk hand is marginal
        actions = {tight.decide(player, legal, [], "holdem", 1, pot=pot).kind,
                   loose.decide(player, legal, [], "holdem", 1, pot=pot).kind}
        self.assertIn(ActionKind.FOLD, actions)    # tight bot lets it go
        self.assertIn(ActionKind.CALL, actions)    # loose bot chases


class TestSeatCapAndErrors(unittest.TestCase):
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

    def test_full_table_rejects_join_with_reason(self):
        from net.client import NetworkClient
        from net.server import PokerServer

        port = self._free_port()
        server = PokerServer("holdem", port=port, num_seats=3, num_bots=1,
                             start_stack=500)
        server.start()
        try:
            a = NetworkClient("127.0.0.1", port, "Alice", timeout=3.0)
            self.assertTrue(self._wait(lambda: a.state(), server))
            b = NetworkClient("127.0.0.1", port, "Bob", timeout=3.0)
            refused = self._wait(
                lambda: b.join_error is not None or not b.connected,
                server, timeout=4.0)
            self.assertTrue(refused, "over-cap join must be answered")
            self.assertIsNotNone(b.join_error)
            self.assertIn("full", b.join_error.lower())
            with server.lock:
                self.assertEqual(len(server.engine.players), 3)
            a.close()
            b.close()
        finally:
            server.stop()

    def test_illegal_action_sends_error_message(self):
        from net.client import NetworkClient
        from net.server import PokerServer

        port = self._free_port()
        server = PokerServer("holdem", port=port, num_seats=3, num_bots=1,
                             start_stack=500)
        server.start()
        try:
            guest = NetworkClient("127.0.0.1", port, "Guest", timeout=3.0)
            self.assertTrue(self._wait(lambda: guest.state(), server))
            guest.send("no_such_action")     # invalid kind -> engine rejects it
            self.assertTrue(self._wait(lambda: guest.last_error is not None,
                                       server, timeout=4.0),
                            "client should receive an error message")
            self.assertTrue(guest.last_error[1])
            # a follow-up out-of-turn action also answers with a message
            guest.last_error = None
            guest.send("fold")
            self.assertTrue(self._wait(lambda: guest.last_error is not None,
                                       server, timeout=4.0))
            guest.close()
        finally:
            server.stop()

    def test_server_bots_have_styles(self):
        from net.server import PokerServer
        port = self._free_port()
        server = PokerServer("holdem", port=port, num_seats=4, num_bots=2,
                             start_stack=500, difficulty="hard")
        try:
            bots = [p for p in server.engine.players if p.is_bot]
            self.assertEqual(len(bots), 2)
            self.assertTrue(all(p.style in STYLE_PRESETS for p in bots))
            self.assertEqual(set(server.brains), {p.id for p in bots})
        finally:
            server.stop()


class TestHistory(unittest.TestCase):
    def _sample_state(self, hand=3):
        return {
            "mode": "Texas Hold'em", "hand_number": hand,
            "blinds": [10, 20],
            "players": [
                {"id": "you", "name": "You", "stack": 1050},
                {"id": "bot1", "name": "Bot 1", "stack": 950},
            ],
            "results": [{"player_id": "you", "amount": 100,
                         "hand": "Two Pair", "split": False}],
            "log": [f"— Hand #{hand} —", "You wins 100"],
        }

    def test_build_entry_from_snapshot(self):
        from ui.history import build_history_entry
        entry = build_history_entry(self._sample_state())
        self.assertEqual(entry["mode"], "Texas Hold'em")
        self.assertEqual(entry["hand"], 3)
        self.assertEqual(entry["blinds"], [10, 20])
        self.assertEqual(entry["pot"], 100)
        self.assertEqual(entry["results"][0]["player"], "You")
        self.assertEqual(entry["results"][0]["hand"], "Two Pair")
        self.assertEqual(entry["stacks"], {"You": 1050, "Bot 1": 950})
        json.dumps(entry)

    def test_append_and_load_roundtrip(self):
        from ui.history import append_history, build_history_entry, load_history
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "history.jsonl"
            append_history(build_history_entry(self._sample_state(3)), path)
            append_history(build_history_entry(self._sample_state(4)), path)
            hands = load_history(limit=10, path=path)
            self.assertEqual([h["hand"] for h in hands], [3, 4])
            self.assertEqual(hands[0]["log"], ["— Hand #3 —", "You wins 100"])
            self.assertEqual(
                [h["hand"] for h in load_history(limit=1, path=path)], [4])

    def test_load_missing_or_broken_file_is_tolerated(self):
        from ui.history import load_history
        self.assertEqual(
            load_history(limit=5,
                         path=Path(tempfile.gettempdir()) / "no_such_hist.jsonl"),
            [])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            path.write_text("not json\n", encoding="utf-8")
            self.assertEqual(load_history(limit=5, path=path), [])


class TestSettings(unittest.TestCase):
    def test_new_settings_clamp(self):
        from ui.config import Settings
        s = Settings()
        s.difficulty = "wild"
        s.clamp()
        self.assertEqual(s.difficulty, "normal")
        s2 = Settings(tournament_blinds=True, difficulty="hard")
        s2.clamp()
        self.assertEqual((s2.tournament_blinds, s2.difficulty), (True, "hard"))


if __name__ == "__main__":
    unittest.main()
