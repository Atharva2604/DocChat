"""WebSocket handshake behaviour.

Only the pre-database paths are tested here: the route opens a raw
SessionLocal() of its own (not the injected test session), so anything past
the key check would hit the real PostgreSQL.
"""


def _close_code(client, url: str) -> int:
    """Connect and read frames until the server closes; return the code."""
    with client.websocket_connect(url) as ws:
        while True:
            msg = ws.receive()
            if msg["type"] == "websocket.close":
                return msg["code"]


def test_ws_without_api_key_closes_4401(client):
    assert _close_code(client, "/ws/documents/any-id") == 4401


def test_ws_with_bogus_api_key_closes_4401(client):
    url = "/ws/documents/any-id?api_key=dc_live_definitely_wrong"
    assert _close_code(client, url) == 4401
