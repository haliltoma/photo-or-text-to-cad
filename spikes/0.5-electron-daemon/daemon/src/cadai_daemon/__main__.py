import argparse
import json
import os
import secrets
import socket
import sys
import threading
import time

import uvicorn

from . import __version__
from .app import create_app


def _watch_stdin(server: uvicorn.Server) -> None:
    """The parent owns our lifetime: when its end of stdin closes, shut down."""
    sys.stdin.buffer.read()
    server.should_exit = True
    time.sleep(5)  # graceful shutdown got stuck (e.g. open SSE stream): force it
    os._exit(0)


def main() -> None:
    parser = argparse.ArgumentParser(prog="cadai-daemon")
    parser.add_argument("--allow-origin", action="append", default=[], help="browser Origin allowed to call the API")
    parser.add_argument("--watch-stdin", action="store_true", help="exit when stdin reaches EOF")
    args = parser.parse_args()

    # Bind port 0 ourselves and hand the listening socket to uvicorn: no free-port race.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)

    app = create_app(token, port, args.allow_origin)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=2))
    if args.watch_stdin:
        threading.Thread(target=_watch_stdin, args=(server,), daemon=True).start()

    print(json.dumps({"host": "127.0.0.1", "port": port, "token": token, "pid": os.getpid(), "version": __version__}), flush=True)
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
