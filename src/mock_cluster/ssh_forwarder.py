#!/usr/bin/env python3
"""Fixed-purpose TCP forwarder from host loopback to the internal login SSH."""

from __future__ import annotations

import os
import selectors
import socket
import socketserver

UPSTREAM_HOST = os.environ.get("MOCK_CLUSTER_SSH_UPSTREAM", "login")
UPSTREAM_PORT = 22
LISTEN_PORT = 2222

# A reaper for connections whose peer vanished without closing, not a session limit. It was 60s,
# which is shorter than several things the forwarder legitimately carries: a device login, idle
# while the browser approval happens, dies at exactly the point the user has walked away from the
# terminal — and the failure surfaces as "Connection to 127.0.0.1 closed by remote host", which
# reads as the login being rejected rather than the pipe being cut. An episode that thinks for a
# minute without emitting a byte is the same bug with a quieter symptom. The client also sends
# keepalives now (`ServerAliveInterval` in `substrate.ssh_argv`), so a live but silent session
# stays under this ceiling on its own; the ceiling only has to catch the genuinely dead.
IDLE_TIMEOUT_S = float(os.environ.get("MOCK_CLUSTER_SSH_IDLE_TIMEOUT", "900"))


class Forward(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        try:
            upstream = socket.create_connection((UPSTREAM_HOST, UPSTREAM_PORT), timeout=5)
        except OSError:
            return
        with upstream:
            self.request.setblocking(False)
            upstream.setblocking(False)
            selector = selectors.DefaultSelector()
            selector.register(self.request, selectors.EVENT_READ, upstream)
            selector.register(upstream, selectors.EVENT_READ, self.request)
            while True:
                ready = selector.select(timeout=IDLE_TIMEOUT_S)
                if not ready:
                    return
                for key, _ in ready:
                    destination = key.data
                    try:
                        block = key.fileobj.recv(65536)
                    except OSError:
                        return
                    if not block:
                        return
                    try:
                        destination.sendall(block)
                    except OSError:
                        return


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 16


if __name__ == "__main__":
    with Server(("0.0.0.0", LISTEN_PORT), Forward) as server:
        server.serve_forever()
