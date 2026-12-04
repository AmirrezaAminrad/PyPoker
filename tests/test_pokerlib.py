import unittest

from pokerlib import Card, Deck, ParseError, Rank, Suit, evaluate, evaluate_omaha, hand_name


def c(*codes):
    return [Card.parse(s) for s in codes]


class TestCard(unittest.TestCase):
    def test_parse_roundtrip(self):
        card = Card.parse("As")
        self.assertEqual((card.rank, card.suit), (Rank.ACE, Suit.SPADES))
        self.assertEqual(Card.parse(card.code), card)

    def test_parse_errors(self):
        for bad in ("Asx", "Zs", "1x", "Axx", ""):
            with self.assertRaises(ParseError):
                Card.parse(bad)

    def test_ordering(self):
        self.assertLess(Card.parse("2c"), Card.parse("As"))
        self.assertLess(Card.parse("Ah"), Card.parse("As"))  # same rank, hearts < spades
        self.assertEqual(Card.parse("Kh"), Card.parse("kh").__class__(Rank.KING, Suit.HEARTS))

    def test_symbols(self):
        self.assertEqual(Card.parse("Th").rank.short, "T")
        self.assertEqual(Card.parse("Th").rank.symbol, "10")
        self.assertTrue(Card.parse("Ad").suit.is_red)
        self.assertFalse(Card.parse("Ac").suit.is_red)


class TestDeck(unittest.TestCase):
    def test_deck_is_52_unique(self):
        deck = Deck(seed=42)
        self.assertEqual(len(deck), 52)
        seen = set()
        for _ in range(52):
            (card,) = deck.deal()
            self.assertNotIn(card, seen)
            seen.add(card)

    def test_seeded_reproducible(self):
        a = Deck(seed=7)
        b = Deck(seed=7)
        self.assertEqual(a.deal(5), b.deal(5))

    def test_overdeal_raises(self):
        deck = Deck()
        deck.deal(50)
        with self.assertRaises(ValueError):
            deck.deal(3)

    def test_round_robin_deal(self):
        from pokerlib.deck import deal_to
        hands = deal_to(3, Deck(seed=1), 2)
        self.assertEqual([len(h) for h in hands], [2, 2, 2])
        all_cards = [x for h in hands for x in h]
        self.assertEqual(len(set(all_cards)), 6)


class TestEvaluator(unittest.TestCase):
    def test_categories(self):
        cases = {
            ("As", "Ks", "Qs", "Js", "Ts"): "Straight Flush",
            ("Ah", "As", "Ad", "Ac", "2s"): "Four of a Kind",
            ("Kh", "Ks", "Kd", "2c", "2s"): "Full House",
            ("2h", "6h", "9h", "Jh", "Kh"): "Flush",
            ("5h", "4s", "3d", "2c", "Ac"): "Straight",  # wheel
            ("9h", "8s", "7d", "6c", "5s"): "Straight",
            ("Ah", "As", "Ad", "Kc", "Qs"): "Three of a Kind",
            ("Ah", "As", "Kd", "Kc", "2s"): "Two Pair",
            ("Ah", "As", "Kd", "7c", "2s"): "Pair",
            ("Ah", "Js", "9d", "7c", "2s"): "High Card",
        }
        for codes, expected in cases.items():
            self.assertEqual(hand_name(c(*codes)), expected, codes)

    def test_wheel_is_lowest_straight(self):
        wheel = evaluate(c("5h", "4s", "3d", "2c", "Ac"))
        six_high = evaluate(c("6h", "5s", "4d", "3c", "2s"))
        self.assertLess(wheel.score, six_high.score)

    def test_best_of_seven(self):
        result = evaluate(c("As", "Ks", "Qs", "Js", "Ts", "2h", "3d"))
        self.assertEqual(result.category_name, "Straight Flush")
        self.assertEqual(len(result.cards), 5)

    def test_board_plays(self):
        # community straight beats player's pair
        board = c("5h", "6s", "7d", "8c", "9s")
        p1 = evaluate(board + c("Ah", "Ad"))
        p2 = evaluate(board + c("2h", "2d"))
        self.assertEqual(p1.score, p2.score)  # board plays for both

    def test_kicker_order(self):
        a = evaluate(c("Ah", "As", "Kd", "Qc", "2s"))
        b = evaluate(c("Ah", "As", "Kd", "Jc", "3s"))
        self.assertGreater(a.score, b.score)

    def test_duplicates_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(c("As", "As", "2c", "3d", "4h"))

    def test_omaha_uses_exactly_two_hole(self):
        # Royal flush is possible only if exactly 2 hole cards are used (AsKs + QJT board).
        hole = c("As", "Ks", "2h", "3d")
        board = c("Qs", "Js", "Ts", "4c", "5d")
        self.assertEqual(evaluate_omaha(hole, board).category_name, "Straight Flush")

    def test_omaha_ignores_three_hole_combo(self):
        # As Ks Qh Jh with board Ts would be a straight only if 3 hole cards were allowed.
        hole = c("As", "Ks", "Qh", "Jh")
        board = c("Ts", "9s", "2d", "4c", "5d")
        result = evaluate_omaha(hole, board)
        self.assertLess(result.category, 4)  # no straight possible under Omaha rules

    def test_omaha_rejects_wrong_counts(self):
        with self.assertRaises(ValueError):
            evaluate_omaha(c("As", "Ks", "Qh"), c("Ts", "9s", "2d"))
        with self.assertRaises(ValueError):
            evaluate_omaha(c("As", "Ks", "Qh", "Jh"), c("Ts", "9s"))


if __name__ == "__main__":
    unittest.main()
