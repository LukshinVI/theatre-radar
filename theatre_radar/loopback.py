"""Loopback-only HTTP transport for the synthetic provider contract."""
from datetime import datetime
from http.client import HTTPConnection, HTTPException
from urllib.parse import quote

from theatre_radar.emulator import MAX_BYTES, WireResponse, decode


def fetch(port: int, key: tuple[str, str], received_at: datetime, *,
          timeout: float = 2.0):
    """One bounded read, no redirects or retries; not a live provider client."""
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        path = "/inventory/" + "/".join(quote(part, safe="") for part in key)
        conn.request("GET", path, headers={"Accept": "application/json"})
        with conn.getresponse() as response:
            if response.status != 200:
                return decode(WireResponse(response.status), *key, received_at)
            if response.headers.get_content_type() != "application/json":
                return decode(WireResponse(200), *key, received_at)
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                return decode(WireResponse(200), *key, received_at)
            lengths = response.headers.get_all("Content-Length", [])
            if len(lengths) > 1 or (lengths and response.getheader("Transfer-Encoding")):
                return decode(WireResponse(200), *key, received_at)
            body = response.read(MAX_BYTES + 1)
            length = response.getheader("Content-Length")
            if length is not None and (
                not length.isascii() or not length.isdecimal()
                or len(length) > 10 or int(length) != len(body)
            ):
                return decode(WireResponse(200), *key, received_at)
            return decode(WireResponse(200, body), *key, received_at)
    except (OSError, HTTPException, ValueError):
        return decode(WireResponse(503), *key, received_at)
    finally:
        conn.close()
