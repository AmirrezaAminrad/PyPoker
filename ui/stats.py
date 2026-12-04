"""Player statistics: per-session counters plus all-time totals persisted to
stats.json in the project root (next to the exe when packaged).

Local-only and demo/autoplay seats are not recorded (see GameScreen).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from appinfo import APP_DIR

STATS_PATH = APP_DIR / "stats.json"


@dataclass
class Stats:
    hands: int = 0          # hands played to completion
    wins: int = 0           # pots won
    biggest_pot: int = 0
    games_won: int = 0      # tournaments taken down


def load_stats(path: Path | None = None) -> Stats:
    path = path or STATS_PATH
    s = Stats()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in ("hands", "wins", "biggest_pot", "games_won"):
            if key in data:
                setattr(s, key, min(10**9, max(0, int(data[key]))))
    except (OSError, ValueError):
        pass
    return s


def save_stats(s: Stats, path: Path | None = None) -> None:
    path = path or STATS_PATH
    try:
        path.write_text(json.dumps(asdict(s), indent=2), encoding="utf-8")
    except OSError:
        pass


def record_hand(all_time: Stats, *, won: bool, amount: int) -> Stats:
    """Fold one finished hand into the all-time totals (in place + returned)."""
    all_time.hands += 1
    if won:
        all_time.wins += 1
        all_time.biggest_pot = max(all_time.biggest_pot, int(amount))
    return all_time


def summary_line(s: Stats) -> str:
    return f"{s.hands} hands · {s.wins} pots won · biggest pot {s.biggest_pot:,}" \
        if s.hands else "no hands recorded yet"
