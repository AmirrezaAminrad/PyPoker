"""Generate qa/report.html: test results + autoplay stats + screenshots.

Usage: python tools/qa_report.py [--skip-run]

Re-runs everything by default; with --skip-run reuses qa/results.json when
present (otherwise falls back to a full run). Exits 1 when any check fails.
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QA = ROOT / "qa"
SHOTS = QA / "shots"

# discovery imports the test modules in-process; they need the project root
# importable (this file lives in tools/, so it is not on sys.path by default)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def run_unit_tests() -> tuple[int, int, int, str]:
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    buf = io.StringIO()
    runner = unittest.TextTestRunner(verbosity=0, stream=buf)
    result = runner.run(suite)
    return len(result.errors), len(result.failures), result.testsRun, buf.getvalue()[-1500:]


def run_qa_modes() -> dict:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "qa_run.py"), "--seconds", "8"],
        capture_output=True, text=True, timeout=600)
    out = proc.stdout
    payload = out.split("[QA-JSON-START]")[1].split("[QA-JSON-END]")[0]
    return json.loads(payload)


def run_ui_tests() -> tuple[bool, str]:
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "qa_ui.py")],
                          capture_output=True, text=True, timeout=300)
    return proc.returncode == 0, proc.stdout


def run_chat_tests() -> tuple[bool, str]:
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "qa_chat.py")],
                          capture_output=True, text=True, timeout=300)
    return proc.returncode == 0, proc.stdout


def embed(path: Path) -> str:
    if not path.exists():
        return ""
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-run", action="store_true")
    args = parser.parse_args()

    results_file = QA / "results.json"
    if args.skip_run and results_file.exists():
        data = json.loads(results_file.read_text(encoding="utf-8"))
    else:
        print("running unit tests...")
        n_err, n_fail, n_tests, _tail = run_unit_tests()
        print("running autoplay QA (all modes)...")
        modes = run_qa_modes()
        print("running UI interaction tests...")
        ui_ok, ui_out = run_ui_tests()
        print("running LAN chat UI tests...")
        chat_ok, chat_out = run_chat_tests()
        data = {
            "when": datetime.now().isoformat(timespec="seconds"),
            "unit": {"errors": n_err, "failures": n_fail, "total": n_tests},
            "modes": modes,
            "ui_ok": ui_ok,
            "ui_out": ui_out,
            "chat_ok": chat_ok,
            "chat_out": chat_out,
        }
        results_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    unit_ok = data["unit"]["errors"] == 0 and data["unit"]["failures"] == 0
    ui_ok = data["ui_ok"]
    chat_ok = data.get("chat_ok", False)
    modes_ok = all(not m["errors"] for m in data["modes"])
    all_ok = unit_ok and ui_ok and chat_ok and modes_ok

    chips_rows = ""
    for m in data["modes"]:
        chips = sum(m["stacks"]) + m["final_pot"]
        chips_rows += (
            f"<tr><td>{html.escape(m['mode'])}</td>"
            f"<td>{m['hands_played']}</td>"
            f"<td>{m['frames']}</td>"
            f"<td>{chips}</td>"
            f"<td>{', '.join(m['phases_seen'])}</td>"
            f"<td class=\"{'ok' if not m['errors'] else 'bad'}\">"
            f"{'; '.join(m['errors']) or 'none'}</td></tr>")

    ui_details = "".join(
        f"<div class=\"{'ok' if '[ok]' in line else 'bad'}\">{html.escape(line)}</div>"
        for line in data["ui_out"].splitlines() if line.startswith("  ["))

    chat_details = "".join(
        f"<div class=\"{'ok' if '[ok]' in line else 'bad'}\">{html.escape(line)}</div>"
        for line in data.get("chat_out", "").splitlines() if line.startswith("  ["))

    shots = sorted(SHOTS.glob("*.png"))
    shot_html = ""
    for shot in shots:
        shot_html += (
            f"<figure><img src=\"{embed(shot)}\" alt=\"{shot.name}\">"
            f"<figcaption>{html.escape(shot.name)}</figcaption></figure>")

    page = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>PyPoker 007 QA Report</title>
<style>
  body {{ background:#16181d; color:#e8e8e8; font-family:Segoe UI, Arial, sans-serif;
         margin:24px auto; max-width:1280px; padding:0 16px; }}
  h1 {{ color:#f0b43c; }} h2 {{ color:#f0b43c; border-bottom:1px solid #343841;
       padding-bottom:6px; margin-top:36px; }}
  .banner {{ padding:14px 18px; border-radius:10px; font-size:20px; font-weight:700; }}
  .pass {{ background:#1d3a26; color:#6ec878; border:1px solid #2c5c3a; }}
  .fail {{ background:#3a1d1d; color:#e07060; border:1px solid #5c2c2c; }}
  table {{ border-collapse:collapse; width:100%; margin:12px 0; }}
  th, td {{ border:1px solid #343841; padding:8px 12px; text-align:left; font-size:14px; }}
  th {{ background:#24272e; color:#f0b43c; }}
  .ok {{ color:#6ec878; }} .bad {{ color:#e07060; }}
  figure {{ margin:18px 0; }} figure img {{ max-width:100%; border:1px solid #343841;
           border-radius:8px; }}
  figcaption {{ color:#969aa0; font-size:13px; margin-top:4px; }}
  .meta {{ color:#969aa0; font-size:14px; }}
</style></head><body>
<h1>PyPoker 007 QA Report</h1>
<p class="meta">Generated {html.escape(data['when'])} · tools/qa_report.py</p>
<div class="banner {'pass' if all_ok else 'fail'}">
  {'ALL CHECKS PASSED' if all_ok else 'FAILURES PRESENT — see sections below'}
</div>

<h2>1 · Unit tests ({'pass' if unit_ok else 'FAIL'})</h2>
<p>{data['unit']['errors']} errors, {data['unit']['failures']} failures
   across pokerlib, engine, net and UI-level suites
   ({data['unit'].get('total', '?')} tests total).</p>

<h2>2 · Autoplay soak — all modes ({'pass' if modes_ok else 'FAIL'})</h2>
<p>Bots play every seat through the real GameScreen (SDL dummy drivers,
   accelerated clocks). Chips = stacks + live pot must equal the buy-in total.</p>
<table><tr><th>mode</th><th>hands</th><th>frames</th><th>chips</th>
<th>phases seen</th><th>errors</th></tr>
{chips_rows}</table>

<h2>3 · Scripted UI interactions ({'pass' if ui_ok else 'FAIL'})</h2>
<p>Synthetic mouse events drive the real screen: slider drag, raise presets,
   raise/fold buttons, log feedback, chip conservation.</p>
{ui_details}

<h2>4 · LAN table chat ({'pass' if chat_ok else 'FAIL'})</h2>
<p>Real server + guest client through the real screen: T-key input, send,
   host chat, Esc cancel.</p>
{chat_details}

<h2>5 · Screenshots</h2>
{shot_html}
</body></html>"""

    out = QA / "report.html"
    out.write_text(page, encoding="utf-8")
    print(f"report written: {out}")
    print("OVERALL:", "PASS" if all_ok else "FAIL")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
