"""Game screen: renders a snapshot from any Connection (local or LAN) and
sends player actions back through it.

Also drives connection updates (bot thinking), cosmetic animations (card
deals, board flips, chip flights, winner glow), the action log, the raise
slider, the hand-strength hint, and the game-over overlay.
"""
from __future__ import annotations

import time

import pygame

from gfx import fonts, theme
from gfx.anim import Animations, FlipCard, FlyChip, MoveCard, ShuffleDeck
from gfx.table import TableRenderer, FACE_UP_W, FACE_UP_H
from engine.local_conn import LocalConnection

from .history import append_history, build_history_entry
from .stats import load_stats, record_hand, save_stats, summary_line
from .widgets import Button, Slider, draw_panel, text

HINT_MODES = ("Texas Hold'em", "Omaha", "Five-Card Draw", "5-Card Stud")
BOARD_MODES = ("Texas Hold'em", "Omaha")    # games with community cards

# Street names for the title line; stud ("showdown") and Mau-Mau ("play")
# have no streets worth naming.
STREET_NAMES = {"preflop": "Pre-flop", "flop": "Flop", "turn": "Turn",
                "river": "River", "draw": "Draw", "postdraw": "Final bet"}
FLASH_S = 0.55       # nameplate action flash length at normal animation speed

# The bet-sizing presets anchor right, ahead of Leave table: they fit only
# when the window clears the slider (ends at 484+220), a 12px gap, the whole
# preset cluster (allin+pot+half+min with gaps) and the Leave-table margin
# (172 = Leave table's 142 + a 30px moat, so All-in is never a near-miss).
PRESETS_MIN_W = (484 + 220 + 12) + (112 + 8 + 74 + 8 + 88 + 8 + 68) + 16   # 1254
# A press this soon after one on a different bar widget is a double-click spill.
CLICK_CARRY_S = 0.45


def _cards(codes: list) -> list:
    from pokerlib import Card
    return [Card.parse(c) for c in codes if c]


def _clock(state) -> str:
    """LAN turn clock suffix for the status pill ('' offline)."""
    left = state.get("turn_left")
    return "" if left is None else f"  ·  {left}s"


def _hidden_board_count(state) -> int:
    """Face-down placeholders so the board shows the street structure."""
    if state["mode"] in ("Texas Hold'em", "Omaha"):
        if state["street"] == "preflop":
            return 5
        if state["street"] == "flop":
            return 2
        if state["street"] == "turn":
            return 1
    return 0


def _chipless(state) -> bool:
    """Modes whose win is a hand, not chips (no pot is built)."""
    return bool(state.get("mau"))


def _results(state) -> list[dict]:
    """The hand's results, as the engine published them."""
    return state.get("results") or []


def street_label(state) -> str:
    """Current betting street for the title line ('' when not applicable)."""
    if state.get("over"):
        return ""
    if state["mode"] == "Five-Card Draw" and state.get("street") == "preflop":
        return "First bet"
    return STREET_NAMES.get(state.get("street"), "")


def _action_label(p: dict) -> tuple[str, str] | None:
    """(label, kind) for the player's last action this street."""
    kind = p.get("last_action")
    if not kind:
        return None
    amt = p.get("last_amount") or 0
    if kind == "fold":
        return "Folded", "fold"
    if kind == "check":
        return "Checked", "check"
    if kind == "call":
        return f"Call {theme.fmt_short(amt)}", "call"
    if kind == "bet":
        return f"Bet {theme.fmt_short(amt)}", "bet"
    if kind == "raise":
        return f"Raise {theme.fmt_short(amt)}", "raise"
    if kind == "all_in":
        return "All-in", "all_in"
    if kind == "draw":
        return f"Drew {amt}", "draw"
    if kind == "play":
        return "Played", "play"
    return kind.capitalize(), kind


class GameScreen:
    def __init__(self, app, connection, *, is_host: bool = False, rematch=None):
        self.app = app
        self.conn = connection
        self.is_host = is_host
        self._rematch = rematch          # game-over "Play again" (local games)
        self._leave_until = 0.0          # while in the future: leave is confirmed
        w, h = app.size
        self.table = TableRenderer(app.card_renderer, app.size)
        self.anim = Animations()
        self._prev: dict | None = None
        self._hole_skip: dict[str, set[int]] = {}
        self._board_skip: set[int] = set()
        self.winners: set[str] = set()
        self.hand_wins = 0
        self._max_hand = 0
        self._turn_started = False
        # table chat (LAN games expose a "chat" key in the snapshot)
        self.chat_open = False
        self.chat_buffer = ""
        # session stats (all-time totals live in ui.stats / stats.json)
        self.session_hands = 0
        self.session_biggest_pot = 0
        self._game_over_recorded = False
        # animated pot total (count-up) + live raise-preview bookkeeping
        self._pot_shown: float | None = None
        self._slider_changed_at = -1e9

        # docked bottom action bar; rects are re-laid-out every draw frame
        # (see _layout_bar) so nothing floats over the table any more
        self.buttons = {
            "fold": Button(pygame.Rect(0, 0, 104, 48), "Fold",
                           self._fold, danger=True, hotkey="F"),
            "check": Button(pygame.Rect(0, 0, 136, 48), "Check",
                            self._check, hotkey="C"),
            "raise": Button(pygame.Rect(0, 0, 176, 48), "Raise",
                            self._raise, primary=True, hotkey="R"),
            "min": Button(pygame.Rect(0, 0, 68, 40), "Min",
                          lambda: self._preset("min")),
            "half": Button(pygame.Rect(0, 0, 88, 40), "½ Pot",
                           lambda: self._preset("half")),
            "pot": Button(pygame.Rect(0, 0, 74, 40), "Pot",
                          lambda: self._preset("pot")),
            "allin": Button(pygame.Rect(0, 0, 112, 40), "All-in",
                            self._allin, hotkey="A"),
        }
        self.raise_slider = Slider(pygame.Rect(0, 0, 220, 44), 0, 100, 0,
                                   step=10, on_change=self._slider_changed,
                                   label_above=True)
        self.replace_btn = Button(pygame.Rect(0, 0, 250, 48),
                                  "Replace selected", self._replace_selected,
                                  primary=True, hotkey="Enter")
        # Mau-Mau bar: draw / pass, plus the suit picker shown after a Jack
        self.draw_btn = Button(pygame.Rect(0, 0, 150, 48), "Draw",
                               lambda: self.conn.send("draw"), primary=True,
                               hotkey="D")
        self.pass_btn = Button(pygame.Rect(0, 0, 120, 48), "Pass",
                               lambda: self.conn.send("check"), hotkey="P")
        self.suit_btns = [Button(pygame.Rect(0, 0, 64, 48), s,
                                 lambda i=i: self._pick_suit(i))
                          for i, s in enumerate("♣♦♥♠")]
        self._jack_idx: int | None = None
        self.new_hand_btn = Button(pygame.Rect(0, 0, 190, 48), "Next hand",
                                   self._next_hand, primary=True, hotkey="N")
        self.menu_btn = Button(pygame.Rect(0, 0, 118, 44), "Leave table",
                               self._leave)
        self.again_btn = Button(pygame.Rect(0, 0, 220, 52), "Play again",
                                self._play_again, primary=True)
        self.bar_rect = pygame.Rect(0, h - theme.BAR_H, w, theme.BAR_H)
        self.selected: set[int] = set()
        self.raise_amount = 0
        self._results_at: float | None = None
        # when each seat last acted (monotonic s) -> nameplate action flash
        self._act_at: dict[str, float] = {}
        # misclick guards: a short-lived notice pill, the two-step "armed"
        # confirm (fold while checking is free) and the last docked-bar click
        self._notice: tuple[float, str, str] | None = None   # (until, text, side)
        self._armed: tuple[str, float] = ("", 0.0)
        self._last_bar_click: tuple[float, tuple[int, int], tuple] | None = None

    # ---------- events ----------

    def handle_event(self, event) -> None:
        state = self.conn.state()
        if not state:
            return
        if self.chat_open:
            self._handle_chat_key(event)
            return
        my_turn = state["actor_id"] == state["viewer_id"] and not state["over"]
        mau = state.get("mau")
        bar_click = event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 \
            and self.bar_rect.collidepoint(event.pos)
        if bar_click and self._is_click_spill(event.pos, state):
            return
        # Only the widgets drawn for the current bar context get events: they
        # share screen space (Fold sits under "Stand pat"), and a click on an
        # invisible one used to send an illegal action.
        if my_turn and mau:
            if self._jack_idx is not None:
                for b in self.suit_btns:
                    b.handle(event)
            else:
                self.draw_btn.handle(event)
                self.pass_btn.handle(event)
        elif my_turn and state.get("can_discard"):
            self.replace_btn.handle(event)
        elif my_turn:
            # Action buttons carry their own on_click handlers.
            for btn in self.buttons.values():
                btn.handle(event)
            legal = state.get("legal") or {}
            if legal.get("can_raise"):
                self.raise_slider.handle(event)
        if bar_click:
            self._last_bar_click = (time.monotonic(), tuple(event.pos),
                                    self._bar_key(state))
        if state.get("over"):
            self.new_hand_btn.handle(event)
        if state.get("game_over") and self._rematch:
            self.again_btn.handle(event)
        self.menu_btn.handle(event)

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and my_turn:
            if mau:
                self._mau_click(event, state)
            else:
                self._maybe_click_cards(event, state)

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_t and state.get("chat") is not None:
                self.chat_open = True
                self.chat_buffer = ""
                return
            if event.key == pygame.K_n and state["over"] \
                    and not state.get("game_over"):
                self._next_hand()
                return
            if my_turn and self._handle_card_key(event, state):
                return
            self._handle_key(event, state)

    def consume_esc(self) -> bool:
        """App-level Esc hook: close the chat input before leaving the table."""
        if self.chat_open:
            self.chat_open = False
            self.chat_buffer = ""
            return True
        return self._leave_guarded()

    def _leave(self) -> None:
        if not self._leave_guarded():
            self.app.pop_screen()

    def _leave_guarded(self) -> bool:
        """Leaving a live table forfeits the session (and ends a hosted one
        for its guests), and Esc / Leave table are one stray tap away. The
        first Esc or click arms a 4 s confirm and returns True; the next one
        leaves. A finished game, a lost connection or no state leaves at once."""
        state = self.conn.state()
        if not state or state.get("game_over") \
                or getattr(self.conn, "connected", True) is False \
                or time.monotonic() < self._leave_until:
            return False
        self._leave_until = time.monotonic() + 4.0
        self._say("Leave this table?  Press Esc again to confirm", 4.0, "right")
        return True

    def _say(self, msg: str, secs: float, side: str = "left") -> None:
        """Short notice pill above the bar (left: by Fold, right: by Leave)."""
        self._notice = (time.monotonic() + secs, msg, side)

    def _confirm(self, what: str, secs: float = 1.6) -> bool:
        """Two-step guard: True when `what` was armed within `secs` (and
        disarms it); otherwise arms it and returns False."""
        now = time.monotonic()
        if self._armed[0] == what and now < self._armed[1]:
            self._armed = ("", 0.0)
            return True
        self._armed = (what, now + secs)
        return False

    @staticmethod
    def _bar_key(state) -> tuple:
        """Identity of the docked bar's widget set: it changes whenever the
        buttons under the cursor change (new hand, turn passes, draw phase)."""
        return (state["hand_number"], state["street"], bool(state["over"]),
                state["actor_id"] == state["viewer_id"],
                bool(state.get("can_discard")))

    def _is_click_spill(self, pos, state) -> bool:
        """A double-click's second press must not land on whatever the first
        one just revealed (Next hand -> Fold share x=24; Call -> the next
        street's Fold). Swallowed when it follows a bar click within
        CLICK_CARRY_S, close to it, after the bar changed underneath."""
        last = self._last_bar_click
        if last is None:
            return False
        t, p, key = last
        return (time.monotonic() - t < CLICK_CARRY_S
                and abs(pos[0] - p[0]) < 60 and abs(pos[1] - p[1]) < 40
                and key != self._bar_key(state))

    def _play_again(self) -> None:
        self.app.pop_screen()    # closes this table and returns to the menu
        self._rematch()

    def _handle_chat_key(self, event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.chat_buffer.strip():
                self.conn.send("chat", text=self.chat_buffer)
            self.chat_open = False
            self.chat_buffer = ""
        elif event.key == pygame.K_ESCAPE:
            self.chat_open = False
            self.chat_buffer = ""
        elif event.key == pygame.K_BACKSPACE:
            self.chat_buffer = self.chat_buffer[:-1]
        elif event.unicode and event.unicode.isprintable() \
                and len(self.chat_buffer) < 140:
            self.chat_buffer += event.unicode

    def _handle_card_key(self, event, state) -> bool:
        """Keys for the card modes: 1-9 pick draw cards, Enter confirms the
        draw, D / P draw or pass in Mau-Mau. True when the key was used."""
        mau = state.get("mau")
        if state.get("can_discard"):
            hole = [c for c in state["viewer_hole"] if c]
            idx = event.key - pygame.K_1
            if 0 <= idx < len(hole):
                self.selected ^= {idx}
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self._replace_selected()
                return True
        elif mau and self._jack_idx is None:
            legal = mau["legal"] or {}
            if event.key == pygame.K_d and legal.get("can_draw"):
                self.conn.send("draw")
                return True
            if event.key == pygame.K_p and legal.get("can_pass"):
                self.conn.send("check")
                return True
        return False

    def _handle_key(self, event, state) -> None:
        legal = state.get("legal")
        if not legal:
            return
        if event.key == pygame.K_f:
            self._fold()
        elif event.key == pygame.K_c:
            if legal["can_check"]:
                self.conn.send("check")
            elif legal["can_call"]:
                self.conn.send("call", legal["to_call"])
        elif event.key == pygame.K_r and legal["can_raise"]:
            self.conn.send("raise", self._current_raise_to(state))
        elif event.key == pygame.K_a and legal["can_raise"]:
            self.conn.send("all_in")
        elif event.key in (pygame.K_UP, pygame.K_RIGHT) and legal["can_raise"]:
            step = max(1, legal["min_raise_to"] // 2)   # matches slider step
            self.raise_amount = min(legal["max_raise_to"],
                                    self._current_raise_to(state) + step)
            self._sync_slider(state)
        elif event.key in (pygame.K_DOWN, pygame.K_LEFT) and legal["can_raise"]:
            step = max(1, legal["min_raise_to"] // 2)
            self.raise_amount = max(legal["min_raise_to"],
                                    self._current_raise_to(state) - step)
            self._sync_slider(state)

    # ---------- button handlers ----------

    def _fold(self) -> None:
        legal = (self.conn.state() or {}).get("legal")
        if not legal:                  # no betting decision pending
            return
        if legal["can_check"] and not self._confirm("fold"):
            self._say("Checking is free — press Fold again to fold anyway",
                      1.6)
            return
        self.app.sound.play("fold")
        self.conn.send("fold")

    def _check(self) -> None:
        state = self.conn.state()
        legal = state.get("legal") or {}
        if legal.get("can_check"):
            self.conn.send("check")
        elif legal.get("can_call"):
            self.app.sound.play("chip")
            self.conn.send("call", legal["to_call"])

    def _raise(self) -> None:
        state = self.conn.state()
        legal = state.get("legal") or {}
        if legal.get("can_raise"):
            self.app.sound.play("chip")
            self.conn.send("raise", self._current_raise_to(state))

    def _allin(self) -> None:
        state = self.conn.state()
        legal = state.get("legal") or {}
        if legal.get("can_raise"):
            self.app.sound.play("all_in")
            self.conn.send("all_in")

    def _preset(self, which: str) -> None:
        state = self.conn.state()
        legal = state.get("legal") or {}
        if not legal.get("can_raise"):
            return
        if which == "min":
            self.raise_amount = legal["min_raise_to"]
        elif which == "half":
            self.raise_amount = legal["half_pot_to"]
        elif which == "pot":
            self.raise_amount = legal["pot_to"]
        self.raise_amount = min(self.raise_amount, legal["max_raise_to"])
        self._sync_slider(state)

    def _slider_changed(self, value: int) -> None:
        self.raise_amount = value
        self._slider_changed_at = time.monotonic()

    def _current_raise_to(self, state) -> int:
        legal = state["legal"]
        if self.raise_amount < legal["min_raise_to"]:
            return legal["min_raise_to"]
        return min(self.raise_amount, legal["max_raise_to"])

    def _sync_slider(self, state) -> None:
        legal = state.get("legal") or {}
        if not legal.get("can_raise"):
            return
        self.raise_slider.min_value = legal["min_raise_to"]
        self.raise_slider.max_value = legal["max_raise_to"]
        self.raise_slider.step = max(1, legal["min_raise_to"] // 2)
        self.raise_slider.value = self._current_raise_to(state)

    # ---------- draw-phase card selection ----------

    def _maybe_click_cards(self, event, state) -> None:
        """Click a hole card during the draw phase to select it for replacement."""
        if not state.get("can_discard"):
            return
        anchors = self.table.seat_anchors(len(state["players"]))
        viewer_index = self._viewer_index(state)
        if viewer_index is None:
            return
        hole = [c for c in state["viewer_hole"] if c]
        left, _top, _cw, _ch, gap = self.table.hole_row_params(
            anchors[viewer_index], len(hole))
        if pygame.Rect(left, _top, gap * (len(hole) - 1) + _cw, _ch) \
                .collidepoint(event.pos):
            idx = min(len(hole) - 1, max(0, (event.pos[0] - left) // gap))
            if idx in self.selected:
                self.selected.remove(idx)
            else:
                self.selected.add(idx)

    def _mau_hole_index(self, pos, state) -> int | None:
        """Which of the viewer's cards is at `pos` (None if none)."""
        vi = self._viewer_index(state)
        hole = [c for c in state["viewer_hole"] if c]
        if vi is None or not hole:
            return None
        anchors = self.table.seat_anchors(len(state["players"]))
        left, top, cw, ch, gap = self.table.hole_row_params(anchors[vi], len(hole))
        if not pygame.Rect(left, top, gap * (len(hole) - 1) + cw, ch).collidepoint(pos):
            return None
        return min(len(hole) - 1, max(0, (pos[0] - left) // gap))

    def _mau_click(self, event, state) -> None:
        if self._jack_idx is not None:
            return
        idx = self._mau_hole_index(event.pos, state)
        legal = state["mau"]["legal"] or {}
        if idx is None or idx not in legal.get("playable", ()):
            return
        self.app.sound.play("card")
        if state["viewer_hole"][idx].startswith("J"):
            self._jack_idx = idx           # wild: ask for a suit first
        else:
            self.conn.send("play", idx)

    def _pick_suit(self, suit: int) -> None:
        idx, self._jack_idx = self._jack_idx, None
        if idx is not None:
            self.conn.send("play", idx + 100 * (suit + 1))

    def _replace_selected(self) -> None:
        hole = [c for c in self.conn.state()["viewer_hole"] if c]
        keep = tuple(i for i in range(len(hole)) if i not in self.selected)
        self.selected = set()
        self.app.sound.play("card")
        self.conn.send("discard", keep=keep)

    def _next_hand(self) -> None:
        self.selected = set()
        self.conn.send("new_hand")

    def on_resize(self, size: tuple[int, int]) -> None:
        """Window changed: rebuild table geometry for the new canvas. Card
        positions in flight are stale, so clear the animation overlay."""
        self.table = TableRenderer(self.app.card_renderer, size)
        self.anim.clear()
        self._board_skip.clear()
        self._hole_skip.clear()

    def on_pop(self) -> None:
        """Leaving the table: drop the connection (stops a hosted server)."""
        closer = getattr(self.conn, "close", None)
        if closer:
            closer()
        if getattr(self.app, "server", None) and self.is_host:
            self.app.server = None

    # ---------- update / animation diffing ----------

    def update(self, dt: float) -> None:
        # local bots wait while the deck is shuffled and dealt (a hosted
        # table keeps the server's clock: remote players share it)
        dealing = isinstance(self.conn, LocalConnection) and any(
            isinstance(a, ShuffleDeck) for a in self.anim.items)
        self.conn.update(0.0 if dealing else dt)   # drives bots / hosted server
        state = self.conn.state()
        if not state:
            return
        self.anim.update(dt)
        self._max_hand = max(self._max_hand, state["hand_number"])
        if state and not state.get("can_discard"):
            self.selected = set()
        if not state.get("mau") or state["actor_id"] != state["viewer_id"]:
            self._jack_idx = None
        self._diff(state)
        # pot count-up: ease the displayed total toward the real one
        target = float(state["pot"])
        if self._pot_shown is None or self.app.settings.anim_scale == 0:
            self._pot_shown = target
        else:
            diff = target - self._pot_shown
            if abs(diff) < 0.6:
                self._pot_shown = target
            else:
                self._pot_shown += diff * min(1.0, dt * 9)

    def _diff(self, state: dict) -> None:
        prev = self._prev
        self._prev = state
        scale = self.app.settings.anim_scale
        if prev is None:
            # First frame after attaching: animate the deal if a hand is live.
            if scale > 0 and state["players"] and any(
                    p["cards"] for p in state["players"]) and not state["over"]:
                # joined mid-hand: deal without the shuffle. Mau-Mau always
                # has a starter on the board, so look for a move instead.
                fresh = not any(p.get("last_action") for p in state["players"]) \
                    if state.get("mau") else not state["board"]
                self._schedule_hole_deals(state, scale, shuffle=fresh)
            return

        # New hand: deal hole cards.
        if state["hand_number"] != prev["hand_number"]:
            if state.get("game_over") and not prev.get("game_over") \
                    and not self._game_over_recorded:
                self._game_over_recorded = True
                self._record_tournament_win(state)
            self.anim.clear()
            self.winners.clear()
            self._act_at.clear()
            self._board_skip.clear()
            self._hole_skip.clear()
            self.raise_amount = 0
            self._armed = ("", 0.0)
            if scale > 0:
                self._schedule_hole_deals(state, scale)
            return

        same_hand = state["hand_number"] == prev["hand_number"]

        # A seat just acted: stamp it so its nameplate flashes.
        before = {p["id"]: (p.get("last_action"), p.get("last_amount"))
                  for p in prev["players"]}
        for p in state["players"]:
            now = (p.get("last_action"), p.get("last_amount"))
            if now[0] and p["id"] in before and now != before[p["id"]]:
                self._act_at[p["id"]] = time.monotonic()

        # Street changed: sweep the bets into the pot.
        if same_hand and state["street"] != prev["street"]:
            self.raise_amount = 0        # a new street starts from the min bet
            if scale > 0:
                self._schedule_chip_sweep(state, prev, scale)
                self.app.sound.play("chip")

        # Board grew: flip the new cards in.
        if same_hand and len(state["board"]) > len(prev["board"]) and scale > 0:
            self._schedule_board_flips(state, prev, scale)
            self.app.sound.play("card")

        # Hand ended: reveal ceremony + push the pot to the winners.
        if state["over"] and not prev["over"]:
            self._results_at = time.monotonic()
            results = _results(state)
            self.winners = {r["player_id"] for r in results}
            won_amount = 0
            for r in results:
                if r["player_id"] == state["viewer_id"]:
                    self.hand_wins += 1
                    won_amount = max(won_amount, r["amount"],
                                     1 if _chipless(state) else 0)
            self._record_hand_result(won_amount)
            self._record_history(state)
            if scale > 0:
                self._schedule_showdown(state, scale)
                if not state.get("mau"):
                    self._schedule_pot_push(state, scale)
                self.app.sound.play("win")

        # My turn began: ding, and drop last turn's raise target so R / Raise
        # can never fire a stale (possibly huge) amount.
        if state["actor_id"] == state["viewer_id"] and prev["actor_id"] != state["viewer_id"] \
                and not state["over"]:
            self.raise_amount = 0
            if not state.get("can_discard"):
                self.app.sound.play("turn")

        # Someone new went all-in.
        prev_all = {p["id"] for p in prev["players"] if p["status"] == "all_in"}
        now_all = {p["id"] for p in state["players"] if p["status"] == "all_in"}
        if now_all - prev_all:
            self.app.sound.play("all_in")

        # A fresh check this frame: knock on the table (calls keep the chip
        # clink, so the passive action is audible without looking).
        now_checks = {p["id"] for p in state["players"]
                      if p.get("last_action") == "check"}
        prev_checks = {p["id"] for p in prev["players"]
                       if p.get("last_action") == "check"}
        if now_checks - prev_checks:
            self.app.sound.play("check")

    def _flash_for(self, pid: str) -> float:
        """0..1 nameplate flash strength (1 = just acted, 0 = settled)."""
        scale = self.app.settings.anim_scale
        at = self._act_at.get(pid)
        if at is None or scale <= 0:
            return 0.0
        return max(0.0, 1.0 - (time.monotonic() - at) / (FLASH_S * scale))

    def _plan_rows(self, state) -> None:
        """Lay out every seat's hole-card row. The viewer's own row stays
        full size where it fits, and in board games no row covers the
        community cards. Every caller goes through here so deal animations,
        hit tests and drawing share one plan."""
        self.table.plan_rows([len(p["cards"]) for p in state["players"]],
                             hero=self._viewer_index(state),
                             board=state["mode"] in BOARD_MODES)

    def _seat_map(self, state) -> dict[str, tuple[int, int]]:
        anchors = self.table.seat_anchors(len(state["players"]))
        return {p["id"]: anchors[i] for i, p in enumerate(state["players"])}

    # ---------- stats ----------

    def _stats_enabled(self) -> bool:
        # demo/autoplay seats (and the QA harness) are not recorded
        return not getattr(self.conn, "auto_human", False)

    def _record_hand_result(self, won_amount: int) -> None:
        if not self._stats_enabled():
            return
        self.session_hands += 1
        self.session_biggest_pot = max(self.session_biggest_pot, won_amount)
        stats = record_hand(load_stats(), won=won_amount > 0,
                            amount=won_amount)
        save_stats(stats)

    def _record_tournament_win(self, state: dict) -> None:
        if not self._stats_enabled() or not state["players"]:
            return
        champ = max(state["players"], key=lambda p: p["stack"])
        if champ["id"] != state["viewer_id"]:
            return
        stats = load_stats()
        stats.games_won += 1
        save_stats(stats)

    def _record_history(self, state: dict) -> None:
        """Export the finished hand to history/history.jsonl."""
        if not self._stats_enabled():
            return
        append_history(build_history_entry(state))

    SHUFFLE_SECS = 1.0      # dealer shuffle before the deal, at normal speed

    def _schedule_hole_deals(self, state, scale: float,
                             shuffle: bool = True) -> None:
        """Shuffle at the deck spot, then deal the hole cards from it."""
        # Mau-Mau deals from its stock pile; the board centre holds the discard
        deck = self.table.board_slot_pos(1) if state.get("mau") \
            else self.table.deck_pos()
        seats = self._seat_map(state)
        self._plan_rows(state)
        shuffle = self.SHUFFLE_SECS * scale if shuffle else 0.0
        order = 0
        for p in state["players"]:
            codes = p["cards"]
            if not codes:
                continue
            left, top, cw, ch, gap = self.table.hole_row_params(
                seats[p["id"]], len(codes))
            hidden = any(c is None for c in codes)
            faces = _cards(codes)
            # your own hand stays visible: you may have to act mid-deal
            own = shuffle and p["id"] == state["viewer_id"]
            self._hole_skip.setdefault(p["id"], set())
            for i in range(len(codes)):
                if not own:
                    self._hole_skip[p["id"]].add(i)
                if hidden:
                    surf = self.app.card_renderer.back((cw, ch))
                else:
                    surf = self.app.card_renderer.face(faces[i], (cw, ch))
                start = (deck[0] + (FACE_UP_W - cw) // 2,     # off the deck's centre
                         deck[1] + (FACE_UP_H - ch) // 2)
                anim = MoveCard(surf, start, (left + i * gap, top),
                                0.32 * scale,
                                delay=shuffle + (0.1 + order * 0.07) * scale,
                                arc=60, hide_delayed=bool(shuffle))
                def landed(pid=p["id"], idx=i):
                    self._hole_skip.get(pid, set()).discard(idx)
                anim.on_done = landed
                self.anim.add(anim)
                order += 1
        if order and shuffle:
            self.app.sound.play("card")
            back = self.app.card_renderer.back((FACE_UP_W, FACE_UP_H))
            # the deck stays on the felt until the last card leaves it; it goes
            # under the flying cards so each one comes off the top
            sh = ShuffleDeck(back, deck, self.app.settings.shuffle_style,
                             shuffle, hold=(0.1 + (order - 1) * 0.07) * scale,
                             on_shuffled=lambda: self.app.sound.play("deal"))
            self.anim.items.insert(len(self.anim.items) - order, sh)

    def _schedule_board_flips(self, state, prev, scale: float) -> None:
        new_n = len(state["board"])
        old_n = len(prev["board"])
        for i in range(old_n, new_n):
            pos = self.table.board_slot_pos(i)
            face = self.app.card_renderer.face(
                _cards(state["board"])[i], (FACE_UP_W, FACE_UP_H))
            back = self.app.card_renderer.back((FACE_UP_W, FACE_UP_H))
            self._board_skip.add(i)
            anim = FlipCard(face, back, pos, 0.35 * scale, delay=0.05 * (i - old_n))
            def landed(idx=i):
                self._board_skip.discard(idx)
            anim.on_done = landed
            self.anim.add(anim)

    def _schedule_chip_sweep(self, state, prev, scale: float) -> None:
        pot = self.table.pot_pos()
        seats = self._seat_map(state)
        order = 0
        for p in prev["players"]:
            if p["bet"] > 0 and p["id"] in seats:
                anim = FlyChip(seats[p["id"]], pot,
                               TableRenderer._chip_color(p["bet"]),
                               0.4 * scale, delay=order * 0.06,
                               plaque=theme.top_plaque(p["bet"]))
                self.anim.add(anim)
                order += 1

    def _schedule_showdown(self, state, scale: float) -> None:
        """Staggered reveal of the non-folded players' hole cards."""
        seats = self._seat_map(state)
        self._plan_rows(state)
        order = 0
        for p in state["players"]:
            if p["status"] == "folded" or p["id"] == state["viewer_id"]:
                continue
            codes = [c for c in p["cards"] if c]
            if not codes:
                continue
            left, top, cw, ch, gap = self.table.hole_row_params(
                seats[p["id"]], len(codes))
            skip = self._hole_skip.setdefault(p["id"], set())
            for i, code in enumerate(codes):
                skip.add(i)
                face = self.app.card_renderer.face(_cards([code])[0], (cw, ch))
                back = self.app.card_renderer.back((cw, ch))
                anim = FlipCard(face, back, (left + i * gap, top),
                                0.3 * scale,
                                delay=(0.25 + 0.28 * order) * scale)
                def landed(pid=p["id"], idx=i):
                    self._hole_skip.get(pid, set()).discard(idx)
                anim.on_done = landed
                self.anim.add(anim)
            order += 1

    def _schedule_pot_push(self, state, scale: float) -> None:
        pot = self.table.pot_pos()
        seats = self._seat_map(state)
        for k, pid in enumerate(sorted(self.winners)):
            if pid not in seats:
                continue
            for j in range(3):
                anim = FlyChip(pot, seats[pid],
                               TableRenderer._chip_color(state["pot"]),
                               0.45 * scale, delay=0.5 + 0.12 * j + 0.3 * k,
                               radius=14,
                               plaque=theme.top_plaque(state["pot"]))
                self.anim.add(anim)

    # ---------- draw ----------

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(theme.BACKGROUND)
        state = self.conn.state()
        if not state:
            cx, cy = self.app.size[0] // 2, self.app.size[1] // 2
            lost = getattr(self.conn, "connected", True) is False
            text(surface, (cx, cy),
                 "Connection lost" if lost else "Waiting for connection...",
                 26, theme.BAD if lost else theme.TEXT_DIM, center=True)
            text(surface, (cx, cy + 34), "Esc: back to the menu", 15,
                 theme.TEXT_DIM, center=True)
            return
        w, h = self.app.size
        my_turn = state["actor_id"] == state["viewer_id"] and not state["over"]

        self.table.draw_table(surface)
        if state.get("log"):
            viewer_name = next((p["name"] for p in state["players"]
                                if p["id"] == state["viewer_id"]), None)
            self.table.draw_log_panel(surface, state["log"], you=viewer_name)
        if state.get("chat") is not None:
            self.table.draw_chat_panel(surface, state["chat"])
        # best-five emphasis: once a hand is shown down, the exact five
        # cards that won ring + lift on the winner's row and the board,
        # while unused revealed cards dim
        emphasis = None
        if state["over"] and not state.get("game_over"):
            codes: set[str] = set()
            for r in _results(state):
                codes.update(r.get("best_five") or [])
            if codes:
                emphasis = codes

        mau = state.get("mau")
        if mau:
            board = _cards(state["board"])
            self.table.draw_mau_center(surface, board[-1] if board else None,
                                       mau["suit"], mau["pending"], mau["stock"])
        else:
            self.table.draw_board(surface, _cards(state["board"]),
                                  hidden_count=_hidden_board_count(state),
                                  skip_idx=self._board_skip,
                                  emphasis=emphasis)
            pot_pulse = 1.0 if (self.winners and state["over"] and
                                self.app.settings.anim_scale > 0) else 0.0
            pot_display = self._pot_shown if self._pot_shown is not None else state["pot"]
            self.table.draw_pot(surface, pot_display, pulse=pot_pulse)
        title = f"{state['mode']}  ·  hand #{state['hand_number']}"
        street = street_label(state)
        if street:
            title += f"  ·  {street}"
        blinds = state.get("blinds")
        if state.get("ante"):
            title += f"  ·  ante {theme.fmt(state['ante'])}"
            if state.get("blind_level"):
                title += f" (level {state['blind_level'] + 1})"
        elif blinds:
            title += f"  ·  blinds {theme.fmt(blinds[0])}/{theme.fmt(blinds[1])}"
            if state.get("blind_level"):
                title += f" (level {state['blind_level'] + 1})"
        self.table.draw_title(surface, title)

        anchors = self.table.seat_anchors(len(state["players"]))
        viewer_index = self._viewer_index(state)
        self._plan_rows(state)
        # draw-phase hover: which of the viewer's cards is under the mouse
        hover_idx = None
        playable = set((mau.get("legal") or {}).get("playable", ())) if mau else set()
        if mau and my_turn and playable:
            hover_idx = self._mau_hole_index(pygame.mouse.get_pos(), state)
            if hover_idx not in playable:
                hover_idx = None
        elif state.get("can_discard") and viewer_index is not None:
            hole = [c for c in state["viewer_hole"] if c]
            if hole:
                row = self.table.hole_row_rect(anchors[viewer_index], len(hole))
                mouse = pygame.mouse.get_pos()
                if row.collidepoint(mouse):
                    _l, _t, _cw, _ch, gap = self.table.hole_row_params(
                        anchors[viewer_index], len(hole))
                    hover_idx = min(len(hole) - 1,
                                    max(0, (mouse[0] - _l) // gap))
        for i, p in enumerate(state["players"]):
            codes = p["cards"]
            hidden = all(c is None for c in codes) and codes
            label = _action_label(p) if not state["over"] else None
            if mau and label and label[1] == "check":
                label = ("Passed", "check")
            # static glow when animations are off, pulsing otherwise
            anim_time = pygame.time.get_ticks() \
                if self.app.settings.anim_scale > 0 else 0
            if codes and p["id"] != state["viewer_id"]:
                self.table.draw_row_tether(surface, anchors[i], len(codes))
            self.table.draw_player_panel(
                surface, anchors[i], p["name"], p["stack"], p["bet"],
                is_dealer=p["is_dealer"],
                is_turn=state["actor_id"] == p["id"] and not state["over"],
                folded=p["status"] == "folded",
                all_in=p["status"] == "all_in",
                action_label=label[0] if label else None,
                action_kind=label[1] if label else None,
                hand_label=p.get("hand_label") or None,
                winner=p["id"] in self.winners,
                tag=p.get("style") or
                ("You" if p["id"] == state["viewer_id"] else None),
                time=anim_time,
                cards_left=len(codes) if mau else None,
                you=p["id"] == state["viewer_id"],
                flash=0.0 if state["over"] else self._flash_for(p["id"]),
            )
            if p["status"] == "waiting":   # joined mid-hand: dealt from the next one
                self.table.draw_status_pill(surface, anchors[i],
                                            "Sitting out · next hand",
                                            color=theme.TEXT_DIM)
            if codes:
                skip = self._hole_skip.get(p["id"], set())
                self.table.draw_hole_cards(
                    surface, anchors[i], len(codes), cards=_cards(codes),
                    hidden=bool(hidden), skip_idx=skip,
                    selected=(playable if my_turn else None)
                    if (mau and p["id"] == state["viewer_id"]) else
                    self.selected if
                    (state.get("can_discard") and p["id"] == state["viewer_id"])
                    else None,
                    hover_idx=hover_idx if
                    (p["id"] == state["viewer_id"]) else None,
                    emphasis=emphasis,
                    # Mau-Mau: playable cards rise, the rest dim; Draw: cards
                    # picked for replacement rise higher
                    lift_selected=6 if mau else 14,
                    discard=bool(state.get("can_discard"))
                    and p["id"] == state["viewer_id"],
                    dim_unselected=bool(mau))

        # live raise preview: ghost pill at the viewer's bet spot while the
        # slider is being dragged (or has just been released / preset clicked)
        legal = state.get("legal") or {}
        if my_turn and legal.get("can_raise") and viewer_index is not None \
                and (self.raise_slider.dragging
                     or time.monotonic() - self._slider_changed_at < 0.6):
            pill_x, pill_y = self.table.bet_pill_pos(anchors[viewer_index])
            self.table.draw_bet_pill(surface, pill_x, pill_y,
                                     self._current_raise_to(state), alpha=175)

        # status pill rides on the acting player's nameplate instead of a
        # banner over the board; the docked bar below carries the actions
        if state["over"]:
            self._draw_results(surface, state)
        elif my_turn and viewer_index is not None:
            if mau:
                msg = ("Pick a suit" if self._jack_idx is not None else
                       "Your turn — click a lifted card" if playable else
                       "Nothing to play — draw")
                self.table.draw_status_pill(surface, anchors[viewer_index],
                                            msg + _clock(state),
                                            color=theme.YOUR_TURN,
                                            pulse=self.app.settings.anim_scale > 0)
            elif state.get("can_discard"):
                self.table.draw_status_pill(surface, anchors[viewer_index],
                                            "Your draw — click cards to replace"
                                            + _clock(state),
                                            color=theme.YOUR_TURN)
            else:
                self.table.draw_status_pill(
                    surface, anchors[viewer_index], "Your turn" + _clock(state),
                    color=theme.YOUR_TURN,
                    pulse=self.app.settings.anim_scale > 0)
        elif state["actor_id"]:
            name, actor_anchor = "", None
            for i, p in enumerate(state["players"]):
                if p["id"] == state["actor_id"]:
                    name, actor_anchor = p["name"], anchors[i]
                    break
            if actor_anchor:
                self.table.draw_status_pill(surface, actor_anchor,
                                            f"Waiting for {name}…{_clock(state)}",
                                            color=theme.TEXT_DIM)

        # docked bottom bar: actions on your turn, context otherwise
        self._layout_bar(w, h)
        self._draw_bar(surface)
        if state["over"]:
            if not state.get("game_over"):
                self.new_hand_btn.draw(surface)
        elif my_turn and mau:
            self._draw_mau_bar(surface, mau)
        elif my_turn:
            if state.get("can_discard"):
                self.replace_btn.text = (f"Replace {len(self.selected)}"
                                         if self.selected else "Stand pat")
                self.replace_btn.draw(surface)
            else:
                self._draw_action_buttons(surface, state)
        else:
            self._draw_bar_status(surface, state)
        if not state.get("game_over"):
            # game-over shows its own "Back to menu" in the panel instead
            arming = time.monotonic() < self._leave_until
            self.menu_btn.text = "Confirm?" if arming else "Leave table"
            self.menu_btn.danger = arming
            self.menu_btn.draw(surface)

        self._draw_hint(surface, state)

        info = "Esc: leave table"
        if state.get("chat") is not None and not self.chat_open:
            info += "   ·   T: chat"
        text(surface, (12, 8), info, 14, theme.TEXT_DIM)
        if getattr(self.app, "server", None):
            text(surface, (12, 26),
                 f"Hosting on {self.app.server.local_ip()}:{self.app.server.port}",
                 14, theme.TEXT_DIM)
        if self.chat_open:
            self._draw_chat_input(surface)
        self._draw_error_toast(surface)
        self._draw_notice(surface)

        self.anim.draw(surface)

        if state.get("game_over"):
            self._draw_game_over(surface, state)

    def _draw_chat_input(self, surface) -> None:
        w, h = self.app.size
        bar = pygame.Rect(w // 2 - 290, h - theme.BAR_H - 52, 580, 38)
        theme.draw_pill(surface, bar, border=theme.ACCENT,
                        bg=theme.CHAT_INPUT_BG, border_w=2, radius=8)
        caret = "|" if (pygame.time.get_ticks() // 500) % 2 == 0 else ""
        f = fonts.font(17)
        prompt = f"chat: {self.chat_buffer[-45:]}"
        t = f.render(prompt + caret, True, theme.TEXT)
        surface.blit(t, (bar.x + 12, bar.y + 9))
        hint = fonts.font(13, bold=False).render(
            "Enter: send · Esc: cancel", True, theme.TEXT_DIM)
        surface.blit(hint, (bar.right - 12 - hint.get_width(),
                            bar.centery - hint.get_height() // 2))

    def _draw_notice(self, surface) -> None:
        """Misclick-guard notice, parked above the bar next to the control it
        is about (left: Fold, right: Leave table)."""
        if not self._notice or time.monotonic() > self._notice[0]:
            return
        _until, msg, side = self._notice
        t = fonts.font(16, bold=True).render(msg, True, theme.TEXT)
        box = t.get_rect().inflate(26, 14)
        if side == "right":
            box.bottomright = (self.app.size[0] - 24, self.bar_rect.top - 12)
        else:
            box.bottomleft = (24, self.bar_rect.top - 12)
        theme.draw_pill(surface, box, border=theme.ACCENT, bg=theme.PILL_BG,
                        border_w=2)
        surface.blit(t, t.get_rect(center=box.center))

    def _draw_error_toast(self, surface) -> None:
        """Transient message for LAN problems (illegal action, etc.)."""
        err = getattr(self.conn, "last_error", None)
        if not err:
            return
        at, msg = err
        if time.monotonic() - at > 3.0:
            return
        f = fonts.font(16, bold=True)
        t = f.render(msg, True, theme.BAD)
        box = t.get_rect().inflate(22, 12)
        box.midtop = (self.app.size[0] // 2, 56)
        theme.draw_pill(surface, box, border=theme.BAD, bg=theme.DANGER_BG)
        surface.blit(t, t.get_rect(center=box.center))

    def _draw_results(self, surface: pygame.Surface, state) -> None:
        if state.get("game_over"):
            return  # the game-over overlay takes over the screen
        # results pill lives in the reserved top band — never over the board
        lines = _result_lines(state)
        f1 = fonts.font(22, bold=True, serif=True)
        main = f1.render(lines[0], True, theme.WINNER_GLOW)
        # main line + up to two subs; deeper split pots point at the log so
        # the pill never grows into the table below
        subs = lines[1:3]
        if len(lines) > 3:
            subs = subs[:1] + [f"… and {len(lines) - 3} more (see log)"]
        # drop sub-lines that would run into the top seat's hand label
        room = self.table.results_room()
        while subs and 30 + 20 * len(subs) > room:
            subs = subs[:-1]
        sub = [fonts.font(15).render(s, True, theme.TEXT) for s in subs]
        width = max([main.get_width()] + [s.get_width() for s in sub]) + 36
        box = pygame.Rect(0, 0, width, 30 + 20 * len(sub))
        box.midtop = (self.table.area.centerx, theme.RESULTS_Y)
        # one-shot entrance: eased scale + fade over ~0.25s
        p = 1.0
        if self.app.settings.anim_scale > 0 and self._results_at is not None:
            p = min(1.0, (time.monotonic() - self._results_at)
                    / (0.25 * self.app.settings.anim_scale))
            p = 1 - (1 - p) ** 3
        if p >= 1.0:
            self._paint_results(surface, box, main, sub)
            return
        staging = pygame.Surface(box.inflate(24, 24).size, pygame.SRCALPHA)
        self._paint_results(staging, pygame.Rect(12, 12, box.w, box.h),
                            main, sub)
        size = (max(8, int(staging.get_width() * (0.85 + 0.15 * p))),
                max(8, int(staging.get_height() * (0.85 + 0.15 * p))))
        scaled = pygame.transform.smoothscale(staging, size)
        scaled.set_alpha(int(255 * p))
        surface.blit(scaled, scaled.get_rect(center=box.center))

    @staticmethod
    def _paint_results(surface: pygame.Surface, box: pygame.Rect,
                       main: pygame.Surface, sub: list[pygame.Surface]) -> None:
        glow = pygame.Surface(box.inflate(16, 16).size, pygame.SRCALPHA)
        pygame.draw.rect(glow, (*theme.WINNER_GLOW, 40), glow.get_rect(),
                         border_radius=16)
        surface.blit(glow, box.inflate(16, 16).topleft)
        theme.draw_pill(surface, box, border=theme.ACCENT_DIM,
                        bg=theme.RESULTS_BG, border_w=2)
        y = box.y + 5
        surface.blit(main, main.get_rect(centerx=box.centerx, top=y))
        y += main.get_height() + 1
        for s in sub:
            surface.blit(s, s.get_rect(centerx=box.centerx, top=y))
            y += 20

    def _hint_label(self, state) -> str | None:
        """Hint-pill text: the made hand, plus pot odds while facing a bet."""
        if not self.app.settings.hints or state["over"]:
            return None
        parts = []
        hole = [c for c in state["viewer_hole"] if c]
        board = [c for c in state["board"] if c]
        if state["mode"] in HINT_MODES and hole and len(hole) + len(board) >= 5:
            try:
                from pokerlib import evaluate, evaluate_omaha
                if state["mode"] == "Omaha":
                    result = evaluate_omaha(_cards(hole), _cards(board))
                else:
                    result = evaluate(_cards(hole) + _cards(board))
                parts.append(f"Your hand: {result.full_name}")
            except (ValueError, IndexError):
                pass
        legal = state.get("legal")
        if legal and legal["to_call"] > 0:
            call = max(1, min(legal["to_call"], self._viewer_stack(state)))
            pot = state["pot"]
            parts.append(f"Pot odds {pot / call:.1f} : 1  \u00b7  "
                         f"need {100 * call / (pot + call):.0f}%")
        return "   |   ".join(parts) or None

    def _draw_hint(self, surface: pygame.Surface, state) -> None:
        """Made-hand label and pot odds under the viewer's seat."""
        label = self._hint_label(state)
        if label is None:
            return
        anchors = self.table.seat_anchors(len(state["players"]))
        vi = self._viewer_index(state)
        if vi is None:
            return
        x, y = anchors[vi]
        f = fonts.font(15, bold=True)
        t = f.render(label, True, theme.ACCENT)
        box = t.get_rect().inflate(16, 8)
        # stack below the "Your turn" pill (it ends ~y+77) when it is showing
        box.midtop = (x, y + (82 if state["actor_id"] == state["viewer_id"]
                              else 34))
        theme.draw_pill(surface, box, border=theme.BORDER, bg=theme.HINT_BG)
        surface.blit(t, t.get_rect(center=box.center))

    def _layout_bar(self, w: int, h: int) -> None:
        """Positions for the docked bottom bar and everything docked in it.
        Fold/check/raise + slider anchor left; the bet-sizing presets anchor
        right (ahead of Leave table). Right-anchoring only clears the slider
        once the window clears PRESETS_MIN_W; below that the presets are
        parked off-screen (the slider and Raise button cover bet sizing)."""
        top = h - theme.BAR_H
        self.bar_rect = pygame.Rect(0, top, w, theme.BAR_H)
        y = top + 18
        self.buttons["fold"].rect.topleft = (24, y)
        self.buttons["check"].rect.topleft = (138, y)
        self.buttons["raise"].rect.topleft = (284, y)
        slider_w = 220
        if w >= PRESETS_MIN_W:
            right = w - 172
            for key, bw in (("allin", 112), ("pot", 74),
                            ("half", 88), ("min", 68)):
                right -= bw
                self.buttons[key].rect = pygame.Rect(right, top + 22, bw, 40)
                right -= 8
            # the slider takes the free run between Raise and the presets
            slider_w = max(220, min(380, right + 8 - 28 - 484))
        else:
            for key in ("min", "half", "pot", "allin"):
                self.buttons[key].rect = pygame.Rect(-1000, top + 22, 68, 40)
        self.raise_slider.rect = pygame.Rect(484, y - 2, slider_w, 44)
        self.replace_btn.rect.topleft = (24, y)
        self.draw_btn.rect.topleft = (24, y)
        self.pass_btn.rect.topleft = (190, y)
        for i, b in enumerate(self.suit_btns):
            b.rect.topleft = (24 + i * 72, y)
        self.new_hand_btn.rect.topleft = (24, y)
        self.menu_btn.rect = pygame.Rect(w - 142, top + 20, 118, 44)

    def _draw_bar(self, surface: pygame.Surface) -> None:
        """Docked bottom bar: subtle gradient with a gold hairline top."""
        bar = self.bar_rect
        top_col = theme.mix(theme.PANEL_DARK, (255, 255, 255), 0.06)
        bottom_col = theme.mix(theme.PANEL_DARK, (0, 0, 0), 0.35)
        grad = pygame.Surface(bar.size)
        steps = 6
        for i in range(steps):
            col = theme.mix(top_col, bottom_col, i / (steps - 1))
            pygame.draw.rect(grad, col,
                             (0, i * bar.h // steps, bar.w, bar.h // steps + 1))
        surface.blit(grad, bar.topleft)
        pygame.draw.line(surface,
                         theme.mix(theme.ACCENT_DIM, bottom_col, 0.35),
                         (0, bar.top), (bar.w, bar.top), 2)
        pygame.draw.line(surface, (0, 0, 0), (0, bar.top + 2),
                         (bar.w, bar.top + 2))

    def _draw_mau_bar(self, surface: pygame.Surface, mau: dict) -> None:
        if self._jack_idx is not None:
            for b in self.suit_btns:
                b.draw(surface)
            text(surface, (24 + 4 * 72 + 8, self.bar_rect.y + 34),
                 "Jack — name the next suit", 16, theme.TEXT_DIM)
            return
        legal = mau["legal"] or {}
        self.draw_btn.text = f"Draw {mau['pending']}" if mau["pending"] else "Draw"
        self.draw_btn.enabled = bool(legal.get("can_draw"))
        self.pass_btn.enabled = bool(legal.get("can_pass"))
        self.draw_btn.draw(surface)
        self.pass_btn.draw(surface)

    def _draw_action_buttons(self, surface: pygame.Surface, state) -> None:
        legal = state["legal"]
        stack = self._viewer_stack(state)
        fold = self.buttons["fold"]
        fold.enabled = True
        # armed: the next press folds even though checking was free
        fold.text = "Fold?" if legal["can_check"] \
            and self._armed[0] == "fold" and time.monotonic() < self._armed[1] \
            else "Fold"
        check = self.buttons["check"]
        check.enabled = legal["can_check"] or legal["can_call"]
        if legal["can_check"]:
            check.text = "Check"
        elif legal["to_call"] >= stack:     # a short call is the whole stack
            check.text = f"All-in {theme.fmt(stack)}"
        else:
            check.text = f"Call {theme.fmt(legal['to_call'])}"
        raise_btn = self.buttons["raise"]
        raise_btn.enabled = legal["can_raise"]
        target = self._current_raise_to(state)
        opened = any(p["bet"] > 0 for p in state["players"])
        raise_btn.text = (f"All-in {theme.fmt(target)}"
                          if target >= legal["max_raise_to"]
                          else f"Raise to {theme.fmt(target)}" if opened
                          else f"Bet {theme.fmt(target)}")
        for key in ("min", "half", "pot", "allin"):
            self.buttons[key].enabled = legal["can_raise"]
        if legal["can_raise"]:
            self._sync_slider(state)
            self.raise_slider.draw(surface)
        if self.app.size[0] >= PRESETS_MIN_W:     # moat before Leave table
            x = self.app.size[0] - 157
            pygame.draw.line(surface, theme.BORDER, (x, self.bar_rect.y + 20),
                             (x, self.bar_rect.y + 64))
        for btn in self.buttons.values():
            btn.draw(surface)

    def _draw_bar_status(self, surface: pygame.Surface, state) -> None:
        """Idle bar: who the table is waiting on and the numbers that matter,
        instead of a dead strip while the bots think."""
        me = next((p for p in state["players"]
                   if p["id"] == state["viewer_id"]), None)
        actor = next((p["name"] for p in state["players"]
                      if p["id"] == state["actor_id"]), None)
        if me is None or state.get("game_over"):
            return
        if me["status"] == "waiting":
            head, sub = "Sitting out", "You are dealt in from the next hand"
        else:
            folded = me["status"] == "folded"
            head = "You folded" if folded else (f"{actor} to act" if actor else "")
            sub = (f"{len(me['cards'])} cards in hand" if state.get("mau") else
                   f"Pot {theme.fmt(state['pot'])}  ·  "
                   f"Your stack {theme.fmt(me['stack'])}")
            if folded and actor:
                sub = f"{actor} to act  ·  {sub}"
        if not head:
            return
        y = self.bar_rect.y
        text(surface, (24, y + 20), head, 20, theme.TEXT, bold=True)
        text(surface, (24, y + 48), sub, 15, theme.TEXT_DIM)

    def _viewer_index(self, state) -> int | None:
        for i, p in enumerate(state["players"]):
            if p["id"] == state["viewer_id"]:
                return i
        return None

    def _draw_game_over(self, surface: pygame.Surface, state) -> None:
        overlay = pygame.Surface(self.app.size, pygame.SRCALPHA)
        overlay.fill(theme.OVERLAY_BG)
        surface.blit(overlay, (0, 0))
        w, h = self.app.size
        cx = w // 2
        panel = pygame.Rect(0, 0, 560, 360)
        panel.center = (cx, int(h * 0.42))
        draw_panel(surface, panel)
        pygame.draw.rect(surface, theme.WINNER_GLOW, panel.inflate(6, 6), 2,
                         border_radius=theme.RADIUS_PANEL + 3)

        chips = sorted(state["players"], key=lambda p: -p["stack"])
        champ = chips[0] if chips else None
        text(surface, (cx, panel.y + 48), "Game Over", 40, theme.WINNER_GLOW,
             bold=True, center=True, serif=True)
        if champ:
            text(surface, (cx, panel.y + 100),
                 f"{champ['name']} takes it all with "
                 f"{theme.fmt(champ['stack'])} chips",
                 21, theme.TEXT, center=True)
        stats = [
            f"Hands played: {self._max_hand}",
            f"Hands you won: {self.hand_wins}",
            f"Your final stack: {theme.fmt(self._viewer_stack(state))}",
            f"All-time: {summary_line(load_stats())}",
        ]
        for i, s in enumerate(stats):
            text(surface, (cx, panel.y + 150 + i * 30), s, 16, theme.TEXT_DIM,
                 center=True)
        bottom = panel.bottom - 56
        if self._rematch:
            self.again_btn.rect = pygame.Rect(0, 0, 220, 52)
            self.again_btn.rect.center = (cx - 120, bottom)
            self.again_btn.draw(surface)
        self.menu_btn.rect = pygame.Rect(0, 0, 220, 52)
        self.menu_btn.rect.center = (cx + (120 if self._rematch else 0), bottom)
        self.menu_btn.text = "Back to menu"
        self.menu_btn.primary = not self._rematch
        self.menu_btn.draw(surface)

    @staticmethod
    def _viewer_stack(state) -> int:
        for p in state["players"]:
            if p["id"] == state["viewer_id"]:
                return p["stack"]
        return 0


def _result_lines(state) -> list[str]:
    lines = []
    for r in _results(state)[:4]:
        amount = r["amount"]
        name = r.get("hand", "")
        player = next((p["name"] for p in state["players"]
                       if p["id"] == r["player_id"]), "?")
        if state.get("mau"):
            lines.append(f"{player} wins — {name.lower()}")
            continue
        if _chipless(state):
            lines.append(f"{player} wins with {name}"
                         + (" (tie)" if r.get("split") else ""))
            continue
        suffix = " (split)" if r.get("split") else ""
        hand = f" with {name}" if name else ""
        lines.append(f"{player} wins {theme.fmt(amount)}{hand}{suffix}")
    if not lines:
        lines.append("Hand over")
    return lines
