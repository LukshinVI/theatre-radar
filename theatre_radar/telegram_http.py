"""Fixed-origin Telegram HTTPS transport; no ticket-provider network path.

Each call uses a short-lived isolated standard-library worker so DNS, TLS
and response reading share a hard wall-clock deadline. Tokens travel only
over a private stdin pipe, never in the worker command line or logs.
"""
import http.client
import json
from pathlib import Path
import re
import ssl
import subprocess
import sys
from urllib.request import getproxies

HOST = "api.telegram.org"
METHODS = frozenset({"getUpdates", "sendMessage", "answerCallbackQuery"})
TOKEN = re.compile(r"[0-9]{1,20}:[A-Za-z0-9_-]{20,128}\Z")
MAX_REQUEST = 65_536
MAX_RESPONSE = 2_000_000
DEADLINE = 20
SOCKET_TIMEOUT = 15


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _validate(token, owner, method, params):
    if (not isinstance(token, str) or not TOKEN.fullmatch(token)
            or not _integer(owner, 1, 2**63-1)
            or not isinstance(method, str) or method not in METHODS
            or not isinstance(params, dict)):
        raise ValueError("invalid Telegram configuration or request")
    if method == "sendMessage":
        if (not _integer(params.get("chat_id"), 1, 2**63-1)
                or params["chat_id"] != owner
                or set(params) - {"chat_id", "text", "reply_markup", "link_preview_options"}
                or not isinstance(params.get("text"), str)
                or not 1 <= len(params["text"]) <= 4096):
            raise ValueError("invalid recipient or message")
    elif method == "getUpdates":
        if (set(params) - {"offset", "limit", "timeout", "allowed_updates"}
                or not _integer(params.get("limit"), 1, 20)
                or not _integer(params.get("timeout"), 0, 10)
                or ("offset" in params and not _integer(params["offset"], 0, 2**63-1))
                or params.get("allowed_updates") != ["message", "callback_query"]):
            raise ValueError("invalid poll request")
    else:
        identity = params.get("callback_query_id")
        if (set(params) != {"callback_query_id"} or not isinstance(identity, str)
                or not 1 <= len(identity) <= 128 or not identity.isascii()
                or not identity.isprintable()):
            raise ValueError("invalid callback acknowledgement")


def _encode(token, owner, method, params):
    _validate(token, owner, method, params)
    request = json.dumps([token, owner, method, params], ensure_ascii=True,
                         separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(request) > MAX_REQUEST:
        raise ValueError("Telegram request too large")
    return request


def _exchange(token, owner, method, params, *, connection=None):
    """Single request, no redirect, no implicit proxy, no retry."""
    _validate(token, owner, method, params)
    if any(value for name, value in getproxies().items() if name != "no"):
        raise OSError("Telegram proxy configuration unsupported")
    body = json.dumps(params, ensure_ascii=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")
    if len(body) > MAX_REQUEST:
        raise ValueError("Telegram request too large")
    conn = connection if connection is not None else http.client.HTTPSConnection(
        HOST, 443, timeout=SOCKET_TIMEOUT, context=ssl.create_default_context())
    status = None
    try:
        conn.request("POST", "/bot" + token + "/" + method, body=body,
                     headers={"Content-Type": "application/json",
                              "Accept": "application/json",
                              "Accept-Encoding": "identity",
                              "Connection": "close"})
        with conn.getresponse() as response:
            status = response.status
            if (not _integer(response.status, 100, 599)
                    or 300 <= response.status < 400
                    or response.headers.get_content_type() != "application/json"
                    or response.getheader("Content-Encoding", "identity").lower() != "identity"):
                raise OSError("invalid Telegram response")
            lengths = response.headers.get_all("Content-Length", [])
            transfers = response.headers.get_all("Transfer-Encoding", [])
            if (len(lengths) > 1 or len(transfers) > 1 or (lengths and transfers)
                    or (transfers and transfers[0].lower() != "chunked")):
                raise OSError("invalid Telegram response framing")
            if lengths and (not lengths[0].isascii() or not lengths[0].isdecimal()
                            or len(lengths[0]) > 10 or int(lengths[0]) > MAX_RESPONSE):
                raise OSError("invalid Telegram response length")
            data = response.read(MAX_RESPONSE+1)
            if len(data) > MAX_RESPONSE or (lengths and int(lengths[0]) != len(data)):
                raise OSError("invalid Telegram response length")
            return response.status, data
    except (OSError, http.client.HTTPException, ValueError):
        if status in (401, 403, 409, 429):
            # Preserve a known explicit hold even if its body is unusable.
            return status, b""
        raise
    finally:
        conn.close()


def _worker():
    """Private subprocess entry point; no diagnostic output on failure."""
    try:
        raw = sys.stdin.buffer.read(MAX_REQUEST+1)
        if len(raw) > MAX_REQUEST:
            return 1
        args = json.loads(raw.decode("ascii"))
        if not isinstance(args, list) or len(args) != 4:
            return 1
        status, body = _exchange(*args)
        sys.stdout.buffer.write(str(status).encode("ascii")+b"\n"+body)
        return 0
    except Exception:
        return 1


class TelegramHTTPS:
    """Explicitly constructed transport; not connected to a production runner."""

    def __init__(self, token: str, owner: int):
        _validate(token, owner, "getUpdates",
                  {"limit": 1, "timeout": 0, "allowed_updates": ["message", "callback_query"]})
        self._token = token
        self._owner = owner

    def __call__(self, method: str, params: dict):
        from theatre_radar.telegram import Reply

        raw = _encode(self._token, self._owner, method, params)
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
                input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=DEADLINE, check=False)
        except (OSError, subprocess.SubprocessError):
            raise OSError("Telegram transport unavailable") from None
        if result.returncode or len(result.stdout) > MAX_RESPONSE+4:
            raise OSError("Telegram transport unavailable")
        status, separator, body = result.stdout.partition(b"\n")
        if (separator != b"\n" or len(status) != 3 or not status.isdigit()
                or not _integer(int(status), 100, 599)):
            raise OSError("invalid Telegram transport result")
        return Reply(int(status), body)


if __name__ == "__main__":
    sys.exit(_worker())
