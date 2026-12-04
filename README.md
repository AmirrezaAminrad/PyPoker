# PyPoker 007

[![Release](https://img.shields.io/github/v/release/AmirrezaAminrad/PyPoker?color=c9a227)](https://github.com/AmirrezaAminrad/PyPoker/releases/latest)
[![CI](https://github.com/AmirrezaAminrad/PyPoker/actions/workflows/ci.yml/badge.svg)](https://github.com/AmirrezaAminrad/PyPoker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![pygame](https://img.shields.io/badge/pygame-2.6-1f8a3b)
![License](https://img.shields.io/badge/license-MIT-blue)

A Python poker game with a custom-built card library, a pygame GUI, five game
modes, AI bots, and LAN multiplayer.

> Unofficial fan-style project, not affiliated with or endorsed by anyone.
> Its look is inspired by a film but uses no film assets, and it ships no
> third-party music.

![Main menu](docs/images/menu.png)

## Download

Windows: grab `PyPoker007.exe` from the
[latest release](https://github.com/AmirrezaAminrad/PyPoker/releases/latest)
and run it, no Python needed. The exe is unsigned, so SmartScreen may warn
("More info" → "Run anyway"). It keeps `config.json`, `stats.json`,
`history/` and an optional `music/` folder next to itself, so put it in a
folder of its own.

## Run from source

```bash
pip install -r requirements.txt   # pygame only
python main.py                    # --demo: bots play every seat, --version
```

## Releasing

Bump `VERSION` in `appinfo.py`, then push a matching tag:

```bash
git tag v0.0.7
git push origin v0.0.7
```

`.github/workflows/release.yml` checks the tag matches `VERSION`, runs the
tests, builds the one-file exe with PyInstaller on Windows and publishes it
as a GitHub release.

## Game modes

| Mode | Rules |
|---|---|
| Texas Hold'em | 2 hole cards + 5 community cards, 4 betting streets |
| Omaha | 4 hole cards, **exactly 2** must be used with 3 board cards |
| Five-Card Draw | 5 cards, betting, draw phase (all-in players draw too), final betting round |
| 5-Card Stud | Everyone antes the big blind, deal 5, showdown — quick no-betting mode; best hand takes the pot |
| Mau-Mau | Shedding card game on a 32-card deck: match suit or rank, 7 draws 2, 8 skips, Jack is wild, first to empty their hand wins. 5 cards each; 4 at 6–7 players, 3 at 8–9 so a stock remains |

## Screenshots

| | |
|---|---|
| ![Table](docs/images/table.png)<br>Texas Hold'em, your turn | ![Showdown](docs/images/showdown.png)<br>Showdown with the winning five lit up |
| ![Five-Card Draw](docs/images/draw.png)<br>Five-Card Draw, picking discards | ![Settings](docs/images/settings.png)<br>Settings |
| ![Mau-Mau](docs/images/maumau.png)<br>Mau-Mau | ![How to play](docs/images/help.png)<br>How to play |

### Shuffle styles

The dealer shuffles before every hand; pick the style in Settings. It is
cosmetic only, the deck order is always uniformly random.

| | |
|---|---|
| ![Riffle shuffle](docs/images/shuffle_riffle.gif)<br>Riffle | ![Overhand shuffle](docs/images/shuffle_overhand.gif)<br>Overhand |
| ![Strip shuffle](docs/images/shuffle_strip.gif)<br>Strip | ![Wash shuffle](docs/images/shuffle_wash.gif)<br>Wash |

### Art previews

Rendered from the code by `python tools/docs_preview.py`; nothing is a
bitmap asset.

| | | |
|---|---|---|
| ![Royale felt](docs/preview/background_royale.png)<br>Royale felt | ![Emerald felt](docs/preview/background_emerald.png)<br>Emerald felt | ![Midnight felt](docs/preview/background_midnight.png)<br>Midnight felt |
| ![Chips and plaques](docs/preview/chips.png)<br>Chips and plaques | ![Stacks](docs/preview/stacks.png)<br>Chip and plaque stacks | ![Card backs](docs/preview/card_backs.png)<br>Card backs |

![Full deck of card faces](docs/preview/card_faces.png)

## Playing

The window has a 1366×768 minimum; bots get distinct names.

- **Local**: pick a mode, set bot count, difficulty (*Easy / Normal / Hard*)
  and blinds style (*Static / Rising*), then "Play vs Bots".
- **LAN**: one player clicks *Host LAN game* and shares the shown IP; others
  enter it and click *Join* (TCP port 7007). Bots fill the remaining seats
  and the table has a seat cap (bots + 5) — a refused join tells you why.
  Rejoining from the same running game restores your seat, cards and chips
  (each game sends a secret seat key; a name alone can't claim a seat, and a
  second player with a taken name gets "Name 2"). Every human has 45 s per
  decision, shown on the status pill; a guest who drops gets 10 s to come
  back. When time runs out the table checks, folds, stands pat or (Mau-Mau)
  draws for them, so nobody can stall the game. Players who join mid-hand
  sit out until the next deal. Press **T** in-game for table chat; illegal
  actions show a message instead of being ignored. Each guest is fed by its
  own sender, so a slow or frozen guest never stalls the host's table.

Keyboard shortcuts in-game: **F** fold · **C** check/call · **R** raise ·
**A** all-in · **↑/↓** adjust raise · **N** next hand · **1–5** pick draw
cards, **Enter** confirm the draw · **D** draw / **P** pass (Mau-Mau) ·
**T** chat · **Esc** twice to leave the table · **F11** fullscreen.

Money is film scale: stacks of 100,000–10,000,000 (default 1,000,000) and
big blinds of 4,000–200,000 (default 20,000), shown as clay chips from 5 to
100,000 and plaques of 500,000 and 1,000,000. Older `config.json` values are
converted on load. When everyone but one player is all-in, the rest of the
board is dealt straight to showdown — nobody is asked to bet into nothing.

Settings (gear-free: it's on the menu) persist to `config.json`: sound,
master volume (0–100), music, animations (normal/fast/off), hand-strength
hints, starting stack, blinds, bot difficulty, tournament blinds, bot table
talk, felt & card-back style, fullscreen. Session and all-time stats
(`stats.json`) show in the game-over overlay and on the menu footer;
demo/autoplay hands are not recorded.

**Tournament blinds**: with *Blinds: Rising* enabled the blinds step up every
8 hands (10,000/20,000 → 20,000/40,000 → 30,000/60,000 → 50,000/100,000 →
80,000/160,000 → 120,000/240,000) with the default 20,000 big blind — the table
title shows the current blinds and level, and the action log announces each
step-up.

**Bot personalities**: every bot gets a style tag at the table — **Rock**
(tight), **Steady**, **Shark** (aggressive) or **Fish** (loose) — scaled by
the table difficulty. Bots estimate hand strength, price calls with real pot
odds, discount based on live opponent count, bluff occasionally — and in
Five-Card Draw they exchange cards with real strategy (stand pat on strong
made hands, keep pair/trips cores, chase four-flushes and open-ended
straights). With *Bot table talk* enabled they also quip in character when
someone shoves, drags a big pot or the blinds go up — throttled so the chat
stays flavor, not spam.

**Showdown emphasis**: when a hand is shown down, the exact five cards that
won (Omaha rule respected: 2 hole + 3 board) lift and light up gold on the
winner's row and the board, while unused revealed cards dim.
The winner banner names the hand ("wins 200,000 with Pair of Kings"). At
7–9 seats, a hole-card row that sits as near a neighbour's nameplate as its
own gets a brass tether to its owner.

**Table styles**: Settings offers three felt colorways — *Royale* petrol,
*Emerald*, *Midnight* — and three card backs (*Onyx*, *Ruby*, *Cobalt*).
Both apply live and persist.

**Table chat**: press **T** in any mode to talk; bots (LAN and local) share
the same chat lane.

**Hand history**: every completed hand is appended to
`history/history.jsonl` (mode, blinds, winners, stacks, action log) and is
browsable in-app via the menu's *Hand history* screen. The same records are
available on the command line:

```bash
python tools/history_view.py -n 10
```

## Architecture

```
pokerlib/   Own card library — zero dependencies
  cards.py      Card, Suit, Rank (immutable, parse "As", "Th", ...)
  deck.py       Deck with seeded RNG + discard recycling for draw games
  evaluator.py  5-7 card hand evaluator + Omaha rule, integer-comparable scores

engine/     Headless game logic (no GUI/network imports)
  base.py       Betting-round state machine: blinds, min-raise, side pots,
                uncalled-bet returns, showdown distribution (+ best-five
                codes per showdown result)
  holdem.py / omaha.py / draw.py / stud.py    Mode-specific streets
  maumau.py     Mau-Mau shedding game on the same engine/connection API
  pots.py       Side pots and uncalled-bet returns
  bot.py        AI: hand strength + pot odds, per-bot aggression/bluff
  barks.py      Personality table-talk lines, throttled per bot
  snapshot.py   One canonical serializable game view (UI + network share it)
  local_conn.py Connection wrapper for single-machine play

net/        LAN multiplayer
  server.py     TCP server hosted by one player; JSON lines protocol
  client.py     Client exposing the same interface as LocalConnection

gfx/        Own graphics library
  cardart.py    CardRenderer interface + ProgrammaticCardRenderer
                (vector-drawn cards; swap in an image renderer here later)
  table.py      Casino room, felt table, seats, panels, bet pills, board, pot
  theme.py      All colors/sizes, chip & plaque art, money formatting
  anim.py       Deal, flip and flying-chip animations
  sound.py      Synthesized sound effects + optional music loop
  fonts.py      Cached font loading

ui/         Pygame application: screen stack, menu, game screen, settings,
            hand-history viewer, help, chat input, session/all-time stats
            (stats.json)

appinfo.py  Version number and the folder user files are saved in

tools/      QA harness (qa_report, qa_run, qa_ui, qa_chat, qa_look),
            history_view, docs_preview
```

Design rule: the engine never imports pygame or socket — the GUI and the
network layer both speak to it through snapshots and `Action` objects, so a
game screen is identical whether it is attached to a local engine or a remote
server. LAN snapshots additionally carry the last table-chat lines.

## Tests & QA

```bash
python -m unittest discover tests   # 134 tests
python tools/qa_report.py           # full pipeline -> qa/report.html
python tools/qa_look.py             # layout captures -> qa/shots/look_*.png
python tools/docs_preview.py        # art sheets -> docs/preview/
```

`qa_report.py` runs the unit suite, a headless autoplay soak of every mode
plus a tournament-blind scenario (`qa_run.py`), scripted UI interactions
(`qa_ui.py`), and a LAN chat UI test (`qa_chat.py`), then writes
`qa/report.html` with embedded screenshots. Exits nonzero when anything
fails.

`tools/qa_look.py` additionally renders the layout-critical table states
(every seat count, showdowns with best-five emphasis, plaques, felt and
card-back variants, the history screen) to `qa/shots/` for visual review,
against seeded stats and history files (the real ones are never touched).
The README screenshots in `docs/images/` are copies of those captures
(Mau-Mau from `qa_run.py`).

## Note on the music asset

No background track is included in this repository (`music/` is
git-ignored). Drop your own audio file at `music/background.mp3` (next to
the exe for the packaged build) — with the
file missing, the game runs with music silently disabled and all sound
effects still work.
