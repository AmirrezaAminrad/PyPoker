"""LAN poker server. The host runs this; humans connect over TCP, empty
seats can be filled with bots. One JSON message per line."""
from __future__ import annotations

import json
import random
import select
import socket
import threading
from typing import Optional

from engine import MODES
from engine.base import GameEngine, Phase
from engine.barks import BarkDirector
from engine.bot import BotBrain, bot_name, make_brain
from engine.players import Action, ActionKind, Player, SeatStatus
from engine.snapshot import snapshot


CHAT_MAX_LEN = 140
CHAT_HISTORY = 50
CHAT_TAIL = 8          # lines embedded in each snapshot
TURN_LIMIT = 45.0      # seconds a connected human may take per decision
DISCONNECT_GRACE = 10.0  # seconds a dropped guest's turn waits for a reconnect


def _line(msg: dict) -> bytes:
    return (json.dumps(msg) + "\n").encode("utf-8")


class _Outbox:
    """Per-guest sender thread, so the host's frame loop never blocks on a
    slow or stalled guest. Only the newest state is kept (a lagging guest
    skips stale ones, an unchanged state is not re-sent); notes such as
    error toasts are always delivered."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.alive = True
        self._cv = threading.Condition()
        self._state: Optional[bytes] = None
        self._last_state: Optional[bytes] = None
        self._notes: list[bytes] = []
        threading.Thread(target=self._run, daemon=True).start()

    def put_state(self, data: bytes) -> None:
        with self._cv:
            if data != self._last_state:
                self._state = self._last_state = data
                self._cv.notify()

    def put_note(self, data: bytes) -> None:
        with self._cv:
            self._notes.append(data)
            self._cv.notify()

    def close(self) -> None:
        with self._cv:
            self.alive = False
            self._cv.notify()

    def _run(self) -> None:
        while True:
            with self._cv:
                while self.alive and not self._notes and self._state is None:
                    self._cv.wait()
                if not self.alive:
                    return
                batch = self._notes + ([self._state] if self._state else [])
                self._notes, self._state = [], None
            try:
                self.sock.sendall(b"".join(batch))
            except OSError:
                self.close()
                return


def _hang_up(sock: socket.socket) -> None:
    """Close a socket another thread may be blocked reading: shutdown first,
    because on Linux/macOS close() alone neither wakes that recv nor tells
    the peer."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


class PokerServer:
    def __init__(self, mode_key: str, *, port: int = 7007, num_seats: int = 5,
                 num_bots: int = 1, blinds: tuple[int, int] = (10, 20),
                 start_stack: int = 1000, seed=None, difficulty: str = "normal",
                 blind_schedule: list | None = None,
                 hands_per_level: int = 8, barks: bool = True,
                 turn_limit: float = TURN_LIMIT,
                 disconnect_grace: float = DISCONNECT_GRACE):
        self.host_name = "Host"
        self.port = port
        self.mode_key = mode_key
        self.blinds = blinds
        self.start_stack = start_stack
        self.difficulty = difficulty
        self.blind_schedule = blind_schedule
        self.hands_per_level = hands_per_level
        self.max_seats = max(2, num_seats)
        self.rng = random.Random(seed)
        self.engine: GameEngine = None  # built in _ensure_seats
        self.brains: dict[str, BotBrain] = {}
        self.clients: dict[str, _Outbox] = {}         # player_id -> sender
        self.chat: list[str] = []                     # table chat, newest last
        self.lock = threading.Lock()
        self.running = True
        self._listener: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._bot_timer = 0.0
        self.next_player_id = 0
        self._tokens: dict[str, str] = {}             # client secret -> player_id
        self.turn_limit = turn_limit
        self.disconnect_grace = disconnect_grace
        self._turn_key = None
        self._turn_elapsed = 0.0
        self._barks = BarkDirector(enabled=barks, rng=self.rng)
        self._ensure_seats(self.max_seats, num_bots)

    # ---------- setup ----------

    def _ensure_seats(self, num_seats: int, num_bots: int) -> None:
        players = [Player(id="host", name=self.host_name,
                          stack=self.start_stack, seat=0)]
        for i in range(num_bots):
            players.append(Player(id=f"bot{i+1}", name=bot_name(i),
                                  stack=self.start_stack, is_bot=True, seat=i + 1))
        for p in players:
            if p.is_bot:
                brain = make_brain(self.difficulty, self.rng)
                p.style = brain.style
                self.brains[p.id] = brain
        self.engine = MODES[self.mode_key](
            players, blinds=self.blinds, seed=self.rng.randint(0, 10**9),
            blind_schedule=self.blind_schedule,
            hands_per_level=self.hands_per_level)

    # ---------- lifecycle ----------

    def start(self) -> None:
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("", self.port))
        self._listener.listen(8)
        self._listener.settimeout(0.5)
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()
        if self.engine.phase == Phase.IDLE:
            self.engine.start_hand()

    def stop(self) -> None:
        self.running = False
        if self._listener:
            try:
                self._listener.close()
            except OSError:
                pass
        for box in list(self.clients.values()):
            box.close()
            _hang_up(box.sock)

    def _serve_loop(self) -> None:
        while self.running:
            try:
                sock, addr = self._listener.accept()
                sock.settimeout(None)
                threading.Thread(target=self._client_loop, args=(sock,), daemon=True).start()
            except socket.timeout:
                pass
            except OSError:
                break

    # ---------- client handling ----------

    def _client_loop(self, sock: socket.socket) -> None:
        buf = b""
        pid = None
        box = None
        try:
            while self.running:
                data = sock.recv(4096)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except json.JSONDecodeError:
                        continue
                    if pid is None and msg.get("type") == "join":
                        pid = self._register(msg.get("name", "Player"), sock,
                                             msg.get("token"))
                        if pid is None:
                            self._reject(sock, "Table is full")
                            break
                        box = self.clients.get(pid)
                        continue
                    if pid:
                        self._handle_message(pid, msg)
        except (ConnectionError, OSError):
            pass
        finally:
            if box:
                box.close()
                with self.lock:
                    # a resumed seat may already belong to a newer connection
                    if self.clients.get(pid) is box:
                        self.clients.pop(pid)
            try:
                sock.close()
            except OSError:
                pass

    def _register(self, name: str, sock: socket.socket,
                  token: Optional[str] = None) -> Optional[str]:
        """Seat a joining client. A seat is reclaimed only with the secret
        token the client sent when it first sat down (names and player ids
        are public, so neither can claim a seat). Anyone else gets a new
        seat, or None when the table is full."""
        name = str(name).strip()[:24] or "Player"
        token = str(token)[:64] if token else None
        with self.lock:
            pid = self._tokens.get(token) if token else None
            target = next((p for p in self.engine.players if p.id == pid), None)
            if target is not None:
                # same client back (restart, dropped Wi-Fi): the seat as it
                # stands, cards and chips in the pot included; a connection
                # the server still thinks is alive is replaced
                old = self.clients.pop(target.id, None)
                if old is not None:
                    old.close()
                    _hang_up(old.sock)
            else:
                if len(self.engine.players) >= self.max_seats:
                    return None      # caller rejects the join
                taken = {p.name for p in self.engine.players}
                base, k = name, 2
                while name in taken:     # names must tell seats apart
                    name, k = f"{base[:21]} {k}", k + 1
                target = Player(id=f"guest{self.next_player_id}",
                                name=name, stack=self.start_stack)
                self.next_player_id += 1
                self.engine.players.append(target)
                target.seat = len(self.engine.players) - 1
                # a new seat joining mid-hand sits out until the next deal
                if self.engine.phase not in (Phase.IDLE, Phase.HAND_OVER):
                    target.status = SeatStatus.WAITING
                if token:
                    self._tokens[token] = target.id
            self.clients[target.id] = _Outbox(sock)
        return target.id

    def _handle_message(self, pid: str, msg: dict) -> None:
        with self.lock:
            engine = self.engine
            mtype = msg.get("type")
            actor = engine.players[engine.actor] if engine.actor is not None and engine.actor >= 0 else None
            if mtype == "action":
                if actor and actor.id == pid:
                    try:
                        engine._act(Action(ActionKind(msg["kind"]), int(msg.get("amount", 0))))
                    except Exception as exc:
                        self._send_error_locked(pid, str(exc) or "illegal action")
                else:
                    self._send_error_locked(pid, "not your turn")
            elif mtype == "discard":
                if actor and actor.id == pid and engine.phase == Phase.DISCARD:
                    try:
                        engine.discard(tuple(int(i) for i in msg.get("keep", [])))
                    except Exception as exc:
                        self._send_error_locked(pid, str(exc) or "illegal discard")
                else:
                    self._send_error_locked(pid, "you cannot discard now")
            elif mtype == "new_hand" and engine.phase == Phase.HAND_OVER:
                engine.start_hand()
            elif mtype == "chat":
                self._add_chat_locked(pid, str(msg.get("text", "")))

    def _send_error_locked(self, pid: str, text: str) -> None:
        """Push a transient error message to one client (shown as a toast).
        Caller must hold self.lock."""
        box = self.clients.get(pid)
        if box is not None:
            box.put_note(_line({"type": "error", "text": str(text)[:120]}))

    @staticmethod
    def _reject(sock: socket.socket, reason: str) -> None:
        """Tell a client its join was refused, then drop the connection."""
        try:
            sock.sendall((json.dumps(
                {"type": "rejected", "reason": reason}) + "\n").encode("utf-8"))
        except OSError:
            pass

    def _add_chat_locked(self, pid: str, text: str) -> None:
        """Append a chat line. Caller must hold self.lock."""
        text = text.strip()[:CHAT_MAX_LEN]
        if not text:
            return
        name = next((p.name for p in self.engine.players if p.id == pid), pid)
        self.chat.append(f"{name}: {text}")
        del self.chat[:-CHAT_HISTORY]

    def add_chat(self, player_id: str, text: str) -> None:
        """Chat entry point for the host's own connection."""
        with self.lock:
            self._add_chat_locked(player_id, text)

    # ---------- driving the game ----------

    def update(self, dt: float = 0.0) -> None:
        """Call each frame from the host's game screen."""
        if not self.running:
            return
        with self.lock:
            engine = self.engine
            for pid, line in self._barks.poll(engine):
                name = next((p.name for p in engine.players if p.id == pid),
                            pid)
                self._add_chat_locked(name, line)
            if engine.phase in (Phase.BETTING, Phase.DISCARD):
                actor = engine.players[engine.actor] if engine.actor is not None and engine.actor >= 0 else None
                if actor and actor.is_bot:
                    self._bot_timer += dt
                    if self._bot_timer >= 0.7:
                        self._bot_timer = 0.0
                        self._run_bot(actor)
            self._tick_turn_clock(dt)
            self._broadcast_state()

    # ---------- turn clock ----------

    def _actor(self) -> Optional[Player]:
        e = self.engine
        if e.phase not in (Phase.BETTING, Phase.DISCARD) or e.actor is None \
                or e.actor < 0:
            return None
        return e.players[e.actor]

    def _turn_limit_for(self, actor: Optional[Player]) -> Optional[float]:
        if actor is None or actor.is_bot:
            return None
        if actor.id != "host" and actor.id not in self.clients:
            return self.disconnect_grace     # dropped: wait briefly, then act
        return self.turn_limit

    def turn_left(self) -> Optional[float]:
        """Seconds before the current human actor is acted for, or None."""
        limit = self._turn_limit_for(self._actor())
        return None if limit is None else max(0.0, limit - self._turn_elapsed)

    def _tick_turn_clock(self, dt: float) -> None:
        """An idle or disconnected human must not stall the table. The clock
        restarts on every engine event, so each decision gets the full time.
        Caller must hold self.lock."""
        e = self.engine
        key = (e.hand_number, e.phase, e.actor, len(e.events))
        if key != self._turn_key:
            # a new turn starts at zero: this frame's dt belongs to the last one
            self._turn_key, self._turn_elapsed = key, 0.0
            return
        actor = self._actor()
        limit = self._turn_limit_for(actor)
        if limit is None:
            return
        self._turn_elapsed += dt
        if self._turn_elapsed >= limit:
            self._auto_act(actor)

    def _auto_act(self, actor: Player) -> None:
        """Time is up: the most passive legal move (stand pat, check or
        fold; in Mau-Mau draw, then pass)."""
        e = self.engine
        try:
            if e.phase == Phase.DISCARD:
                e.discard(tuple(range(len(actor.hole))))
            elif e.mode_key == "maumau":
                e._act(Action(ActionKind.DRAW))
            else:
                legal = e.legal_actions(actor)
                e._act(Action(ActionKind.CHECK if legal.can_check
                              else ActionKind.FOLD))
        except Exception:
            pass
        self.chat.append(f"{actor.name} ran out of time")
        del self.chat[:-CHAT_HISTORY]
        self._turn_elapsed = 0.0

    def _run_bot(self, actor: Player) -> None:
        engine = self.engine
        brain = self.brains[actor.id]
        if engine.phase == Phase.DISCARD:
            engine.discard(brain.decide_discard(actor))
            return
        legal = engine.legal_actions(actor)
        pot = engine.total_pot()
        opponents = max(0, sum(1 for p in engine.players if p.in_hand) - 1)
        action = brain.decide(actor, legal, engine.board, engine.mode_key,
                              engine.hand_number, pot=pot, opponents=opponents)
        try:
            engine._act(action)
        except Exception:
            if legal.can_check:
                engine._act(Action(ActionKind.CHECK))
            elif legal.can_call:
                engine._act(Action(ActionKind.CALL))
            else:
                engine._act(Action(ActionKind.FOLD))

    def _broadcast_state(self) -> None:
        # whole seconds: an unchanged state is not re-sent, a float would be
        # new every frame
        left = self.turn_left()
        left = None if left is None else int(left + 0.999)
        for pid, box in list(self.clients.items()):
            if not box.alive:
                self.clients.pop(pid, None)
                continue
            state = snapshot(self.engine, pid)
            state["chat"] = self.chat[-CHAT_TAIL:]
            state["turn_left"] = left
            box.put_state(_line(state))

    def host_state(self) -> dict:
        """State snapshot for the host's own screen ('host' is a player)."""
        state = snapshot(self.engine, "host")
        state["chat"] = self.chat[-CHAT_TAIL:]
        left = self.turn_left()
        state["turn_left"] = None if left is None else int(left + 0.999)
        return state

    @staticmethod
    def local_ip() -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except OSError:
            return "127.0.0.1"
