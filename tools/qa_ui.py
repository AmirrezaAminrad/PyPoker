"""Scripted UI interaction QA: drives the real GameScreen with synthetic
pygame events — raise slider drag, preset buttons, fold, discard selection.

Exits 0 and prints QA-UI: PASS when every interaction behaves as expected.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402


_failures: list = []


def check(label: str, cond: bool) -> None:
    print(f"  [{'ok' if cond else 'FAIL'}] {label}")
    if not cond:
        _failures.append(label)


def main() -> None:
    import ui.stats as ui_stats
    import ui.history as ui_history
    # keep test hands out of the player's real stats/history files
    ui_stats.STATS_PATH = ROOT / "qa" / "stats_test.json"
    ui_history.HISTORY_PATH = ROOT / "qa" / "history_test.jsonl"

    from ui.app import App
    from ui.config import Settings
    from engine.local_conn import LocalConnection
    from ui.game_screen import GameScreen
    from ui.widgets import Slider

    LocalConnection.BOT_THINK = 0.0
    conn = LocalConnection("holdem", human_name="Tester", num_players=3,
                           blinds=(5_000, 10_000), start_stack=2_000_000, auto_human=False,
                           seed=4)
    app = App(settings=Settings(sound=False, music=False, animations="fast"), demo=False)
    screen = GameScreen(app, conn)
    app.screens = [screen]

    def frame(n=1, dt=0.016):
        for _ in range(n):
            screen.update(dt)
            screen.draw(app.screen)
            pygame.display.flip()

    def click(pos):
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                                             {"pos": pos, "button": 1}))
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP,
                                             {"pos": pos, "button": 1}))
        for event in pygame.event.get():
            screen.handle_event(event)

    # let bots act until it's the tester's turn (preflop)
    deadline = time.time() + 5
    while time.time() < deadline:
        frame()
        st = conn.state()
        if st["actor_id"] == st["viewer_id"] and st.get("legal"):
            break
    st = conn.state()
    check("tester gets a turn", st["actor_id"] == st["viewer_id"])
    legal = st["legal"]
    if not legal["can_raise"]:
        # fold and wait for the next hand's first turn with a raise option
        click(tuple(screen.buttons["fold"].rect.center))
        deadline = time.time() + 5
        while time.time() < deadline:
            frame()
            st = conn.state()
            if st["actor_id"] == st["viewer_id"] and st.get("legal") \
                    and st["legal"]["can_raise"]:
                break
    legal = st["legal"]
    check("raise is available", bool(legal and legal["can_raise"]))

    # slider exists in range and accepts a drag
    slider = screen.raise_slider
    check("slider range matches legal bounds",
          slider.min_value == legal["min_raise_to"]
          and slider.max_value == legal["max_raise_to"])
    target_x = slider.rect.x + int(slider.rect.w * 0.8)
    click((target_x, slider.rect.centery))
    frame(2)
    check("slider drag changes raise target",
          screen.raise_amount == screen.raise_slider.value)
    check("raise target within legal range",
          legal["min_raise_to"] <= screen.raise_amount <= legal["max_raise_to"])

    # preset buttons set sensible targets
    click(tuple(screen.buttons["pot"].rect.center))
    pot_target = screen.raise_amount
    check("Pot preset raises target", pot_target >= legal["min_raise_to"])
    click(tuple(screen.buttons["min"].rect.center))
    check("Min preset targets min raise",
          screen.raise_amount == legal["min_raise_to"])

    # send the raise; log must show it and turn must pass
    before_hand = st["hand_number"]
    click(tuple(screen.buttons["raise"].rect.center))
    frame(3)
    st = conn.state()
    acted = st["actor_id"] != st["viewer_id"] or st["over"] \
        or any("Tester raised" in line for line in st["log"])
    check("raise applied and turn passed", acted)

    # fold next turn
    deadline = time.time() + 5
    while time.time() < deadline:
        frame()
        st = conn.state()
        if st["actor_id"] == st["viewer_id"] and st.get("legal"):
            click(tuple(screen.buttons["fold"].rect.center))
            break
    frame(2)
    st = conn.state()
    check("fold applied (log records it)",
          any("Tester folded" in line for line in st["log"]))

    # chips conserved across everything so far
    total = sum(p["stack"] for p in st["players"]) + st["pot"]
    check("chips conserved", total == 3 * 2_000_000)

    pygame.image.save(app.screen, str(ROOT / "qa" / "shots" / "ui_interaction.png"))
    app.pop_screen()
    pygame.quit()

    print("QA-UI:", "PASS" if not _failures else f"FAIL ({len(_failures)})")
    sys.exit(0 if not _failures else 1)


if __name__ == "__main__":
    main()
