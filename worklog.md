# PyPoker Worklog

Round 11 — 2026-09-26 (table talk, table styles, best-five, history viewer)

## 1. Project status / assessment

Round 10 baseline re-verified green by an agent at round start: 73/73 unit
tests, `qa_report.py` OVERALL PASS (soak 6/6, UI 10/10, LAN chat 11/11),
`qa_look.py` PASS (16 captures). The only uncommitted change in the tree
was the finished, working deferred-fullscreen fix (verified consistent by
a code audit) — committed separately as `60fcffa` before feature work
began. Phase judged stable, so per the standing backlog this round shipped
four feature groups plus two visual-detail passes:

1. Master volume control + a distinct check sound (old priority 5).
2. Best-five-card emphasis at showdown (old priority 2).
3. Bot table talk — personality chat one-liners (Round 4 priority 5).
4. Felt color variants + card-back choices in Settings (old priority 3).
5. Responsive side panels for narrow windows (old priority 1).
6. In-app hand-history viewer (Round 4 priority 1).

## 2. Goals, completed work, verification

- **Master volume (`gfx/sound.py`, `ui/config.py`, `ui/settings.py`):** new
  `volume` setting (0-100, default 70, clamped). `SoundKit.set_volume`
  scales every synthesized effect; `Music.set_volume` rides at 0.35 × the
  slider; the Settings "Master volume" slider (step 5, `%` suffix) applies
  live via `App.apply_volume`. Settings grid re-laid to fit: toggles row 3
  gained "Bot table talk", sliders stack/blind/volume at 56 px pitch, felt/
  card-back selector rows below a third rule, panel 780×660 centered on the
  800-grid.
- **Check sound:** synthesized double knuckle-knock (`check` in
  `build_sounds`); `GameScreen._diff` plays it when a fresh `last_action ==
  "check"` appears (calls keep the chip clink, folds the thud) — the passive
  action is now audible without watching.
- **Best-five emphasis (`engine/base.py`, `gfx/table.py`,
  `ui/game_screen.py`):** `_score_showdown` records each player's exact
  winning five (`HandResult.cards` → `player_best_five`, Omaha's 2-hole+
  3-board rule respected since `evaluate_omaha` already returns the best
  combo); showdown result rows carry `best_five` codes (uncontested wins:
  `[]`, schema stays uniform). At hand-over the game screen unions the
  winners' codes and passes them down: winning cards lift 4 px with a gold
  double ring on both the hole row and the board (`draw_hole_cards`/
  `draw_board` gained an `emphasis` param); every other revealed card dims
  via a `SHOWDOWN_DIM` RGB-multiplied copy. In-flight flip cards are
  skipped, so emphasis lands as cards settle.
- **Bot table talk (`engine/barks.py` new):** `BarkDirector` watches the
  engine event stream — all-ins, wins ≥ 4 BB (uncalled-bet returns never
  fire it) and blind-ups — and emits style-voiced lines (Rock/Steady/
  Shark/Fish pools). Throttled: 40 % chance, ≥ 2 hands between barks per
  bot, humans never bark, `enabled=False` for demo/autoplay (QA stays
  silent). Wired into the chat lane on both backends: `LocalConnection`
  grew chat support (`send("chat")`, `chat` tail in snapshots — local chat
  works in every mode now) and `PokerServer.update` polls the director
  under its lock. `barks` setting + Settings toggle; menu threads it into
  both play paths.
- **Felt/card-back styles (`gfx/theme.py`, `gfx/cardart.py`,
  `ui/settings.py`):** `FELT_STYLES` (royale petrol / emerald / midnight)
  and `CARD_BACKS` (Onyx / Ruby / Cobalt) catalogs; `set_felt_style`
  repoints the live FELT_GREEN/FELT_DARK so every consumer picks up the
  choice; `_draw_back` reads the active back dict and caches per style key.
  `App.apply_theme` applies persisted keys at startup and on click
  (followed by `_refit_hooks` so an open table rebuilds); Settings gets
  two 3-button selector rows; `felt_style`/`card_back` validated in
  `Settings.clamp` (lazy theme import keeps config import-light).
- **Responsive side panels (`gfx/table.py`, `ui/game_screen.py`):**
  `panel_width_for(w)` eases the log/chat panels 250 → 190 px between
  1150 → 950 px window width; the reserved strip, `TableRenderer.area`,
  and the panel rects derive from it (old fixed `SIDEBAR_W` users are
  gone; the constant remains as design reference). The action bar's
  preset-parking threshold is now the derived `PRESETS_MIN_W = 1238`
  (documented arithmetic) instead of a magic 1242.
- **Hand-history viewer (`ui/history_screen.py` new):** menu's bottom
  button row (Settings · How to play · Hand history) opens a two-pane
  screen: scrollable list (mode/blind/pot/time rows, gold selection,
  wheel + arrows + Home/End, slim scrollbar) and a detail pane (winners
  with hand names, top-5 final stacks, age-faded action-log tail);
  panels clamp for short windows; friendly empty state. `load_history`
  path stays patchable, so `qa_look` seeds a temp file for its capture.
- **QA & docs:** `qa_look.py` +4 captures (look_history, felt variants ×2
  with matching backs) — showdowns now exercise emphasis automatically;
  `tests/test_round11.py` (21 tests): volume clamp, style-key validation,
  theme switch/restore, kit volume + check sound, best-five subset &
  Omaha 2+3 shape, uncontested schema, bark trigger/cooldown/voice/
  human-exclusion/disable, local chat flow/cap/tail, autoplay silence,
  panel-width curve + renderer strip. README and help rewritten for all
  of the above; `qa_chat` pins `barks=False` to keep its empty-chat
  assertion deterministic. Settings persistence round-trip verified
  headlessly (config.json restored after).

Verification: 94/94 unit tests OK · `qa_look.py` PASS (19 captures, incl.
history screen, both felt variants, showdowns with best-five rings) ·
full `qa_report.py` pipeline OVERALL: PASS (soak 6/6 scenarios 0 errors,
UI interactions 10/10, LAN chat 11/11) · visual-judge gate over the 10
round-relevant captures: all PASS — cosmetic notes only (help card padding
tight but inside, judge saw the 1000 px panels at ~204 px which is exactly
the 250→190 easing mid-point, deal-animation frames show transient back
overlap judged non-defect).

## 3. Unresolved issues / risks, next-phase priorities

Risks / known limitations:
- Bark lines are engine-side and not synced as *events* — a guest sees
  them only via snapshots' chat tail (same as human chat; fine in
  practice, worth remembering when touch LAN latency work).
- `SoundKit.set_volume` re-sets every Sound each change; fine at 8 sounds.
- The felt style lives in theme module state (documented contract: reset
  per-App via `apply_theme`); any new cache keyed on surfaces must add
  the style key like the felt/card-back caches do.
- Stud mode still shows blinds in the title (pre-existing cosmetic).
- History file stays append-only/unbounded (pre-existing).

Suggested next-round priorities:
1. Replay animation in the history viewer (engine events are already
   recorded; scrub through a hand street by street).
2. Winner ceremony upgrade: sweep best-five emphasis into the pot-push
   moment (ring pulse synced with chip flights).
3. Per-seat chip-stack growth animation beside nameplates (stack changes
   visibly count).
4. Split the Settings screen into tabs (Game / Table / Audio) if more
   rows arrive.
5. LAN spectator mode (join without a seat) — the seat-cap rejection now
   has a natural fallback.

---

Round 9 — 2026-09-19 (fill the window + 9-seat declutter)

## 1. Problem

Two user-visible defects on the maximized desktop: (1) large dead black
bars left and right of the game — the display kept SDL's SCALED letterbox
because the fixed 1280x800 logical surface (aspect 1.6) can never fill a
1920x1031 client (aspect ~1.86); (2) at 9 seats (8 bots) the table read as
clutter — bet pills touching cards, and (found in review) a lower side
seat's hole cards covering the upper neighbor's nameplate stack.

## 2. Changes

- **Native-resolution rendering (`ui/app.py`):** dropped SCALED entirely.
  The render surface now IS the OS window client area (plain RESIZABLE
  window, native pixels, no letterbox possible by construction; text
  crisp). `_make_display` maximizes then adopts the real client size via
  `refit_to`; WINDOWRESIZED events are debounced ~120 ms and refit once
  the window settles; fullscreen uses the desktop size (also native).
  `App.refit_to` is public — QA drives it directly. Backdrop cache now
  evicts beyond 3 sizes so drag-resizing can't hoard surfaces.
- **Resize-aware screens:** `on_resize(size)` hooks. GameScreen rebuilds
  its TableRenderer (all geometry derives from size) and clears the
  animation overlay (in-flight card positions would be stale). Menu /
  Settings / Help re-run their `_relayout`; their fixed 800-tall design
  grids get an even top/bottom pad via `y_off = (h-800)//2` on taller
  canvases (menu bg rebuilt, bottom-docked buttons stay docked).
- **Seat declutter (`gfx/table.py`):** CARD_OFF 100 → 106 gives the bet-
  pill lane air; seat ellipse ry 0.27 → 0.29 pulls bottom seats off the
  board; the near-board band widened (board half-width + 24 → + 40);
  new `_plate_top_min` constraint — upward-pointing hole-card rows must
  clear every horizontally-overlapping neighbor nameplate (at 9 seats two
  seats stack nearly vertically per side; the lower seat's cards shrink
  instead of covering the upper seat's stack readout). hole_row_params
  refactored around a `top_min` so board/rim/plate constraints compose.
- **Action bar:** bet-sizing presets (Min/½ Pot/Pot/All-in) now anchor
  right, ahead of "Leave table", so the docked bar stays balanced at any
  width instead of leaving a floating gap.
- **Settings fix:** right column shifted +30 px — the "Hand hints" helper
  ran into the "Music" label at 1280 (measured: 7 px overlap).
- **QA (`tools/qa_look.py`):** new captures look_holdem_9p_betting.png
  (design size) and look_holdem_9p_betting_wide.png (1920x1031) plus
  look_menu_wide.png through the real refit chain.

## 3. Verification

qa_look PASS (13 captures), qa_run / qa_ui / qa_chat PASS, tests 57/57
OK. Visual judge review: first pass failed 9p-at-1280 (Bot 7 cards over
Bot 6's stack — led to `_plate_top_min`) and settings row 2; after the
fixes all shots pass (no letterbox, all 9 seat lanes clean, no text
collisions).

Round 9 addendum — 2026-09-19 (the room: scene dressing)

User supplied reference stills for the scene: the
warm candlelit room, chandelier pool over the table, gilded sconces and
the gallery of black-tie spectators behind the far rail. All of it is now
painted procedurally into the static felt layer (`_paint_room` and
friends in gfx/table.py — the project stays 100% vector-drawn, no
bitmaps): a soft radial-gradient wall haze and chandelier pool (new
`_soft_glow` helper — stacked hard circles read as rings, eased falloff
reads as light), a shade silhouette hanging behind the title line, four
sconce candle clusters, corner pilaster hints, and ~11-25 seeded
head-and-shoulder spectator silhouettes along the upper rail arc with
faint warm rim light; two tall staff figures flank the table ends and a
gloom band fades every figure's lower half so nothing ends mid-air.
New theme constants (ROOM_*, SILHOUETTE_*, LAMP_*, SCONCE, PILASTER)
keep every color in theme.py per the README contract. Figure heights are
clamped under the title band, the crowd is drawn before the felt so the
table occludes it, and everything renders once per size (no per-frame
cost). Iterated twice against rendered shots: v1 had hard ring edges and
shirt-front triangles that read as floating arrowheads — replaced with
soft glows, slimmer/dimmer Vs and stronger backlight so silhouettes
separate from the wall. Visual judge pass on four captures (9p at both
sizes, showdown, your-turn): overall PASS — scene visible, nothing
competing with gameplay, no artifacts, no regressions.

Round 10 addendum — 2026-09-20 (Royale plaques)

Added the red rectangular plaques from the reference stills for
high-denomination money. theme.py gains PLAQUE_VALUE (5000),
PLAQUE_COLOR/PLAQUE_EDGE, plaque_count(), draw_plaque() (side view:
red oblong, dark rim, ivory-gold trim inset) and draw_plaque_face()
(top-down, for flying money). draw_chip_stack now stacks up to two
plaques on top of the chip remainder once an amount reaches 5000 — so
the pot pill, bet pills (single bets >= 5000, i.e. all-ins at deep
stacks) and nameplate mini-icons all show plaques. FlyChip grew a
plaque flag: bet sweeps with >= 5000 bets and pot pushes with >= 5000
pots fly a plaque face instead of a chip. New QA capture
look_plaques_betting.png (6 players, 10k stacks, 1000/2000 blinds,
pot >= 5000, animations off) — _with_connection learned start_stack and
blinds params. Suites + tests all green; pot/nameplate plaque icons
verified at 4x zoom (red oblongs, ivory trim, chip-only bet pills below
the threshold stay correct).

---

Round 10 addendum 2 — 2026-09-20 (renamed PyPoker 007)

Product renamed to "PyPoker 007". Single source: theme.TABLE_TITLE now
drives the window caption, the felt watermark and (after this change)
the menu hero, which dropped its hardcoded "PyPoker" strings for
TABLE_TITLE. README, main.py argparse/docstring and the QA report title
updated. Historical worklog entries left as written.

---

Round 10 addendum 3 — 2026-09-20 (repo cleanup)

Professional-repo sweep. AST scan over every module for unreferenced
defs/constants/methods (unittest classes and single-use private helpers
correctly ignored). Removed: theme.SHADOW and theme.ROOM_WARM_DIM
(unused constants), snapshot.card_code, widgets.label_row,
Button._retarget, deck.parse_cards, Settings.animations_on. The orphaned
typing import in deck.py went with parse_cards. CARD_W (was unused) is
now load-bearing: table.py derives FACE_UP_W from CARD_W/CARD_H instead
of magic literals. Fixed a real bug the sweep surfaced: _MUSIC_TRACK
pointed at a filename that did not match the file on disk — background
music had been silently dead.
Hygiene: MIT LICENSE added; .gitignore extended (music/, venv, IDE and
build junk) so the copyrighted audio file stays local-only (README documents
dropping your own copy); 23MB of regenerated qa/ artifacts and all
__pycache__ cleared from disk; new source files (gfx/fonts.py,
ui/backdrop.py, tools/qa_look.py) staged alongside everything else —
30 files ready to commit. Full pipeline green after cleanup: unit suite
OK, QA-LOOK/RUN/UI/CHAT PASS.

---

Round 9 addendum 3 — 2026-09-19 (review & fix sweep)

Full review pass over the round's changes: unit tests + all four QA
suites + code read + a fresh visual-judge gate over the whole capture
set. Found and fixed:

- refit_to fought the user below its 320px floor (set_mode resized the
  window back up mid-drag); the debounced resize path now keeps the last
  surface when the window shrinks below the floor.
- Action bar: right-anchored presets collided with the raise slider
  below ~1240px window width; they now park off-screen there (slider +
  Raise cover bet sizing) — locked in by a new look_bar_narrow capture.
- Omaha/4-card rows spilled past the felt edge onto the rim: rows were
  clamped to the canvas but not the felt ellipse. hole_row_params now
  bounds rows by the felt at their mid height and re-checks plates after
  the clamp.
- Rim rows whose lane can't clear the seat above's plate at the floor
  scale fall back to below-the-panel placement (tracked in _rim_fallback
  so hand labels stay on the card-free side); the plate-shrink floor
  drops to 0.5 as a last resort so tiny windows never cover a plate.
- Row-vs-row collisions (new, exposed by the felt clamp): plan_rows now
  places rows sequentially with earlier rows as obstacles (slide within
  the felt band, bounded so a row never orphans from its seat, else
  shrink), then re-plans the whole table at the smallest scale the first
  pass needed — ONE uniform card size per scene (mixed sizes read as a
  bug) — and both shrink paths preserve the pot/board cap.
- Help screen: "Good to know" divider ran through the info cards' top
  edges (pre-existing); rules pitch 68 -> 64 and cards start 14px under
  the rule. qa_look: settings/help now captured at the design size
  (they had silently inherited the wide refit) and the draw-discard
  capture renders with animations off (it was racing the deal animation,
  which read as broken layout).

Verification: a 50-combination geometry matrix (5 canvas sizes x 2-9
seats x 2/4/5-card games) reports zero row/plate/row-row overlaps and
uniform scales; QA-LOOK/qa_run/qa_ui/qa_chat PASS; 57/57 tests OK; final
visual judge pass on 9p both sizes, omaha, draw discard/showdown, help,
settings, bar narrow: all PASS.

---

Round 9 addendum 2 — 2026-09-19 (Royale chips)

User asked for the chips from the reference stills. CHIP_COLORS became
(base, edge-spot, denomination) triplets in a film-inspired palette —
charcoal/gold 500, royal blue/ivory 100, crimson/pink 25, pink/ivory 5,
ivory/gold 1 (the green chip is gone) — with chip_breakdown unchanged in
shape for its consumers and a new chip_edge() lookup. Two shared painters
replaced the four ad-hoc flat-ellipse sites: theme.draw_chip (top-down
face: shaded disc, six rotating edge spots, inner ring, center pip) and
theme.draw_chip_stack (side-view mini stack, largest denomination on
top, edge ticks on the visible rim, slight per-layer jitter). The pot
pill, bet pills and nameplate mini-icons all route through the stack
painter; FlyChip now flies a real chip face whose spots spin as it
travels (spin = progress-driven). Visual judge pass on the 9p and
your-turn captures (pixel-level crops): overall PASS — ticks crisp,
palette correct, no green, nothing clipped or colliding.

---


Round 8 — 2026-09-19

## 1. Project status / assessment

Full visual re-theme inspired by a classic high-roller casino film —
the high-roller room: warm near-black marble chrome, champagne-gold trim,
deep petrol-teal felt, ivory cards with black-and-gold backs, and an
elegant letterspaced Palatino serif for display text. The Royale look
replaces the previous classic-casino palette as the single default theme
(no theme-switch machinery was added); everything stays vector-drawn and
there are no engine, net or sound behavior changes. The round also swept
the ~150 hardcoded RGB tuples that lived outside theme.py into named
constants, restoring the README contract that all colors live in one
place.

## 2. Goals, completed work, verification

- **Palette (`gfx/theme.py`):** every constant retuned — chrome to warm
  near-black (BACKGROUND 14,15,17; bronze BORDER), ACCENT to champagne
  (222,186,110) with brass ACCENT_DIM, felt to deep petrol
  (12,74,70 → 5,35,33) under an espresso rim, RED_SUIT to deep crimson,
  YOUR_TURN/TURN_GLOW to champagne (the acting player's ring glows gold;
  winner and turn states never co-occur, so the golds don't collide).
  New constants now own everything that used to be inline: PILL_BG /
  DANGER_BG / RESULTS_BG / HINT_BG / CHAT_INPUT_BG / BET_PILL_BG /
  OVERLAY_BG / FADE / INK, button variants (SELECTED_*, DANGER_BTN_*,
  BTN_DISABLED_*, BTN_TEXT_DARK), BACKDROP_TOP/BOTTOM, and the nameplate
  state gradients (PLATE_WINNER/TURN/FOLDED_*, PLATE_DIM_TEXT*, dealer
  button ivory). `draw_pill`'s default fill now routes through PILL_BG.
- **Typography (`gfx/fonts.py`, `ui/widgets.py`):** display serif stack
  is now palatino linotype → book antiqua → palatino → georgia fallback;
  new `text_tracked()` helper renders letterspaced display text (per-glyph
  advance) for the Royale title treatment. Its first version centered x
  but treated y as the glyph top, dropping the menu hero ~40 px into the
  ornament — caught in the qa_look menu shot and fixed (center now offsets
  by half the font height).
- **Menu (`ui/menu.py`):** hero "PyPoker" double-rendered as tracked
  champagne serif over a warm INK shadow; top hairline, footer strip and
  error pill routed through theme; tagline nods to the brief ("High-stakes
  poker · …").
- **Backdrop (`ui/backdrop.py`):** gradient endpoints from theme
  (BACKDROP_TOP/BOTTOM), giant suit glyphs re-inked in champagne at alpha
  11 (the title-sequence card motif).
- **Table (`gfx/table.py`):** nameplate winner/turn/folded gradients,
  folded dim text, dealer button, status/bet pill fills, chip-icon
  outlines and hand-label backing all read from theme; the warm light
  pool automatically re-warms with the champagne ACCENT; felt darkened
  one step after the first shot review to sit deeper under the gold
  betting line.
- **Cards (`gfx/cardart.py`):** card back is now near-black with the
  charcoal crosshatch and champagne double pinstripe; the center spade
  emblem color became CARD_BACK_EMBLEM (was hardcoded).
- **Chrome (`ui/widgets.py`, `ui/game_screen.py`, `ui/settings.py`,
  `ui/help.py`, `ui/app.py`, `gfx/anim.py`):** Button danger/selected/
  disabled variants and hover mixes, Toggle on-track (green → champagne,
  matching the gold selection language), Slider ring/grip, all game-screen
  pills and the game-over overlay, screen fade, side-panel hairlines and
  FlyChip rims pulled into theme. Help gained one flavor line under the
  title ("The drink is shaken, not stirred. The table is another
  matter."); window caption and gold-spade icon intentionally unchanged.
- **Verification:** 73/73 unit tests · `qa_run.py` PASS · `qa_ui.py`
  PASS · `qa_chat.py` PASS · `qa_look.py` PASS with every
  `qa/shots/look_*.png` reviewed by eye (menu hero overlap fixed, felt
  darkened one step, otherwise tuned once) · `qa_report.py` OVERALL:
  PASS.

## 3. ZCode session summary

One-look re-theme executed top-down from the palette: theme.py first,
then fonts/widgets, then materials (backdrop, table, cards), then the
screens. Two defects were caught by the shot review loop (text_tracked
center-y bug, felt brightness) and fixed before the gate. No engine, net
or sound changes; single default theme, no new settings.

## 4. Next-phase priorities

1. Narrow-window responsive layout (fixed 270 px sidebar under ~1100 px).
2. Best-five-card emphasis on the winning seat at showdown.
3. Felt color variants + card-back choices in Settings (a Royale-vs-
   Classic switch would also need cache invalidation across felt, panels,
   cards, backdrop and fonts).
4. In-app hand-history viewer.
5. Master volume control + a distinct check sound.

---

Round 8 addendum — 2026-09-19 (background music)

User request: use a user-provided clip as background music. New `Music` class in `gfx/sound.py` streams
`music/background.mp3` through `pygame.mixer.music`
(loops=-1) at background volume 0.35 under the synthesized SFX; silent
no-op when the mixer is unavailable or the file is missing. New
`music: bool` setting (config.json, default on) with a "Music" toggle on
the Settings screen (right column, beside Hand hints) that starts/stops
playback live via `Music.set_enabled`; menu footer status line now shows
`music on/off`. QA harnesses pass `music=False` to stay headless-silent.
Verified: 73/73 unit tests; headless smoke — track loads and plays,
toggle off stops and toggle on restarts, menu + settings render clean.

---

Round 7 addendum — 2026-09-19 (window fit + resize)

User-reported: the game launched as a fixed 1280x800 window that neither
filled the screen nor could be resized. `App._make_display` now opens
windowed mode as `SCALED | RESIZABLE` and maximizes it on launch
(`_fit_window`); `PYGAME_FORCE_SCALE=photo` enables smooth fractional
scaling, and `SDL_WINDOWS_DPI_AWARENESS=permonitorv2` makes the process
DPI-aware so SDL sees real desktop pixels (no 125%-scale bitmap-stretch
blur, and the fitted window reaches the full physical resolution). The
logical surface stays `theme.WINDOW_SIZE`, so no layout code changed;
`WINDOWRESIZED` just re-grabs the display surface. F11 fullscreen path
unchanged (verified headless: toggle on/off + no-op guard). 73/73 unit
tests, `qa_look` PASS; live-verified on the desktop: launches maximized
filling the screen with letterbox bands that blend into the backdrop,
restore keeps 1280x800, and clicks map correctly after size changes.
Follow-up user report: the "Host LAN game" button clipped the panel's
second description line (text bottom ~477 vs button top 474). The two
description lines moved up (436/454) and the button down (480), leaving
the Host-IP row and panel margins untouched.
Second follow-up: the felt's "warm pool of light" was one flat
alpha-30 ellipse inflated 190x150, which showed past the rim as a
hard-edged brown halo on the dark backdrop. Replaced with 8 stacked
ellipses (outermost first) fading alpha 1 -> 7 toward the rim, so the
pool fades out smoothly and stays mostly behind the wood.
Known pygame constraint: a SCALED window will not shrink below the
1280x800 logical size (pygame clamps it), so very small screens get a
1280x800 window rather than a scaled-down one.

---

Round 7 — 2026-09-19

## 1. Project status / assessment

Production-readiness pass over the Round-6 GUI: a code-level audit plus a
shot-by-shot review produced a defect backlog (5 P1 user-visible flaws, 16
inconsistencies), everything was fixed, and the loop re-verified with full
QA + visual review. The pass also caught and fixed three real rendering
bugs (watermark brightness, backdrop cache key, unscaled deal delays). No
engine, net or sound behavior changes.

## 2. Goals, completed work, verification

- **Nameplate clamp (`gfx/table.py`):** long player names are truncated at
  word boundaries via the existing `_fit_line` so they never collide with
  the bot style tag or action label; proven by a new `qa_look` scenario
  with a 24-character name.
- **Results pill:** 4-way splits no longer silently drop winners — main
  line + up to two subs, then a "… and N more (see log)" dim line, keeping
  the pill inside the reserved top band.
- **Chat entry bar (`ui/game_screen.py`):** restyled onto `theme.draw_pill`
  with a real blinking caret (was an ad-hoc rect with a fake "_" caret);
  `qa_chat.py` now saves `chat_input_open.png` while the input is open —
  it was the only interactive state with zero visual coverage.
- **Text inputs (`ui/widgets.py`):** overflow clips to the field with the
  tail (and caret) pinned right; menu IP field is numeric-only. Toggle knob
  now slides with a ~100 ms ease instead of jumping.
- **Draw-phase selection ring** switched from red to the gold accent
  system.
- **Side panels:** action log / chat get the shadow + gradient backing;
  unified 18 px line stepping; chat gained the log's age fade; the log's
  "you win" highlight actually works now (it compared against the literal
  string "You"; it takes the viewer's name).
- **Money formatting:** `theme.fmt()` adds thousands separators everywhere
  chips appear — pot, stacks, bet pills, Call/Raise buttons, results,
  game-over, menu footer.
- **Game-over overlay:** single outer gold ring instead of stacked borders,
  consistent text sizes, gold "Back to menu", and the bar's duplicate
  Leave-table button is suppressed while it shows.
- **Menu:** "Connecting to {ip}…" feedback is drawn before the blocking
  join poll; join errors use the pill-toast style.
- **Window icon (`ui/app.py`):** small procedural gold-spade icon (no more
  default pygame icon); `ui/backdrop.py` extracted so menu/settings/help
  share one vignette+glow+suits backdrop with a cache that clears on
  pygame restart.
- **Rendering correctness:** the felt watermark's old double-alpha
  application made it near-invisible, and the Round-6 "fix" made it 15×
  too bright — now a single explicit alpha (draw mode exposes it since
  there is no board to hide it behind). Deal/showdown animation delays now
  scale with `anim_scale`, so "fast" hands actually settle ~2× sooner.
- **Hygiene:** "ALL-IN"/"All-in" unified; arrow-key raise step matches the
  slider step; pulses gate off when animations are off; winner chip flights
  ordered deterministically; bar gradient derived from theme constants;
  serif title line; MoveCard allocates its shadow once.

## 3. ZCode session summary

Audit-driven hardening loop: fixed every user-visible flaw and
inconsistency found (name clamping, split-pot results, chat input styling,
input clipping, formatting, overlay cleanup, window icon) and corrected
three rendering bugs the re-review surfaced. Exit checklist (no overlaps,
one visual language, all states styled, formatted money, all suites green
+ eyeball review) is met.

## 4. Next-phase priorities

1. Narrow-window responsive layout (fixed 270 px sidebar under ~1100 px).
2. Best-five-card emphasis on the winning seat at showdown.
3. Felt color variants + card-back choices in Settings.
4. In-app hand-history viewer.
5. Master volume control + a distinct check sound.

---

Round 6 — 2026-09-18

## 1. Project status / assessment

Second GUI polish pass ("deepen the casino look" + tasteful motion), driven
by a visual review of `qa/shots/*.png`. Fixed every layout collision the
shots exposed (banners over the board, showdown rows clipping off-screen,
floating controls in dead space), reworked the game chrome around a docked
action bar, and upgraded materials/menu. No engine, net or sound changes;
everything stays vector-drawn. New `tools/qa_look.py` gives the static
screens + layout-critical table states a committed generator (the old
`look_*.png` had none).

## 2. Goals, completed work, verification

- **Table layout v2 (`gfx/table.py`):** reserved top band (title +
  hand-results pill, `theme.HEADER_Y/RESULTS_Y`) and docked bottom bar
  (`theme.BAR_H`); seat clusters sized to live between them. Status
  banners ("Your turn" / "Waiting for X" / draw prompt) became small pills
  attached to the acting player's nameplate (`draw_status_pill`) — the old
  banner pill rendered on top of the board cards. Hand results moved to the
  top band with a scale/fade entrance (0.25 s, anim_scale-aware).
- **Adaptive hole-card rows:** `hole_row_params(anchor, count)` is the one
  source of truth for row position/size — cards, hit tests and deal/showdown
  animations all read it. 4/5-card hands scale down (floor 0.62) to fit the
  felt lane and clear the board/pot; side rows bias toward center; rows
  clamp inside the play area and the felt ellipse. Top-half *side* seats
  point rows at the rim (above the panel) when there is headroom
  (`_rim_side_row`), so their lane never collides with the neighbouring
  seat's row; their hand labels flip to the center side. Fixes the
  off-screen rows in Omaha/Draw showdowns and the Round-5 "8-player
  draw/stud graze" residual.
- **Bug fixes found by the new QA shots:** bot hole-card backs vanished
  after the deal animation (draw path iterated parsed cards — empty for
  hidden seats; now `draw_hole_cards` takes a count and renders backs);
  seat anchors truncated instead of rounded, so `sin(2π) = -1e-16` put the
  right-side seat 1 px above center and flipped its card row side.
- **Docked action bar (`ui/game_screen.py`):** one gradient bar with a gold
  hairline hosts Fold / Check-Call / Raise (gold primary) on your turn, the
  raise slider + Min/½ Pot/Pot/All-in presets, "Stand pat"/Replace during
  the draw, "Next hand" at hand-over, and Leave table always — no more
  floating buttons over dead space in any state. Restyled hint pill
  (stacks under the turn pill), error toast, top-left info line.
- **Materials:** felt layer now pre-renders a corner vignette + warm light
  pool + fine deterministic texture; rim bevel and edge dip; shared
  `theme.draw_pill` backing for every floating label; gradient nameplates
  per state (normal/turn/folded/winner); sidebar backing strip.
- **Cards (`gfx/cardart.py`):** court cards get a double hairline frame with
  separated letter/suit (no more overlap mush), aces a fine ring, 7–10 pips
  slightly smaller.
- **Widgets (`ui/widgets.py`):** selection accent is gold everywhere;
  `primary=True` gold buttons (Play vs Bots, Host, Raise, Next hand, Save &
  Back, Stand pat); Toggle is now a sliding pill switch; gradient
  `draw_panel`.
- **Menu (`ui/menu.py`):** vignette + radial gold glow backdrop (rings drawn
  on SRCALPHA — alpha is ignored on opaque surfaces, the first attempt
  banded), shadowed serif hero with flourish ornament, one aligned 800 px
  grid (mode segmented row, name/bots/difficulty/blinds baseline row,
  equal-height Local/LAN panels), footer strip with stats + settings
  summary. Settings: label/control grid with section rules. Help: section
  rules, key-cap shortcut chips, card-backed "Good to know" grid.
- **Motion (`ui/app.py`):** ~0.16 s fade on push/pop (skipped when
  animations off); results-pill entrance; existing tweens unchanged.
- **Verification:** 73/73 unit tests; `tools/qa_run.py` 6/6 scenarios;
  `tools/qa_ui.py` PASS (bar rects are re-laid-out per frame, so the
  coordinate-driven script needed no changes); `tools/qa_chat.py` PASS;
  new `tools/qa_look.py` PASS with JSON state dumps beside each capture —
  `qa_report.py` OVERALL: PASS. Every `look_*.png` reviewed by eye this
  round: 2p/3p/6p betting, draw discard, holdem/omaha/draw showdowns,
  menu/settings/help all collision-free.

## 3. ZCode session summary

QA-driven polish round: re-zoned banners, adaptive showdown rows, docked
action bar, material/menu/widget upgrades, screen fades, and a new
`qa_look` capture harness that caught (and now guards) three real layout
bugs.

## 4. Next-phase priorities

1. Narrow-window responsive layout (the fixed 270 px sidebar wastes space
   under ~1100 px logical widths).
2. Winner highlight sweep on the winning seat's cards (best-five emphasis).
3. Per-table felt color variants + card-back choices in Settings.
4. History viewer screen in-app (currently CLI-only via
   `tools/history_view.py`).
5. Animated chip stacks next to nameplates (stack changes visibly count).

---

Round 5 — 2026-09-18

## 1. Project status / assessment

GUI improvement round ("refined classic casino" direction), covering visual
polish, layout fixes, micro-interactions and render performance. No engine,
net or sound changes; everything stays vector-drawn.

## 2. Goals, completed work, verification

- **Font cache (`gfx/fonts.py`, new):** every `pygame.font.SysFont` call site
  (widgets, table, game screen, menu, help) now goes through a memoized
  `font(size, bold, serif)`; serif Georgia stack for titles/stack numbers.
  Cache is cleared on `pygame.init()` in `App` — stale Font objects across a
  pygame restart segfaulted the multi-scenario QA runs (found via
  faulthandler, fixed).
- **Layout fixes (`gfx/table.py`):** fixed right sidebar (`theme.SIDEBAR_W`)
  reserved for the action-log/chat panels; felt, seats and board center on
  the remaining play area, so seats never slide under the panels (old
  `rx = 0.40w` collided for 4+ players). Hole cards moved to a deeper lane
  (`CARD_OFF 100`) with bet pills in their own lane (`PILL_OFF 41`,
  `bet_pill_pos()`), ending the pill-over-cards overlap. Board nudged to
  0.47h and the pot pill re-anchored so top-seat cards clear it. Hand-result
  banner moved from `h*0.13` (brushed top nameplates) to a gold-trimmed pill
  in the banner slot below the board.
- **Visual polish:** richer felt (two-tone rim + highlight, gold pinstripe,
  gold betting line, faint suit watermarks), chip-icon pot pill with serif
  gold amount, player panels with mini chip stacks next to the stack,
  dimmed folded seats, pulsing turn glow ring, softened winner glow,
  word-boundary log truncation with older-line fade, refined card faces
  (cream gradient, hairline frame, serif ranks, framed J/Q/K letters) and
  card backs (gold pinstripes, dim crosshatch, spade emblem), restyled menu
  (gradient bg + suit watermarks, serif title, `draw_panel` helper),
  settings/help panels.
- **Micro-interactions (`ui/widgets.py`, `ui/game_screen.py`):** eased
  130 ms hover transitions + pressed-in state on buttons, gradient sheen,
  slider grip/hover ring, blinking text-input caret with focus glow,
  animated pot count-up (respects `anim_scale = off`), translucent live
  "Raise to N" ghost pill while the raise slider is dragged, draw-phase
  hole-card hover lift, hit-testing now via `TableRenderer.hole_row_rect()`.

Verification: **73/73 unit tests · `qa_run.py` 6/6 scenarios PASS ·
`qa_ui.py` PASS**; regenerated `qa/shots/*.png` (+ `look_menu/settings/help`)
reviewed for every screen.

## 3. Unresolved issues / risks, next-phase priorities

Unchanged from Round 4, plus: in 8-player draw/stud the wide 5-card hole rows
can still graze the board (pre-existing, rare); side panels overlap nothing
by design now, but on very narrow windowed sizes the sidebar is fixed-width.

---

Round 4 — 2026-09-16

## 1. Project status / assessment

PyPoker is a pygame desktop poker game (Texas Hold'em, Omaha, Five-Card Draw,
5-Card Stud showdown) with a zero-dependency card library (`pokerlib/`), a
headless engine (`engine/`), vector-drawn gfx (`gfx/`), LAN multiplayer
(`net/`), and a pygame UI (`ui/`). Run with `python main.py` (`--demo` for a
bot autoplay show).

At round start the project was **fully green** (Round 3, 2026-09-10): the
baseline QA gate re-run by an agent confirmed **57/57 unit tests · soak 5/5
modes · UI interactions 10/10 · LAN chat 11/11 · `qa_report.py` OVERALL: PASS
(64 s)** with no open bugs — only the low-priority risks logged in the Round-3
handover (silent `except: pass` on illegal client actions, decorative seat
cap, no guest error feedback).

**Decision for this round:** the phase is stable, so per the worklog's own
next-round priorities we shipped **four feature groups**: tournament blinds
(priority 4), bot personalities + difficulty (priority 2), LAN seat caps +
guest error feedback (priority 1), and hand-history export (priority 5).
Priority 3 (snapshot delta compression) remains intentionally deferred — LAN
play shows no need for it yet.

## 2. Goals, completed work, verification

Goals: land the four feature groups with tests, docs and an extended QA
pipeline, all green. Achieved.

### Feature group 1 — Tournament blinds (escalating blinds)
- `engine/base.py`: `GameEngine` accepts `blind_schedule` +
  `hands_per_level` (default 8). `_apply_blind_schedule()` runs right after
  the `hand_start` event, moves `small_blind`/`big_blind` up a level, resets
  `min_raise`, and emits a `blinds_up` event ("Blinds up: 20/40"). New
  module helper `make_blind_schedule(sb, bb, levels=6)` produces the classic
  ×1, 2, 3, 5, 8, 12 progression; `blinds_level` tracks the current level.
  Exported from `engine`.
- `engine/snapshot.py`: snapshots now carry `"blinds": [sb, bb]` and
  `"blind_level"`; `humanize_events` renders the `blinds_up` log line.
- UI: the table title shows `blinds X/Y (level N)`; menu button
  "Blinds: Static/Rising" plus a "Tournament blinds" toggle in Settings
  (persisted as `tournament_blinds` in `config.json`). The schedule flows
  through `LocalConnection`, `App.start_hosting`, and `PokerServer`, so a
  LAN host's schedule applies to every guest.

### Feature group 2 — Bot personalities + difficulty
- `engine/bot.py`: `STYLE_PRESETS` — **Rock** (tight), **Steady**,
  **Shark** (aggressive), **Fish** (loose) — each with aggression / bluff /
  looseness ranges. `BotBrain(style=..., loose=...)` is backward compatible
  (explicit knobs still win; unknown styles fall back to Steady). New
  `make_brain(difficulty, rng)` factory scales a style by
  `DIFFICULTY_SCALE` (easy = passive/transparent, hard = aggressive/tricky).
  Looseness widens the calling window (`pot_odds + 0.1 - loose * 0.35`).
- `Player.style` field → snapshot per-player `"style"` → small tag on bot
  nameplates (`gfx/table.py draw_player_panel(tag=...)`).
- Menu button "Level: Easy/Normal/Hard" (cycles + persists `difficulty`),
  also settable in Settings. Both `LocalConnection` and `PokerServer` build
  bot brains via `make_brain` and stamp `p.style`.

### Feature group 3 — LAN seat cap + guest error feedback
- `net/server.py`: `PokerServer` now enforces `num_seats` (the menu hosts
  with `bots + 5` seats). An over-cap join receives
  `{"type": "rejected", "reason": "Table is full"}` and is disconnected.
- The two silent `except: pass` blocks in `_handle_message` are gone:
  illegal actions, bad discard requests and out-of-turn actions now send
  `{"type": "error", "text": ...}` to the offending client.
- `net/client.py` handles both control messages (`join_error`,
  `last_error = (monotonic, text)`). The menu's Join flow waits briefly and
  shows refusals as a red status line; `GameScreen` draws a 3-second error
  toast for in-game errors (via `getattr(conn, "last_error", None)`, so
  local play is unaffected).

### Feature group 4 — Hand-history export
- New `ui/history.py` (pygame-free): `build_history_entry(state)` turns a
  hand-end snapshot into a record (ts, mode, hand #, blinds, pot, winners
  with hand names, final stacks, action log); `append_history` writes JSON
  lines to `history/history.jsonl`; `load_history` reads the tail
  tolerantly.
- `GameScreen._record_history` appends on every hand-over transition,
  gated by the same `_stats_enabled()` check as stats (demo/autoplay/QA
  seats are never recorded). `tools/qa_ui.py` redirects the history path to
  `qa/` exactly like it already did for stats.
- New CLI: `python tools/history_view.py -n 10` pretty-prints the last N
  hands. Help screen documents the file location.

### Docs & QA infrastructure
- README: new features documented (difficulty, personalities, tournament
  blinds, seat cap/error behavior, history + viewer), test count 73.
- `ui/help.py` rewritten layout: rules, one-line shortcuts, and a
  "Good to know" 2×2 grid (personalities, tournament blinds, hand history,
  LAN notes).
- `tools/qa_run.py`: new **`holdem_tour`** soak scenario
  (`blind_schedule=make_blind_schedule(10, 20, levels=4)`,
  `hands_per_level=2`) whose pass criterion requires ≥2 distinct blind
  levels seen on screen; per-scenario screenshot stems so the tour captures
  no longer overwrite the plain holdem ones; results include `blinds_seen`.
- `qa_report.py` needed no changes — the extra scenario flows through the
  existing soak section.

### Verification
- New `tests/test_round4.py` (16 tests): schedule progression / escalation
  on hand 3 / min-raise following the new big blind (min_raise_to = 2×BB) /
  level cap / snapshot+log; style preset ranges + explicit-knob override +
  unknown-style fallback; `make_brain` easy-vs-hard aggression & bluff
  scaling; `LocalConnection` style wiring + snapshot surfacing; looseness
  widening the call window (tight folds, loose calls the same spot);
  full-table join rejection with reason + player list unchanged; illegal
  action → error message; server bot styles; history entry build +
  append/load roundtrip + broken-file tolerance; settings clamp for the new
  keys.
- Full suite **73/73 green**; all modules compile clean.
- Headless smoke (SDL dummy): tournament blinds escalate on screen
  (10/20 → 20/40 → 30/60), bots carry style tags, history records exactly
  one sequential entry per completed hand ([1..19] verified), menu and
  Settings toggles persist to `config.json` (user config restored after).
- Full QA pipeline (agent-run) **OVERALL: PASS** — unit 73/73 · soak 6/6
  scenarios 0 errors (`holdem_tour`: 5 hands,
  `blinds_seen=[[10,20],[20,40],[30,60]]`, chips conserved) · UI
  interactions 10/10 · LAN chat 11/11. Final `qa/report.html` regenerated
  with fresh per-scenario screenshots after the naming fix.

## 3. Unresolved issues / risks, next-phase priorities

Risks / known limitations:
- Bot styles affect betting only; `decide_discard` (draw mode) is still
  style-agnostic. Difficulty scaling is a heuristic multiplier, not
  opponent modeling.
- `history/history.jsonl` is append-only and unbounded — fine for casual
  play; rotation or size cap would be the first cleanup if it grows.
- Stud mode with tournament blinds enabled shows blinds in the title even
  though stud posts none (cosmetic; schedule mutates the values but stud's
  overridden `_post_blinds_and_antes` ignores them).
- The duel soak scenario still writes screenshots under the plain `holdem`
  stem (pre-existing label default); the dedicated tour stem is fixed, the
  duel one is cosmetic only.
- Full snapshot per client per host frame remains the LAN protocol; delta
  compression still deferred (priority 3 from Round 3).
- A full table now refuses extra joins by design — hosts who want more
  humans raise the bot count (seats = bots + 5) before hosting.
- Pre-existing cosmetic overlaps spotted during screenshot review (not
  Round-4 regressions): the hand-over results banner can brush the top
  nameplate, and with 3+ players the right-side seat panel sits under the
  action-log panel. Worth a layout pass alongside the replay viewer.
- If this ever becomes a repo: ignore `qa/`, `history/`, `config.json`,
  `stats.json`, `__pycache__/`.

Suggested next-round priorities:
1. In-game hand-history replay (the jsonl records + engine events are the
   raw material; a "last hand" overlay or replay screen).
2. Style-aware draw strategy (`decide_discard` per personality) and
   difficulty affecting discard aggression.
3. Blind-up ceremony: banner/animation + optional ante escalation for the
   tournament mode.
4. Snapshot delta compression or hz-throttling if LAN play ever feels
   heavy.
5. Bot chat barks (personality-flavored one-liners via the existing chat
   pipeline) for table flavor.

---

# Archive — Round 3 (2026-09-10)

## Status then
Fixed 10 bugs (qa_report crash + root-sys.path, qa_ui NameError, per-hand
event scoping, uncontested results schema, LAN reconnect identity, hints
toggle, dead chip_breakdown, test fixes) and shipped 3 features: LAN table
chat (T-key, 140-char cap, history tail in snapshots), bot AI upgrade (real
pot odds, opponent discount, strategic draw exchanges), session + all-time
stats (stats.json, game-over overlay + menu footer). New tests
`tests/test_round3.py` (15) → 57/57 green; QA pipeline OVERALL: PASS with
generated `qa/report.html`; LAN chat UI QA (`tools/qa_chat.py`) 11/11.

Full details of Round 3 live in the git-less history of this file's previous
revision; the Round-3 next-phase priority list (seats/errors, personalities,
tournament blinds, history export) is what Round 4 implemented.

---

# Ship prep — 2026-10-24

Uncommitted work after the Mau-Mau commit, now committed: named bots
(`bot_name`) in local and LAN play; card faces redrawn (smaller corner
indexes, pip layouts clear of the index, no face/ace frames); settings
screen re-laid out to fit 768px tall, Esc and Back both save; `MIN_WINDOW`
1366x768 floor on resize; hosting reports an error when port 7007 is busy
instead of crashing; `Slider(label_above=)`. New `tests/test_table_layout.py`.

# Open items closed — 2026-10-24

Music file renamed to a neutral `music/background.mp3` (`_MUSIC_TRACK`); worklog/README third-party references genericized. 3-player tables seat both bots mid-height (`seat_anchors`) so their card rows sit above their nameplates instead of pooling at the top rim. Mau-Mau shot re-captured after the deal animation settled (the earlier stray card was mid-flight).

# Review fixes + docs refresh — 2026-12-01

Code/UI/UX/multiplayer/pokerlib review, then fixed what it confirmed:
Mau-Mau crashed dealing 7-9 players (and ~13% of 6-player starts) — hands
shrink to 4/3 cards at big tables and an all-special stock still yields a
starter; a lone player with chips is no longer prompted every street once
everyone else is all-in (board runs out; BB gets no option alone); all-in
players now draw in Five-Card Draw; the LAN host no longer blocks on a slow
or stalled guest (per-guest `_Outbox` sender thread, newest state only,
unchanged states not re-sent). `qa_ui.py` chip check updated to film-scale
stacks; stats line formats money. New `tests/test_round12.py` (6) → 123
green; QA-UI, QA-RUN, QA-LOOK pass.

Docs: README updated (rules, shortcuts, money scale, architecture, QA
tools); `docs/images/` re-captured from the current build (the old shots
predated the casino-room backdrop); `docs/preview/` art sheets regenerated
by the new `tools/docs_preview.py` (the old sheets showed the dark room and
pre-rework chips); `qa_look.py` captures against seeded stats.

Still open from the review: LAN turn timer and mid-hand reconnect/forfeit,
seat takeover by name, Mau-Mau mid-hand joiners, Stud results computed in
the UI (no ante, chips never move), showdown banner uses the category name,
½-pot/pot presets mis-sized, card ownership at 7-9 seats.

# Review open items closed — 2026-12-01

All seven items left open by the review are fixed:
- **Showdown banner** names the hand: pot results carry `full_name`
  ("Pair of Kings"), so the banner, history and log agree with the seat labels.
- **½ Pot / Pot presets** were mis-sized (the raise-to total left out the
  player's own street bet; ½ Pot double-added the call). The snapshot's
  `legal` now carries engine-computed `pot_to` / `half_pot_to`
  (current bet + the pot after calling, or half of it), clamped to the
  min/max raise; the UI just reads them, LAN guests included.
- **5-Card Stud** posts an ante (the big blind, so rising blinds raise it),
  the engine builds and awards a real pot, chips move and players can bust.
  The UI's own Stud scoring is gone; the title shows the ante.
- **Mau-Mau mid-hand joiners** (WAITING, no cards) are skipped in turn order;
  before, a joiner got turns with an empty hand and could "win" by drawing
  one card and playing it.
- **LAN turn clock**: every human (host included) has `turn_limit` (45 s)
  per decision; a dropped guest's turn waits `disconnect_grace` (10 s). Then
  the server stands pat / checks / folds / draws for them and says so in
  chat. The clock restarts on every engine event and ticks on `update(dt)`;
  snapshots carry `turn_left`, shown on the status pill.
- **Seat takeover by name** closed: clients send a secret seat key
  (`token`, one per running game) and only that key reclaims a seat — with
  its cards, bets and chips, replacing a still-"alive" stale connection.
  Names and player ids are public and claim nothing; a duplicate name joins
  as "Name 2". Brand-new seats joining mid-hand sit out; reclaimed seats are
  left untouched. A full table refuses new players (abandoned seats keep
  their chips and are auto-folded by the clock). Old clients without a key
  can still join, as new players.
- **Card ownership at 7-9 seats**: rows stay ~31 px off their plate (bet
  lane), so a neighbour's plate can be nearer. Such rows now get a brass
  tether to their owner (`TableRenderer.row_tether`); a layout test checks
  every row for 2-9 seats, 2/4/5 cards, three window sizes.
New `tests/test_round13.py` (10) + ownership layout test; round-2/3 LAN
reconnect tests now use the seat key → 134 green; QA report PASS.

# Release v0.0.7 — 2026-12-01

Published at https://github.com/AmirrezaAminrad/PyPoker (public; history is
a single "Initial commit", tag `v0.0.7`), with a Windows exe on the
[v0.0.7 release](https://github.com/AmirrezaAminrad/PyPoker/releases/tag/v0.0.7).
- **Version**: `appinfo.VERSION = "0.0.7"`; `python main.py --version`; the
  menu footer shows `v0.0.7`.
- **Exe**: one-file PyInstaller build (`PyPoker007.exe`, ~17 MB, windowed,
  unsigned). `appinfo.APP_DIR` is the exe's folder when frozen (else the
  project root), so `config.json`, `stats.json`, `history/` and `music/` sit
  beside the exe instead of PyInstaller's temp dir, which is deleted on exit.
  Smoke-tested locally on a real display; the frozen exe crashes under SDL's
  dummy video driver (source runs fine there), so headless runs of the exe
  itself are not possible.
- **CI**: `.github/workflows/ci.yml` runs the unit suite on Ubuntu, Python
  3.11, dummy SDL drivers, on every push and PR.
- **Release**: `.github/workflows/release.yml` on `v*` tags (Windows): fails
  unless the tag equals `v` + `appinfo.VERSION`, runs the tests, builds the
  exe and publishes it with `gh release create --generate-notes`.
- **LAN fix found by CI**: on Linux/macOS, `close()` on a socket another
  thread is blocked reading neither wakes that thread nor sends FIN, so the
  host never saw a guest leave (seat stuck, rejoin refused as "Table is
  full"). Client close and server stop now `shutdown()` first (`_hang_up`).
- **README**: badges (release, CI, Python, pygame, license), Download and
  Releasing sections, captioned screenshots, art previews, full deck inline.
  Screenshots in `docs/images/` are re-captured from the release build
  (`qa_look.py`; Mau-Mau from `qa_run.py`).

To cut the next release: bump `VERSION` in `appinfo.py`, commit, then
`git tag vX.Y.Z` and `git push origin vX.Y.Z`.

