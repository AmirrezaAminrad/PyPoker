"""Headless QA driver: autoplay hands with SDL dummy drivers, capture PNGs.

Usage:
    python tools/qa_run.py [--seconds N] [--mode holdem] [--shots]

Runs the real GameScreen + LocalConnection in auto_human mode (bots play
every seat) under SDL's dummy video/audio drivers, frames at 60 FPS, and
saves screenshots at key moments to qa/shots/.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402
from engine.base import make_blind_schedule  # noqa: E402

MODES = ("holdem", "omaha", "draw", "stud", "maumau")


def run_mode(mode: str, seconds: float, shots_dir: Path, settings,
             num_players: int = 5, start_stack: int = 1_000_000,
             big_blind: int = 20_000, label: str | None = None,
             blind_schedule: list | None = None,
             hands_per_level: int = 8) -> dict:
    from engine.local_conn import LocalConnection
    from ui.app import App
    from ui.game_screen import GameScreen

    stem = label or mode    # screenshot filename stem (keeps scenarios apart)
    LocalConnection.BOT_THINK = 0.05
    LocalConnection.AUTO_NEW_HAND = 0.4
    app = App(settings=settings, demo=True)
    conn = LocalConnection(mode, human_name=f"Demo-{mode}",
                           num_players=num_players,
                           blinds=(max(1, big_blind // 2), big_blind),
                           start_stack=start_stack, auto_human=True,
                           seed=42, blind_schedule=blind_schedule,
                           hands_per_level=hands_per_level)
    screen = GameScreen(app, conn)
    app.screens = [screen]

    clock = pygame.time.Clock()
    t0 = time.time()
    frames = 0
    seen_phases: set[str] = set()
    blinds_seen: set[tuple[int, int]] = set()
    captures: list[str] = []
    max_hand = 0
    errors: list[str] = []

    while time.time() - t0 < seconds:
        dt = min(clock.tick(60) / 1000.0, 0.1)
        try:
            screen.update(dt)
            screen.draw(app.screen)
        except Exception as e:  # capture engine/UI crashes as QA findings
            errors.append(f"{type(e).__name__}: {e}")
            break
        pygame.display.flip()
        frames += 1

        state = conn.state()
        if state:
            seen_phases.add(state["phase"])
            max_hand = max(max_hand, state["hand_number"])
            blinds_seen.add(tuple(state.get("blinds") or ()))
            # capture one shot per phase + the final table
            shot_label = None
            if state["over"]:
                if not any(c.startswith("hand_over") for c in captures):
                    shot_label = "hand_over"
            elif state["phase"] not in [c.rsplit("_", 2)[0] for c in captures]:
                shot_label = state["phase"]
            if shot_label:
                path = shots_dir / f"{stem}_{shot_label}_{frames:05d}.png"
                pygame.image.save(app.screen, str(path))
                captures.append(f"{shot_label}_{frames:05d}")
        if errors:
            break

    final = conn.state() or {}
    pygame.image.save(app.screen, str(shots_dir / f"{stem}_final.png"))
    app.pop_screen()
    pygame.quit()
    return {
        "mode": label or mode,
        "frames": frames,
        "phases_seen": sorted(seen_phases),
        "hands_played": max_hand,
        "blinds_seen": [list(b) for b in sorted(blinds_seen)],
        "final_pot": final.get("pot", 0),
        "stacks": [p["stack"] for p in final.get("players", [])],
        "errors": errors,
        "captures": captures,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--modes", default="all",
                        help="comma-separated modes or 'all'")
    parser.add_argument("--shots-dir", default=str(ROOT / "qa" / "shots"))
    args = parser.parse_args()

    shots_dir = Path(args.shots_dir)
    shots_dir.mkdir(parents=True, exist_ok=True)

    from ui.config import Settings
    settings = Settings(sound=False, music=False, animations="fast", hints=True)

    scenarios = [(m, {}) for m in MODES]
    if args.modes == "all":
        # fast heads-up duel to reach the game-over overlay quickly
        scenarios.append(("holdem_duel", {"mode": "holdem", "num_players": 2,
                                          "start_stack": 120_000, "big_blind": 60_000}))
        # tournament structure: short levels — blinds must escalate on screen
        scenarios.append(("holdem_tour", {
            "mode": "holdem", "num_players": 4, "label": "holdem_tour",
            "blind_schedule": make_blind_schedule(10_000, 20_000, levels=4),
            "hands_per_level": 2}))
    elif args.modes != "all":
        scenarios = [(m, {}) for m in args.modes.split(",")]
    results = []
    for name, kw in scenarios:
        mode = kw.pop("mode", name)
        results.append(run_mode(mode, args.seconds, shots_dir, settings, **kw))

    import json

    def scenario_ok(r: dict) -> bool:
        if r["errors"] or r["frames"] <= 60 or r["hands_played"] < 1:
            return False
        if r["mode"].endswith("_tour"):
            # the soak must actually show the blind schedule escalating
            return len(r.get("blinds_seen") or []) >= 2
        return True

    print("\n[QA-JSON-START]")
    print(json.dumps(results, indent=2))
    print("[QA-JSON-END]")
    ok = all(scenario_ok(r) for r in results)
    print("QA-RUN:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
