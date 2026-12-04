import unittest

from engine import (ActionKind, EngineError, HoldemEngine, OmahaEngine,
                    FiveCardDrawEngine, StudShowdownEngine, Player, build_pots)


def make_players(n=3, stack=1000):
    return [Player(id=f"p{i}", name=f"P{i}", stack=stack) for i in range(n)]


def play_hand_random(engine, rng):
    """Drive a hand to completion with random legal actions."""
    import random
    engine.start_hand()
    guard = 0
    while engine.phase.name in ("BETTING", "DISCARD") and guard < 1000:
        guard += 1
        if engine.phase.name == "DISCARD":
            p = engine.players[engine.actor]
            keep = rng.sample(range(len(p.hole)), rng.randint(0, 5))
            engine.discard(tuple(sorted(keep)))
            continue
        legal = engine.legal_actions()
        roll = rng.random()
        if roll < 0.15:
            engine.act(ActionKind.FOLD)
        elif legal.can_check and roll < 0.5:
            engine.act(ActionKind.CHECK)
        elif legal.can_call and roll < 0.7:
            engine.act(ActionKind.CALL)
        elif legal.can_raise and roll < 0.9:
            amount = rng.randint(legal.min_raise_to, legal.max_raise_to)
            engine.act(ActionKind.RAISE, amount)
        elif legal.can_raise:
            engine.act(ActionKind.ALL_IN)
        else:
            engine.act(ActionKind.FOLD)
    return guard


class TestHoldem(unittest.TestCase):
    def test_blinds_posted(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20))
        eng.start_hand()
        self.assertEqual(eng.players[1].total_committed, 10)
        self.assertEqual(eng.players[2].total_committed, 20)
        self.assertEqual(eng.total_pot(), 30)
        self.assertEqual(eng.actor, 0)  # UTG

    def test_fold_around_awards_blinds(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20))
        eng.start_hand()
        eng.act(ActionKind.FOLD)   # UTG
        eng.act(ActionKind.FOLD)   # SB
        # BB wins uncontested
        self.assertEqual(eng.phase.name, "HAND_OVER")
        self.assertEqual(eng.players[2].stack, 1000 + 10)

    def test_call_bets_and_river_showdown(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20))
        eng.start_hand()
        eng.act(ActionKind.CALL)      # p0 calls 20
        eng.act(ActionKind.CALL)      # p1 calls 10 more
        eng.act(ActionKind.CHECK)     # BB checks
        self.assertEqual(eng.total_pot(), 60)
        # flop
        eng.act(ActionKind.CHECK)
        eng.act(ActionKind.CHECK)
        eng.act(ActionKind.CHECK)
        # turn
        eng.act(ActionKind.CHECK)
        eng.act(ActionKind.CHECK)
        eng.act(ActionKind.CHECK)
        # river
        eng.act(ActionKind.CHECK)
        eng.act(ActionKind.CHECK)
        eng.act(ActionKind.CHECK)
        self.assertEqual(eng.phase.name, "HAND_OVER")
        # board: 5 community cards dealt
        self.assertEqual(len(eng.board), 5)
        # chips conserved
        self.assertEqual(sum(p.stack for p in eng.players), 3000)

    def test_raise_reopens_action(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20))
        eng.start_hand()
        eng.act(ActionKind.RAISE, 60)   # p0 raises to 60
        eng.act(ActionKind.RAISE, 150)  # p1 re-raises to 150
        legal = eng.legal_actions()
        self.assertEqual(legal.to_call, 150 - 20)
        self.assertEqual(legal.min_raise_to, 150 + 90)  # min raise = size of last raise

    def test_all_in_short_call_creates_side_pot(self):
        eng = HoldemEngine(make_players(3, stack=1000), blinds=(10, 20))
        eng.players[2].stack = 50   # BB short
        eng.start_hand()
        eng.act(ActionKind.ALL_IN)  # p0 all-in 1000
        eng.act(ActionKind.FOLD)    # p1
        eng.act(ActionKind.ALL_IN)  # BB all-in 50
        self.assertEqual(eng.phase.name, "HAND_OVER")
        pots, returned = build_pots(eng.players)
        # main pot: p0's 50 + p1's SB 10 + p2's 50 = 110; p0's other 950 uncalled -> returned
        self.assertEqual(sum(pot.amount for pot in pots), 110)
        # chips fully conserved (total is 2050 because p2 started with only 50);
        # the pot (110) plus the 950 return were paid out
        self.assertEqual(sum(p.stack for p in eng.players), 2050)
        results_total = sum(r["amount"] for r in eng.results)
        self.assertEqual(results_total, 110)  # pot winnings; the 950 return is an event, not a result

    def test_side_pot_eligibility(self):
        a, b, c = make_players(3, stack=1000)
        a.total_committed, b.total_committed, c.total_committed = 100, 300, 700
        a.stack = b.stack = c.stack = 0
        a.status = b.status = c.status = __import__("engine").SeatStatus.ALL_IN
        pots, returned = build_pots([a, b, c])
        # layer 100: all three -> 300; layer 300: b,c -> 400.
        # c's 400 above b's 300 is uncalled -> returned to c, not in a pot.
        self.assertEqual([p.amount for p in pots], [300, 400])
        self.assertEqual(len(pots[0].eligible), 3)
        self.assertEqual(pots[1].eligible, {"p1", "p2"})
        self.assertEqual(returned, {"p2": 400})

    def test_chip_conservation_random_games(self):
        import random
        rng = random.Random(123)
        for mode in (HoldemEngine, OmahaEngine, FiveCardDrawEngine, StudShowdownEngine):
            for _ in range(30):
                players = make_players(rng.randint(2, 6))
                total_before = sum(p.stack for p in players)
                eng = mode(players, blinds=(10, 20), seed=rng.randint(0, 10**9))
                eng.log_events = False
                try:
                    play_hand_random(eng, rng)
                except EngineError as e:
                    self.fail(f"{mode.__name__} raised EngineError: {e}")
                total_after = sum(p.stack for p in players)
                self.assertEqual(
                    total_before, total_after,
                    f"{mode.__name__} lost chips: before={total_before} after={total_after}")

    def test_omaha_hole_is_four_cards(self):
        eng = OmahaEngine(make_players(2), blinds=(10, 20))
        eng.start_hand()
        self.assertEqual(len(eng.players[0].hole), 4)

    def test_draw_phase(self):
        eng = FiveCardDrawEngine(make_players(2), blinds=(10, 20))
        eng.start_hand()
        eng.act(ActionKind.CALL)
        eng.act(ActionKind.CHECK)
        self.assertEqual(eng.phase.name, "DISCARD")
        hole_before = list(eng.players[0].hole)
        eng.discard((0, 1, 2))  # keep 2 cards
        self.assertEqual(len(eng.players[0].hole), 5)
        # the two kept cards must be unchanged; the rest replaced
        self.assertEqual(eng.players[0].hole[:2], hole_before[:2])
        self.assertEqual(eng.phase.name, "DISCARD")  # waiting on other player
        eng.act(ActionKind.DRAW)  # stand pat
        self.assertEqual(eng.phase.name, "BETTING")

    def test_stud_showdown_no_betting(self):
        eng = StudShowdownEngine(make_players(3))
        eng.start_hand()
        self.assertEqual(eng.phase.name, "HAND_OVER")
        self.assertEqual(len(eng.players[0].hole), 5)
        self.assertEqual(sum(p.stack for p in eng.players), 3000)

    def test_button_rotates(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20))
        eng.start_hand()
        first_button = eng.button
        eng.act(ActionKind.FOLD)
        eng.act(ActionKind.FOLD)
        eng.start_hand()
        self.assertNotEqual(eng.button, first_button)

    def _fold_around(self, eng):
        """Fold every actor until the hand ends (uncontested win)."""
        guard = 0
        while eng.phase.name == "BETTING" and guard < 20:
            guard += 1
            eng.act(ActionKind.FOLD)


class TestBlindRotation(unittest.TestCase):
    def test_blinds_follow_button(self):
        eng = HoldemEngine(make_players(4), blinds=(10, 20))
        for hand in range(4):
            eng.start_hand()
            btn = eng.button
            sb = next(p for p in eng.players if p.total_committed == 10)
            bb = next(p for p in eng.players if p.total_committed == 20)
            self.assertEqual(
                sb.seat, (btn + 1) % 4,
                f"hand {hand + 1}: SB seat {sb.seat} not left of button {btn}")
            self.assertEqual(
                bb.seat, (btn + 2) % 4,
                f"hand {hand + 1}: BB seat {bb.seat} not two left of button {btn}")
            self.assertEqual(eng.players[(btn + 3) % 4].total_committed, 0)
            TestHoldem()._fold_around(eng)
            self.assertEqual(eng.phase.name, "HAND_OVER")

    def test_heads_up_blinds_alternate(self):
        eng = HoldemEngine(make_players(2), blinds=(10, 20))
        for hand in range(4):
            eng.start_hand()
            btn = eng.button
            other = 1 - btn
            # Heads-up: the button posts the small blind.
            self.assertEqual(eng.players[btn].total_committed, 10,
                             f"hand {hand + 1}: button should post SB")
            self.assertEqual(eng.players[other].total_committed, 20,
                             f"hand {hand + 1}: non-button should post BB")
            self.assertEqual(eng.actor, btn)  # button/SB acts first preflop
            eng.act(ActionKind.FOLD)  # SB folds, BB wins uncontested
            self.assertEqual(eng.phase.name, "HAND_OVER")

    def test_button_skips_busted_players(self):
        players = make_players(3)
        players[1].stack = 0
        players[1].status = __import__("engine").SeatStatus.OUT
        eng = HoldemEngine(players, blinds=(10, 20))
        eng.start_hand()
        self.assertIn(eng.button, (0, 2))
        sb = next(p for p in eng.players if p.total_committed == 10)
        self.assertIn(sb.seat, (0, 2))


class TestRunout(unittest.TestCase):
    def test_all_in_runout_deals_full_board(self):
        eng = HoldemEngine(make_players(2), blinds=(10, 20))
        eng.start_hand()
        eng.act(ActionKind.ALL_IN)  # button/SB shoves
        eng.act(ActionKind.CALL)    # BB calls all-in
        self.assertEqual(eng.phase.name, "HAND_OVER")
        self.assertEqual(len(eng.board), 5, "runout must produce a full 5-card board")
        self.assertEqual(sum(p.stack for p in eng.players), 2000)

    def test_all_in_runout_omaha(self):
        eng = OmahaEngine(make_players(2), blinds=(10, 20))
        eng.start_hand()
        eng.act(ActionKind.ALL_IN)
        eng.act(ActionKind.CALL)
        self.assertEqual(len(eng.board), 5)

    def test_all_in_after_flop_runout(self):
        eng = HoldemEngine(make_players(3), blinds=(10, 20))
        eng.start_hand()
        eng.act(ActionKind.CALL)
        eng.act(ActionKind.CALL)
        eng.act(ActionKind.CHECK)      # flop
        eng.act(ActionKind.ALL_IN)     # first to act postflop shoves
        eng.act(ActionKind.CALL)
        eng.act(ActionKind.FOLD)
        self.assertEqual(eng.phase.name, "HAND_OVER")
        self.assertEqual(len(eng.board), 5)


if __name__ == "__main__":
    unittest.main()
