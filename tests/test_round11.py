"""Round 11: master volume, check sound, bot barks, felt/card-back styles,
best-five showdown data, responsive panels, settings validation."""
from __future__ import annotations

import os
import random
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from engine.base import Event, Phase  # noqa: E402
from engine.barks import LINES, BarkDirector  # noqa: E402
from engine.local_conn import LocalConnection  # noqa: E402
from engine.players import Player  # noqa: E402
from gfx import theme  # noqa: E402
from gfx.table import panel_width_for  # noqa: E402
from ui.config import Settings  # noqa: E402


def _autoplay(mode_key: str, seed: int, max_ticks: int = 30000):
    """Drive an auto_human connection to the end of the current hand."""
    conn = LocalConnection(mode_key, num_players=4, seed=seed,
                           auto_human=True, blinds=(10, 20))
    for _ in range(max_ticks):
        conn.update(0.05)
        if conn.state()["over"]:
            return conn
    raise AssertionError(f"{mode_key}: hand never finished")


def _find_player(engine, pid: str) -> Player:
    return next(p for p in engine.players if p.id == pid)


class SettingsRound11(unittest.TestCase):
    def test_volume_clamped(self):
        s = Settings(volume=999)
        s.clamp()
        self.assertEqual(s.volume, 100)
        s.volume = -5
        s.clamp()
        self.assertEqual(s.volume, 0)
        s.volume = 55
        s.clamp()
        self.assertEqual(s.volume, 55)

    def test_style_keys_validated(self):
        s = Settings(felt_style="nope", card_back="also-nope")
        s.clamp()
        self.assertEqual(s.felt_style, "royale")
        self.assertEqual(s.card_back, "royale")
        s = Settings(felt_style="midnight", card_back="crimson")
        s.clamp()
        self.assertEqual(s.felt_style, "midnight")
        self.assertEqual(s.card_back, "crimson")

    def test_old_scale_config_migrates_to_film_money(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock

        import ui.config as cfg
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            with mock.patch.object(cfg, "CONFIG_PATH", path):
                path.write_text(json.dumps({"start_stack": 1000,
                                            "big_blind": 20}))
                s = cfg.load_settings()
                self.assertEqual((s.start_stack, s.big_blind),
                                 (1_000_000, 20_000))
                path.write_text(json.dumps({"start_stack": 2_500_000,
                                            "big_blind": 40_000}))
                s = cfg.load_settings()
                self.assertEqual((s.start_stack, s.big_blind),
                                 (2_500_000, 40_000))
                # a key missing from an old config keeps its new default
                path.write_text(json.dumps({"start_stack": 1000}))
                s = cfg.load_settings()
                self.assertEqual((s.start_stack, s.big_blind),
                                 (1_000_000, 20_000))
                path.write_text(json.dumps({"big_blind": 40}))
                s = cfg.load_settings()
                self.assertEqual((s.start_stack, s.big_blind),
                                 (1_000_000, 40_000))

    def test_fmt_short_is_exact(self):
        self.assertEqual([theme.fmt_short(n) for n in
                          (9_000, 20_000, 12_500, 12_345, 999_950,
                           1_000_000, 1_500_000, 1_234_000)],
                         ["9,000", "20K", "12.5K", "12,345", "999,950",
                          "1M", "1.5M", "1,234,000"])

    def test_money_breakdown_uses_film_values(self):
        self.assertEqual(theme.top_plaque(1_200_000), 1_000_000)
        self.assertEqual(theme.top_plaque(600_000), 500_000)
        self.assertEqual(theme.top_plaque(499_995), 0)
        self.assertEqual([n for _c, n in theme.chip_breakdown(130_505)],
                         [1, 1, 1, 1, 1])


class ThemeStyles(unittest.TestCase):
    def tearDown(self):
        theme.set_felt_style("royale")
        theme.set_card_back("royale")

    def test_felt_switch_recolors_palette(self):
        royale = tuple(theme.FELT_GREEN)
        theme.set_felt_style("emerald")
        self.assertEqual(theme.felt_style(), "emerald")
        self.assertEqual(tuple(theme.FELT_GREEN),
                         theme.FELT_STYLES["emerald"]["felt"])
        self.assertNotEqual(tuple(theme.FELT_GREEN), royale)
        theme.set_felt_style("nope")
        self.assertEqual(theme.felt_style(), "emerald")   # unknown keeps

    def test_card_back_switch(self):
        theme.set_card_back("crimson")
        self.assertEqual(theme.card_back_key(), "crimson")
        self.assertEqual(theme.active_card_back()["label"], "Ruby")
        theme.set_card_back("nope")
        self.assertEqual(theme.card_back_key(), "crimson")

    def test_catalogs_share_royale_defaults(self):
        self.assertEqual(theme.CARD_BACKS["royale"]["main"],
                         theme.CARD_BACK_MAIN)
        self.assertEqual(theme.FELT_STYLES["royale"]["felt"],
                         (12, 74, 70))


class SoundVolume(unittest.TestCase):
    def test_kit_volume_and_check_sound(self):
        from gfx.sound import SoundKit
        pygame.init()
        try:
            kit = SoundKit(enabled=True, volume=70)
            if not kit.ok:
                self.skipTest("no audio device available")
            self.assertIn("check", kit.sounds)
            kit.set_volume(30)
            self.assertAlmostEqual(kit.sounds["check"].get_volume(), 0.3,
                                   delta=0.02)   # mixer quantizes volume
            kit.set_volume(500)
            self.assertAlmostEqual(kit.sounds["check"].get_volume(), 1.0)
        finally:
            pygame.mixer.quit()
            pygame.quit()

    def test_music_volume_clamped(self):
        from gfx.sound import Music
        pygame.init()
        try:
            music = Music(enabled=False)
            music.set_volume(200)
            self.assertAlmostEqual(music.volume, 0.35, delta=0.005)
            music.set_volume(50)
            self.assertAlmostEqual(music.volume, 0.175, delta=0.005)
        finally:
            pygame.mixer.quit()
            pygame.quit()


class BestFive(unittest.TestCase):
    def _results_of(self, mode_key: str, seed: int):
        conn = _autoplay(mode_key, seed)
        return conn.engine, conn.engine.results

    def test_showdown_results_carry_best_five(self):
        engine, results = self._results_of("holdem", seed=11)
        self.assertTrue(results)
        showdown = [r for r in results if r.get("best_five")]
        self.assertTrue(showdown, "expected at least one showdown result")
        for r in showdown:
            codes = r["best_five"]
            self.assertEqual(len(codes), 5)
            self.assertEqual(len(set(codes)), 5)
            winner = _find_player(engine, r["player_id"])
            available = {c.code for c in winner.hole} \
                | {c.code for c in engine.board}
            self.assertTrue(set(codes) <= available,
                            f"{codes} not in {winner.hole}+{engine.board}")

    def test_omaha_best_five_uses_two_hole_three_board(self):
        engine, results = self._results_of("omaha", seed=5)
        showdown = [r for r in results if r.get("best_five")]
        self.assertTrue(showdown, "expected at least one showdown result")
        for r in showdown:
            codes = set(r["best_five"])
            winner = _find_player(engine, r["player_id"])
            from_hole = len(codes & {c.code for c in winner.hole})
            from_board = len(codes & {c.code for c in engine.board})
            self.assertEqual((from_hole, from_board), (2, 3),
                             f"omaha five must be 2 hole + 3 board: {codes}")

    def test_uncontested_results_have_no_best_five(self):
        engine, results = self._results_of("holdem", seed=23)
        for r in results:
            self.assertIn("best_five", r)
        for r in results:
            if not r.get("hand"):
                self.assertEqual(r["best_five"], [])


class Barks(unittest.TestCase):
    def setUp(self):
        import engine.barks as barks
        self._barks_mod = barks
        self._old_chance = barks.BARK_CHANCE
        barks.BARK_CHANCE = 1.0     # deterministic: every eligible event fires

    def tearDown(self):
        self._barks_mod.BARK_CHANCE = self._old_chance

    def _engine_with_bot(self):
        # stud deals straight to showdown; the engine object is all the
        # director needs (style-tagged bot + event list). Pin the style:
        # make_brain picks one at random.
        engine = LocalConnection("stud", num_players=2, auto_human=True,
                                 seed=3).engine
        engine.players[1].style = "Shark"
        return engine

    def test_all_in_bark_in_style_voice(self):
        engine = self._engine_with_bot()
        engine.events.append(Event(kind="all_in", player_id="bot1",
                                   amount=1000))
        director = BarkDirector(rng=random.Random(1))
        out = director.poll(engine)
        self.assertEqual(len(out), 1)
        pid, line = out[0]
        self.assertEqual(pid, "bot1")
        self.assertIn(line, LINES["all_in"]["Shark"])

    def test_cooldown_blocks_quick_repeat(self):
        engine = self._engine_with_bot()
        director = BarkDirector(rng=random.Random(1))
        engine.events.append(Event(kind="all_in", player_id="bot1",
                                   amount=1000))
        self.assertEqual(len(director.poll(engine)), 1)
        engine.hand_number += 1     # only one hand later: still cooling down
        engine.events.append(Event(kind="all_in", player_id="bot1",
                                   amount=1000))
        self.assertEqual(director.poll(engine), [])
        engine.hand_number += 1     # two hands later: eligible again
        engine.events.append(Event(kind="all_in", player_id="bot1",
                                   amount=1000))
        self.assertEqual(len(director.poll(engine)), 1)

    def test_humans_never_bark(self):
        engine = self._engine_with_bot()
        engine.events.append(Event(kind="all_in", player_id="you",
                                   amount=1000))
        director = BarkDirector(rng=random.Random(1))
        self.assertEqual(director.poll(engine), [])

    def test_small_win_does_not_bark(self):
        engine = self._engine_with_bot()
        engine.events.append(Event(kind="win", player_id="bot1", amount=40,
                                   text=""))
        director = BarkDirector(rng=random.Random(1))
        self.assertEqual(director.poll(engine), [])

    def test_disabled_director_is_silent(self):
        engine = self._engine_with_bot()
        engine.events.append(Event(kind="all_in", player_id="bot1",
                                   amount=1000))
        director = BarkDirector(enabled=False, rng=random.Random(1))
        self.assertEqual(director.poll(engine), [])


class LocalChat(unittest.TestCase):
    def test_human_chat_flows_to_snapshot(self):
        conn = LocalConnection("holdem", num_players=3, seed=1, barks=False)
        conn.send("chat", text="good luck")
        state = conn.state()
        self.assertEqual(state["chat"], ["You: good luck"])

    def test_chat_length_capped(self):
        conn = LocalConnection("holdem", num_players=3, seed=1, barks=False)
        conn.send("chat", text="x" * 300)
        self.assertEqual(conn.state()["chat"][0], "You: " + "x" * 140)

    def test_blank_chat_ignored(self):
        conn = LocalConnection("holdem", num_players=3, seed=1, barks=False)
        conn.send("chat", text="   ")
        self.assertEqual(conn.state()["chat"], [])

    def test_autoplay_never_barks(self):
        old_think = LocalConnection.BOT_THINK
        LocalConnection.BOT_THINK = 0.001
        try:
            conn = LocalConnection("holdem", num_players=4, seed=9,
                                   auto_human=True)
            for _ in range(4000):
                conn.update(0.05)
                if conn.state()["over"]:
                    break
            self.assertEqual(conn.chat, [])
        finally:
            LocalConnection.BOT_THINK = old_think


class ResponsivePanels(unittest.TestCase):
    def test_panel_width_curve(self):
        self.assertEqual(panel_width_for(1150), 250)
        self.assertEqual(panel_width_for(1920), 250)
        self.assertEqual(panel_width_for(950), 190)
        self.assertEqual(panel_width_for(600), 190)
        mid = panel_width_for(1050)
        self.assertTrue(190 < mid < 250)

    def test_renderer_area_reserves_panel_strip(self):
        pygame.init()
        pygame.display.set_mode((1000, 700))
        try:
            from gfx.cardart import ProgrammaticCardRenderer
            from gfx.table import TableRenderer
            table = TableRenderer(ProgrammaticCardRenderer(), (1000, 700))
            expected = panel_width_for(1000) + 20
            self.assertEqual(table.sidebar_w, expected)
            self.assertEqual(table.area.w, 1000 - expected)
            # the chat panel docks under the log panel at the same width
            self.assertEqual(table.log_panel_rect().w,
                             table.chat_panel_rect().w)
            self.assertEqual(table.chat_panel_rect().y,
                             table.log_panel_rect().bottom + 8)
        finally:
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
