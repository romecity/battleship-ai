"""
run_http_check.py — Spin up the app in-process, run http_check, tear down.

This is a dev/CI convenience wrapper so the end-to-end HTTP suite can run in a
single short-lived command without leaving a server behind. It launches uvicorn
in a daemon thread bound to 127.0.0.1, waits for /health, runs the checks, then
asks the server to exit. Not shipped as a runtime dependency.
"""

import os
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uvicorn

from api.main import app
import tests.http_check as http_check

PORT = 8000


def main():
    config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # wait for liveness
    up = False
    for _ in range(80):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health") as r:
                if r.status == 200:
                    up = True
                    break
        except Exception:
            time.sleep(0.25)
    if not up:
        print("server did not come up")
        sys.exit(1)

    try:
        http_check.main()
    finally:
        server.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
