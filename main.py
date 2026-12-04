"""PyPoker 007 entry point: `python main.py` (add --demo for a bot autoplay show)."""
from __future__ import annotations

import argparse

from appinfo import VERSION

from ui.app import App
from ui.config import load_settings


def main() -> None:
    parser = argparse.ArgumentParser(description="PyPoker 007 — pygame poker game")
    parser.add_argument("--demo", action="store_true",
                        help="autoplay demo: bots play every seat")
    parser.add_argument("--version", action="version", version=f"PyPoker 007 {VERSION}")
    args = parser.parse_args()

    app = App(settings=load_settings(), demo=args.demo)
    if args.demo:
        from engine.local_conn import LocalConnection
        from ui.game_screen import GameScreen
        s = app.settings
        conn = LocalConnection("holdem", human_name="Demo", num_players=5,
                               blinds=(s.small_blind, s.big_blind),
                               start_stack=s.start_stack, auto_human=True)
        app.run(GameScreen(app, conn))
    else:
        app.run()


if __name__ == "__main__":
    main()
