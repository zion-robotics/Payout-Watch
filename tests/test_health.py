import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import requests

from payout_guard.health import start


def test_health_page_answers_get_and_head():
    server = start(0)                       # port 0 = any free port
    port = server.server_address[1]
    try:
        assert requests.get(f"http://127.0.0.1:{port}/", timeout=5).text == "Payout Watch is running"
        assert requests.head(f"http://127.0.0.1:{port}/health", timeout=5).status_code == 200
    finally:
        server.shutdown()
