"""LAN client: connects to a PokerServer, exposes the same interface as
LocalConnection so the GameScreen is identical for both."""
from __future__ import annotations

import json
import secrets
import socket
import threading
import time
from typing import Optional


class NetworkClient:
    def __init__(self, host: str, port: int, name: str, timeout: float = 4.0,
                 token: str | None = None):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        self._sock.connect((host, port))
        self._sock.settimeout(None)  # the server pushes states; blocking recv is fine
        self.viewer_id: str | None = None
        self.join_error: str | None = None            # set when the server refuses us
        self.last_error: Optional[tuple[float, str]] = None  # (monotonic, text) toast
        # secret seat key: joining again with it reclaims this seat (cards,
        # chips and all); never shown to other players
        self.token = token or secrets.token_hex(16)
        join = {"type": "join", "name": name, "token": self.token}
        self._send(join)
        self._state: dict = {}
        self._connected = True
        self._lock = threading.Lock()
        threading.Thread(target=self._recv_loop, daemon=True).start()

    @property
    def connected(self) -> bool:
        return self._connected

    def _send(self, msg: dict) -> None:
        try:
            self._sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        except OSError:
            self._connected = False

    def _recv_loop(self) -> None:
        buf = b""
        try:
            while True:
                data = self._sock.recv(65536)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        state = json.loads(line.decode("utf-8"))
                    except json.JSONDecodeError:
                        continue
                    mtype = state.get("type") if isinstance(state, dict) else None
                    if mtype == "error":
                        with self._lock:
                            self.last_error = (time.monotonic(),
                                               str(state.get("text", "illegal action")))
                        continue
                    if mtype == "rejected":
                        with self._lock:
                            self.join_error = str(state.get("reason", "join refused"))
                        self._connected = False
                        continue
                    with self._lock:
                        self._state = state
                        self.viewer_id = state.get("viewer_id")
        except OSError:
            pass
        self._connected = False

    # ---------- Connection interface ----------

    def state(self) -> dict:
        with self._lock:
            return self._state

    def send(self, kind: str, amount: int = 0, keep: tuple[int, ...] = (),
             text: str | None = None) -> None:
        if kind == "new_hand":
            self._send({"type": "new_hand"})
        elif kind == "discard":
            self._send({"type": "discard", "keep": list(keep)})
        elif kind == "chat":
            self._send({"type": "chat", "text": (text or "").strip()})
        else:
            self._send({"type": "action", "kind": kind, "amount": amount})

    def update(self, dt: float) -> None:
        pass  # server drives everything

    def start_next_hand(self) -> None:
        self.send("new_hand")

    def close(self) -> None:
        try:
            # shutdown first: on Linux/macOS close() alone neither wakes the
            # blocked recv thread nor tells the host we left
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass
        self._connected = False
