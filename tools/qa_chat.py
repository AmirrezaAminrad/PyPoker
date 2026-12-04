"""LAN chat UI QA: real server + guest client through the real GameScreen.

Verifies the T-key chat input, typing, Enter-to-send, Esc-to-cancel, and the
host chat entry point; saves qa/shots/chat.png. Exits 0 with QA-CHAT: PASS.
"""
from __future__ import annotations

import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402


def main() -> None:
    from net.client import NetworkClient
    from net.server import PokerServer
    from ui.app import App
    from ui.config import Settings
    from ui.game_screen import GameScreen

    probe = socket.socket()
    probe.bind(("", 0))
    port = probe.getsockname()[1]
    probe.close()

    server = PokerServer("holdem", port=port, num_seats=3, num_bots=1,
                         start_stack=500,
                         barks=False)   # chat-only test: no bot table talk
    server.start()

    app = App(settings=Settings(sound=False, music=False, animations="off"), demo=False)
    guest = NetworkClient("127.0.0.1", port, "Guest", timeout=3.0)
    screen = GameScreen(app, guest)
    app.screens = [screen]

    failures: list = []

    def check(label: str, cond: bool) -> None:
        print(f"  [{'ok' if cond else 'FAIL'}] {label}")
        if not cond:
            failures.append(label)

    def frame(n: int = 1, dt: float = 0.016) -> None:
        for _ in range(n):
            server.update(0.016)
            screen.update(dt)
            screen.draw(app.screen)
            pygame.display.flip()

    def key(keycode: int, uni: str = "") -> None:
        pygame.event.post(pygame.event.Event(
            pygame.KEYDOWN, {"key": keycode, "unicode": uni}))
        for event in pygame.event.get():
            screen.handle_event(event)

    deadline = time.time() + 5
    while time.time() < deadline and not guest.state():
        frame()
        time.sleep(0.01)
    check("guest received snapshots", bool(guest.state()))
    check("snapshot exposes chat feed", guest.state().get("chat") == [])

    # open the input, type, send
    key(pygame.K_t)
    check("T opens chat input", screen.chat_open)
    for ch in "gl hf":
        key(pygame.K_SPACE if ch == " " else pygame.key.key_code(ch), ch)
    check("typing lands in the buffer", screen.chat_buffer == "gl hf")
    frame(2)
    # capture with the input open — the entry bar is LAN-only, so this is
    # its only QA coverage
    pygame.image.save(app.screen,
                      str(ROOT / "qa" / "shots" / "chat_input_open.png"))
    key(pygame.K_RETURN)
    check("Enter closes the input", not screen.chat_open)

    got = False
    deadline = time.time() + 5
    while time.time() < deadline and not got:
        frame()
        chat = guest.state().get("chat") or []
        got = any(line.startswith("Guest: gl hf") for line in chat)
    check("guest sees their own chat line", got)
    check("host snapshot includes the line",
          any(line.startswith("Guest: gl hf")
              for line in server.host_state()["chat"]))

    # host side chat reaches the guest too
    server.add_chat("host", "gg wp")
    got_host = False
    deadline = time.time() + 5
    while time.time() < deadline and not got_host:
        frame()
        got_host = any(line == "Host: gg wp"
                       for line in (guest.state().get("chat") or []))
    check("guest sees the host's chat", got_host)

    # Esc cancels without sending
    key(pygame.K_t)
    for ch in "oops":
        key(pygame.key.key_code(ch), ch)
    check("consume_esc claims Esc while typing", screen.consume_esc())
    check("Esc closed the input", not screen.chat_open)
    frame(3)
    check("cancelled text was not sent",
          not any("oops" in line for line in server.chat))

    frame(5)
    pygame.image.save(app.screen, str(ROOT / "qa" / "shots" / "chat.png"))
    app.pop_screen()
    server.stop()
    pygame.quit()

    print("QA-CHAT:", "PASS" if not failures else f"FAIL ({len(failures)})")
    sys.exit(0 if not failures else 1)


if __name__ == "__main__":
    main()
