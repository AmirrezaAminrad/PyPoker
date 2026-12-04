"""Visual QA captures for the polished UI: static screens + table states.

Usage:
    python tools/qa_look.py [--shots-dir qa/shots]

Captures look_menu / look_settings / look_help / look_history plus the
layout-critical table states: your-turn action bar, 2p/6p/9p betting,
holdem/omaha/draw showdowns (best-five emphasis), the draw discard UI and
the felt/card-back variants. Exit 0 when every capture was produced.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

_settle = 110          # frames to let deal/showdown animations finish
_failures: list[str] = []


def _frame(screen, app, n: int = 1, dt: float = 1 / 60) -> None:
    for _ in range(n):
        screen.update(dt)
        screen.draw(app.screen)
        pygame.display.flip()


def _save(app, shots_dir: Path, name: str) -> None:
    path = shots_dir / name
    pygame.image.save(app.screen, str(path))
    print(f"  wrote {path.name}")


def _with_connection(shots_dir: Path, name: str, mode: str, num_players: int,
                     stop, settle: int = 0, timeout: float = 25.0,
                     auto_human: bool = True, seed: int = 42,
                     bot_think: float = 0.05,
                     auto_new_hand: float = 0.4,
                     player_name: str | None = None,
                     size: tuple[int, int] | None = None,
                     anim: str = "fast", start_stack: int = 1_000_000,
                     blinds: tuple[int, int] = (10_000, 20_000),
                     felt: str = "royale", back: str = "royale") -> None:
    """Run a scenario until stop(state) is truthy, settle, then capture.
    A JSON state dump is saved beside the PNG for debugging."""
    from engine.local_conn import LocalConnection
    from ui.app import App
    from ui.config import Settings
    from ui.game_screen import GameScreen

    LocalConnection.BOT_THINK = bot_think
    LocalConnection.AUTO_NEW_HAND = auto_new_hand
    app = App(settings=Settings(sound=False, music=False, animations=anim,
                                hints=True, felt_style=felt,
                                card_back=back),
              demo=True)
    if size:
        app.refit_to(size)
    conn = LocalConnection(mode,
                           human_name=player_name or f"Demo-{mode}",
                           num_players=num_players, blinds=blinds,
                           start_stack=start_stack, auto_human=auto_human,
                           seed=seed)
    screen = GameScreen(app, conn)
    app.screens = [screen]
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            _frame(screen, app)
            state = conn.state()
            if state and stop(state):
                break
        else:
            _failures.append(f"{name}: stop condition never met")
        _frame(screen, app, settle)
        _save(app, shots_dir, name)
        state = conn.state()
        if state:
            brief = {k: state[k] for k in
                     ("phase", "over", "actor_id", "viewer_id", "pot", "street")}
            brief["players"] = [{k: p[k] for k in
                                 ("name", "cards", "bet", "status")}
                                for p in state["players"]]
            (shots_dir / name).with_suffix(".json").write_text(
                json.dumps(brief, indent=1))
    finally:
        app.pop_screen()
        pygame.quit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots-dir", default=str(ROOT / "qa" / "shots"))
    args = parser.parse_args()
    shots_dir = Path(args.shots_dir)
    shots_dir.mkdir(parents=True, exist_ok=True)

    # ---- static screens ----
    from ui.app import App
    from ui.config import Settings
    from ui.help import HelpScreen
    from ui.menu import MenuScreen
    from ui.settings import SettingsScreen

    print("capturing static screens")
    # menu / game-over footers read all-time stats: capture against a seeded
    # file so the shots never show (or touch) the player's real stats.json
    import ui.stats as stats_mod
    stats_mod.STATS_PATH = shots_dir / "seed_stats.json"
    stats_mod.save_stats(stats_mod.Stats(hands=148, wins=37,
                                         biggest_pot=2_460_000, games_won=3))
    app = App(settings=Settings(sound=False, music=False, animations="fast", hints=True))
    app.screens = [MenuScreen(app)]
    app.current().draw(app.screen)
    _save(app, shots_dir, "look_menu.png")

    app.screens.append(SettingsScreen(app))
    app.current().draw(app.screen)
    _save(app, shots_dir, "look_settings.png")
    app.pop_screen()

    app.screens.append(HelpScreen(app))
    app.current().draw(app.screen)
    _save(app, shots_dir, "look_help.png")
    app.pop_screen()

    # hand-history screen against a seeded file (the real history file is
    # never touched: the module path is swapped out for the capture)
    import ui.history as history_mod
    from ui.history_screen import HistoryScreen

    seed = []
    modes = ["Texas Hold'em", "Omaha", "Five-Card Draw", "Texas Hold'em"]
    hands = ["Two Pair, Kings & Nines", "Flush, Ace high",
             "Pair of Sevens", "Straight to Ten"]
    for i in range(4):
        seed.append({
            "ts": f"2026-09-26 21:0{i}:11", "mode": modes[i],
            "hand": 10 + i, "blinds": [10_000, 20_000],
            "pot": (340 + 137 * i) * 1000,
            "results": [{"player": "Bot 2" if i % 2 else "You",
                         "amount": (340 + 137 * i) * 1000, "hand": hands[i],
                         "split": i == 2}],
            "stacks": {"You": (1180 + i * 60) * 1000, "Bot 1": 900_000,
                       "Bot 2": 840_000, "Bot 3": 1_060_000},
            "log": [f"— Hand #{10 + i} —", "You raised to 80,000",
                    "Bot 2 called 80,000", "Bot 1 folded",
                    f"Bot 2 wins {(340 + 137 * i) * 1000:,} ({hands[i]})"],
        })
    seed[2]["results"] = [
        {"player": "You", "amount": 240_000, "hand": hands[2], "split": True},
        {"player": "Bot 3", "amount": 241_000, "hand": hands[2], "split": True},
    ]
    hist_path = shots_dir / "seed_history.jsonl"
    hist_path.write_text("\n".join(json.dumps(r) for r in seed),
                         encoding="utf-8")
    real_path = history_mod.HISTORY_PATH
    history_mod.HISTORY_PATH = hist_path
    app.screens.append(HistoryScreen(app))
    app.current().draw(app.screen)
    _save(app, shots_dir, "look_history.png")
    app.pop_screen()
    history_mod.HISTORY_PATH = real_path

    # the maximized-desktop canvas: proves the re-anchored layouts + the
    # on_resize refit chain
    app.refit_to((1920, 1031))
    app.current().draw(app.screen)
    _save(app, shots_dir, "look_menu_wide.png")
    app.pop_screen()
    pygame.quit()

    # ---- your turn: docked action bar + status pill + hint ----
    print("capturing table states")
    _with_connection(
        shots_dir, "look_bar_your_turn.png", "holdem", 3,
        stop=lambda s: s["actor_id"] == s["viewer_id"] and s.get("legal")
        and not s["over"],
        settle=50, auto_human=False, seed=4)
    # narrow window: presets park off-screen instead of hitting the slider
    _with_connection(
        shots_dir, "look_bar_narrow.png", "holdem", 3,
        stop=lambda s: s["actor_id"] == s["viewer_id"] and s.get("legal")
        and not s["over"],
        settle=50, auto_human=False, seed=4, size=(1000, 700))

    # ---- betting layouts: freeze bot thinking so the actor never acts and
    # the waiting pill / bet pills stay put for the capture
    def betting(state):
        return state["phase"] == "betting" and not state["over"] \
            and state["actor_id"] != state["viewer_id"]

    # heads-up: the button acts first, so accept either actor — the frozen
    # bot keeps whatever state we catch stable for the capture
    _with_connection(shots_dir, "look_holdem_2p_betting.png", "holdem", 2,
                     stop=lambda s: s["phase"] == "betting" and not s["over"]
                     and any("Hole cards dealt" in ln for ln in s["log"]),
                     settle=60, bot_think=999)
    # long player name proves the nameplate clamp (max TextInput = 24 chars)
    _with_connection(shots_dir, "look_longname_betting.png", "holdem", 6,
                     stop=betting, settle=60, bot_think=999,
                     player_name="Bartholomew-von-Clipsalot")
    _with_connection(shots_dir, "look_holdem_6p_betting.png", "holdem", 6,
                     stop=betting, settle=60, bot_think=999)
    # full 9-seat table: the layout-pressure case, at the design size and at
    # the maximized desktop canvas the game actually renders at
    _with_connection(shots_dir, "look_holdem_9p_betting.png", "holdem", 9,
                     stop=betting, settle=60, bot_think=999)
    _with_connection(shots_dir, "look_holdem_9p_betting_wide.png", "holdem", 9,
                     stop=betting, settle=60, bot_think=999, size=(1920, 1031))
    # plaques: 10M stacks + big blinds put red 500,000 bets and a blue
    # 1,000,000 pot on the felt (animations off: static rows, and the pot
    # total displays instantly)
    _with_connection(shots_dir, "look_plaques_betting.png", "holdem", 6,
                     stop=lambda s: s["pot"] >= 1_000_000, settle=30,
                     start_stack=10_000_000, blinds=(250_000, 500_000),
                     anim="off")
    # discard UI: auto-play must stay on (the viewer has to call first), so
    # capture the first can_discard frame with zero settle before the
    # auto-viewer exchanges cards; animations are off so no deal/chip
    # in-flight overlays pollute the layout shot
    _with_connection(shots_dir, "look_draw_discard.png", "draw", 6,
                     stop=lambda s: bool(s.get("can_discard")), settle=0,
                     anim="off")

    # ---- showdowns: adaptive hole-card rows + results pill in the top band
    # (auto_new_hand frozen so the over-state persists through the settle)
    _with_connection(shots_dir, "look_holdem_showdown.png", "holdem", 5,
                     stop=lambda s: s["over"], settle=_settle,
                     auto_new_hand=999)
    _with_connection(shots_dir, "look_omaha_showdown.png", "omaha", 4,
                     stop=lambda s: s["over"], settle=_settle,
                     auto_new_hand=999)
    _with_connection(shots_dir, "look_draw_showdown.png", "draw", 6,
                     stop=lambda s: s["over"], settle=_settle,
                     auto_new_hand=999)

    # ---- felt + card-back variants (each App re-applies its settings, so
    # the surrounding captures stay Royale) ----
    print("capturing table style variants")
    _with_connection(shots_dir, "look_felt_emerald.png", "holdem", 6,
                     stop=betting, settle=60, bot_think=999,
                     felt="emerald", back="crimson")
    _with_connection(shots_dir, "look_felt_midnight.png", "holdem", 6,
                     stop=betting, settle=60, bot_think=999,
                     felt="midnight", back="midnight")

    print("QA-LOOK:", "PASS" if not _failures else f"FAIL ({_failures})")
    sys.exit(0 if not _failures else 1)


if __name__ == "__main__":
    main()
