"""Tiny HTTP/1.1 request parser and response builder on asyncio streams."""
import asyncio
import json
from http import HTTPStatus
from urllib.parse import parse_qs, unquote, urlsplit

MAX_HEADER = 16 * 1024
MAX_BODY = 64 * 1024


class HTTPError(Exception):
    def __init__(self, status: int, message: str = ""):
        super().__init__(message)
        self.status = status
        self.message = message or HTTPStatus(status).phrase


class Request:
    def __init__(self, method, target, version, headers, body):
        self.method = method
        self.version = version
        self.headers = headers  # lowercase keys
        self.body = body
        parts = urlsplit(target)
        self.raw_path = parts.path
        self.path = unquote(parts.path)
        self.query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.cookies = {}
        for chunk in headers.get("cookie", "").split(";"):
            if "=" in chunk:
                k, v = chunk.split("=", 1)
                self.cookies[k.strip()] = v.strip()

    def json(self) -> dict:
        try:
            data = json.loads(self.body or b"{}")
        except (ValueError, UnicodeDecodeError):
            raise HTTPError(400, "Invalid JSON")
        if not isinstance(data, dict):
            raise HTTPError(400, "Invalid JSON")
        return data

    @property
    def keep_alive(self) -> bool:
        conn = self.headers.get("connection", "").lower()
        if self.version == "HTTP/1.0":
            return conn == "keep-alive"
        return conn != "close"


async def read_request(reader: asyncio.StreamReader):
    """Read one request. Returns None on clean EOF. Raises HTTPError on bad input."""
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except asyncio.IncompleteReadError as e:
        if not e.partial.strip():
            return None
        raise HTTPError(400, "Incomplete request")
    except asyncio.LimitOverrunError:
        raise HTTPError(431)
    if len(head) > MAX_HEADER:
        raise HTTPError(431)
    try:
        lines = head.decode("latin-1").split("\r\n")
        method, target, version = lines[0].split(" ")
    except ValueError:
        raise HTTPError(400, "Bad request line")
    if not version.startswith("HTTP/1.") or not target.startswith("/"):
        raise HTTPError(400, "Bad request line")
    headers = {}
    for line in lines[1:]:
        if not line:
            continue
        if ":" not in line:
            raise HTTPError(400, "Bad header")
        k, v = line.split(":", 1)
        headers[k.strip().lower()] = v.strip()
    if "transfer-encoding" in headers:
        raise HTTPError(501, "Chunked bodies not supported")
    try:
        length = int(headers.get("content-length", "0"))
    except ValueError:
        raise HTTPError(400, "Bad Content-Length")
    if length < 0:
        raise HTTPError(400, "Bad Content-Length")
    if length > MAX_BODY:
        raise HTTPError(413)
    body = await reader.readexactly(length) if length else b""
    return Request(method, target, version, headers, body)


SECURITY_HEADERS = [
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
]


def build_response(status: int, body: bytes = b"", content_type: str = "text/plain; charset=utf-8",
                   headers=None, keep_alive: bool = False) -> bytes:
    lines = [f"HTTP/1.1 {status} {HTTPStatus(status).phrase}"]
    all_headers = [("Content-Type", content_type), ("Content-Length", str(len(body)))]
    all_headers += SECURITY_HEADERS + list(headers or [])
    all_headers.append(("Connection", "keep-alive" if keep_alive else "close"))
    lines += [f"{k}: {v}" for k, v in all_headers]
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body


def json_response(status: int, data: dict, headers=None, keep_alive=False) -> bytes:
    return build_response(status, json.dumps(data).encode(), "application/json", headers, keep_alive)
