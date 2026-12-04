"""GUI guards: hidden bar widgets never receive clicks, a stale raise target
never survives into a new turn, destructive taps need a second press, and the
action log / hint pill read the state correctly."""
from __future__ import annotations

import os
import time
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from engine.local_conn import LocalConnection  # noqa: E402
from gfx import theme  # noqa: E402
from gfx.table import TableRenderer  # noqa: E402
from ui.app import App  # noqa: E402
from ui.config import Settings  # noqa: E402
from ui.game_screen import CLICK_CARRY_S, GameScreen  # noqa: E402


class _Stub:
    """Connection stub: fixed snapshot, records what the screen sends."""

    def __init__(self, state):
        self._state = state
        self.sent = []

    def state(self):
        return self._state

    def send(self, kind, amount=0, keep=(), text=None):
        self.sent.append(kind)

    def update(self, dt):
        pass


def _down(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": pos, "button": 1})


class GuiGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ui.history as ui_history
        import ui.stats as ui_stats
        from pathlib import Path
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        ui_stats.STATS_PATH = tmp / "stats.json"      # keep test hands out of
        ui_history.HISTORY_PATH = tmp / "history.jsonl"   # the real files
        cls.app = App(settings=Settings(sound=False, music=False,
                                        animations="off", hints=True))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def _screen(self, conn, **kw):
        screen = GameScreen(self.app, conn, **kw)
        self.app.screens = [screen]
        return screen

    def _play_until(self, conn, screen, cond, limit=600):
        for _ in range(limit):
            screen.update(0.02)
            screen.draw(self.app.screen)
            if cond(conn.state()):
                return True
        return False

    def test_event_window_is_the_live_window(self):
        """pygame fills event.window from a raw pointer to the _sdl2 Window
        object; App must keep that object alive or events read freed memory."""
        import gc
        win = self.app._window()
        self.assertIs(self.app._window(), win)     # created once, reused
        gc.collect()
        junk = [bytearray(48) for _ in range(20000)]   # reuse any freed blocks
        size = self.app.screen.get_size()
        pygame.event.clear()
        pygame.display.set_mode((size[0] + 10, size[1] + 10), pygame.RESIZABLE)
        events = [e for e in pygame.event.get() if hasattr(e, "window")]
        pygame.display.set_mode(size, pygame.RESIZABLE)
        self.app.screen = pygame.display.get_surface()
        del junk
        self.assertTrue(events, "a resize should emit window events")
        for e in events:
            self.assertIs(e.window, win)

    # ---- ghost clicks ----

    def test_stand_pat_button_never_folds(self):
        LocalConnection.BOT_THINK = 0.0
        conn = LocalConnection("draw", human_name="T", num_players=3, seed=4)
        screen = self._screen(conn)

        def check_or_call(st):
            leg = st.get("legal")
            if st["actor_id"] == st["viewer_id"] and leg:
                conn.send("check") if leg["can_check"] \
                    else conn.send("call", leg["to_call"])
            return st["actor_id"] == st["viewer_id"] and st["can_discard"]

        self.assertTrue(self._play_until(conn, screen, check_or_call))
        # the leftmost 104 px of "Stand pat" used to hit the hidden Fold
        # button: EngineError "cannot act in phase DISCARD"
        pos = (screen.replace_btn.rect.x + 20, screen.replace_btn.rect.centery)
        screen.handle_event(_down(pos))
        self.assertNotEqual(conn.state()["phase"], "discard")

    def test_stray_discard_not_sent_outside_the_draw_phase(self):
        conn = _Stub({"hand_number": 1, "street": "preflop", "over": False,
                      "actor_id": "you", "viewer_id": "you", "mau": None,
                      "can_discard": False, "players": [],
                      "legal": {"can_check": False, "can_call": True,
                                "to_call": 20, "can_raise": False,
                                "min_raise_to": 0, "max_raise_to": 0}})
        screen = self._screen(conn)
        screen._layout_bar(*self.app.size)
        screen.handle_event(_down(screen.buttons["check"].rect.center))
        self.assertEqual(conn.sent, ["call"])      # no extra "discard"

    # ---- raise target ----

    def test_raise_target_resets_when_the_turn_starts(self):
        LocalConnection.BOT_THINK = 0.0
        conn = LocalConnection("holdem", human_name="T", num_players=3, seed=4)
        screen = self._screen(conn)
        mine = lambda st: st["actor_id"] == st["viewer_id"] and st.get("legal")
        self.assertTrue(self._play_until(conn, screen, mine))
        screen.raise_amount = 777
        st = conn.state()
        conn.send("call", st["legal"]["to_call"])
        # frames where it is not my turn, then my next turn (or the hand ends)
        self.assertTrue(self._play_until(
            conn, screen, lambda s: mine(s) or s["over"]))
        self.assertEqual(screen.raise_amount, 0)

    # ---- two-step guards ----

    def test_fold_with_a_free_check_needs_a_second_press(self):
        conn = _Stub({"legal": {"can_check": True, "can_call": False,
                                "to_call": 0, "can_raise": True}})
        screen = self._screen(conn)
        screen._fold()
        self.assertEqual(conn.sent, [])
        screen._fold()
        self.assertEqual(conn.sent, ["fold"])
        # facing a bet a single press folds
        conn._state = {"legal": {"can_check": False, "can_call": True,
                                 "to_call": 20, "can_raise": True}}
        screen._fold()
        self.assertEqual(conn.sent, ["fold", "fold"])

    def test_fold_without_a_decision_is_ignored(self):
        conn = _Stub({"legal": None})
        self._screen(conn)._fold()
        self.assertEqual(conn.sent, [])

    def test_leave_needs_confirmation_on_a_live_table_only(self):
        conn = _Stub({"game_over": False})
        screen = self._screen(conn)
        self.assertTrue(screen._leave_guarded())    # first Esc arms
        self.assertFalse(screen._leave_guarded())   # second leaves
        conn._state = {"game_over": True}
        screen._leave_until = 0.0
        self.assertFalse(screen._leave_guarded())   # finished: no friction

    def test_double_click_spill_is_swallowed(self):
        state = {"hand_number": 2, "street": "preflop", "over": False,
                 "actor_id": "you", "viewer_id": "you", "can_discard": False}
        screen = self._screen(_Stub(state))
        old_key = (1, "river", True, False, False)      # "Next hand" bar
        screen._last_bar_click = (time.monotonic(), (60, 720), old_key)
        self.assertTrue(screen._is_click_spill((70, 722), state))
        screen._last_bar_click = (time.monotonic() - CLICK_CARRY_S - 0.1,
                                  (60, 720), old_key)
        self.assertFalse(screen._is_click_spill((70, 722), state))
        screen._last_bar_click = (time.monotonic(), (60, 720),
                                  screen._bar_key(state))
        self.assertFalse(screen._is_click_spill((70, 722), state))  # same bar

    # ---- readouts ----

    def test_log_colors_follow_the_action(self):
        c = TableRenderer.log_color
        self.assertEqual(c("Vesper folded"), theme.ACTION_COLORS["fold"])
        self.assertEqual(c("Vesper called 20"), theme.ACTION_COLORS["call"])
        self.assertEqual(c("Vesper raised to 60"), theme.ACTION_COLORS["raise"])
        self.assertEqual(c("Mr. White is all-in (900)"),
                         theme.ACTION_COLORS["all_in"])
        self.assertEqual(c("Hero wins 120", you="Hero"), theme.GOOD)
        self.assertEqual(c("Vesper wins 120", you="Hero"), theme.WINNER_GLOW)
        self.assertEqual(c("Flop dealt"), theme.TEXT)
        self.assertEqual(c("Le Chiffre posts blind 10"), theme.TEXT_DIM)
        # a player called Calloway must not read as a call
        self.assertEqual(c("Calloway posts blind 10"), theme.TEXT_DIM)

    def test_hint_shows_pot_odds_when_facing_a_bet(self):
        conn = _Stub({})
        screen = self._screen(conn)
        state = {"over": False, "mode": "Texas Hold'em", "viewer_id": "you",
                 "viewer_hole": ["Ah", "Kd"], "board": [], "pot": 30,
                 "players": [{"id": "you", "stack": 980}],
                 "legal": {"to_call": 20}}
        self.assertEqual(screen._hint_label(state),
                         "Pot odds 1.5 : 1  ·  need 40%")
        # a short stack only risks what it has
        state["players"][0]["stack"] = 10
        self.assertEqual(screen._hint_label(state),
                         "Pot odds 3.0 : 1  ·  need 25%")
        state["legal"] = None
        self.assertIsNone(screen._hint_label(state))


if __name__ == "__main__":
    unittest.main()
