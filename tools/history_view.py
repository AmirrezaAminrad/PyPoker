"""Pretty-print the last N hands from history/history.jsonl.

Usage:
    python tools/history_view.py [-n 10] [--all]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ui.history import HISTORY_PATH, load_history  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Review recorded poker hands")
    parser.add_argument("-n", type=int, default=10,
                        help="how many recent hands to show")
    args = parser.parse_args()

    hands = load_history(limit=args.n)
    if not hands:
        print(f"No hands recorded yet ({HISTORY_PATH}).")
        return
    print(f"Last {len(hands)} hand(s) from {HISTORY_PATH.name}:\n")
    for entry in reversed(hands):          # newest first
        blinds = "/".join(str(b) for b in entry.get("blinds", [])) or "?"
        print(f"== {entry.get('ts', '?')} · {entry.get('mode', '?')} · "
              f"hand #{entry.get('hand', '?')} · blinds {blinds} · "
              f"pot {entry.get('pot', 0)}")
        for r in entry.get("results", []):
            split = " (split)" if r.get("split") else ""
            hand = f" with {r['hand']}" if r.get("hand") else ""
            print(f"   {r.get('player', '?')} wins {r.get('amount', 0)}{hand}{split}")
        print()


if __name__ == "__main__":
    main()
