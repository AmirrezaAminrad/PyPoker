"""Hand-history export: one JSON line per completed hand, appended to
history/history.jsonl.

Pure data helpers (no pygame) so tests can exercise them headlessly; the
GameScreen records on every hand-over transition via append_history().
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from appinfo import APP_DIR

HISTORY_DIR = APP_DIR / "history"
HISTORY_PATH = HISTORY_DIR / "history.jsonl"


def build_history_entry(state: dict) -> dict:
    """A game snapshot -> one serializable hand-history record."""
    names = {p["id"]: p["name"] for p in state.get("players", [])}
    return {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": state.get("mode", ""),
        "hand": state.get("hand_number", 0),
        "blinds": list(state.get("blinds") or []),
        "pot": sum(r.get("amount", 0) for r in state.get("results", [])),
        "results": [
            {"player": names.get(r.get("player_id"), "?"),
             "amount": r.get("amount", 0),
             "hand": r.get("hand", ""),
             "split": bool(r.get("split"))}
            for r in state.get("results", [])
        ],
        "stacks": {p["name"]: p["stack"] for p in state.get("players", [])},
        "log": list(state.get("log") or []),
    }


def append_history(entry: dict, path: Path | None = None) -> None:
    """Append one hand record as a JSON line. Never raises."""
    path = path or HISTORY_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def load_history(limit: int = 10, path: Path | None = None) -> list[dict]:
    """The last `limit` hand records, oldest first. Missing file -> []."""
    path = path or HISTORY_PATH
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-max(1, limit):]:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append(record)
    return out
