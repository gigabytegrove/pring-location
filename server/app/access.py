"""Keeping strangers out: which proxies to believe, how many guesses are allowed, two-step codes, and what passes for a password."""
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import struct
import threading
import time
from collections import deque

from fastapi import HTTPException

log = logging.getLogger("pring")
MAX_BODY = 2 * 1024 * 1024


# ---------------------------------------------------------------- proxies

def read_proxy(text: str):
    """One address or range. Raises ValueError with a reason people can act on."""
    text = text.strip()
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        raise ValueError(f"{text[:60]} isn't an address such as 192.168.1.20 or a range such as 172.16.0.0/12")
    if net.prefixlen < (8 if net.version == 4 else 32):
        raise ValueError(f"{text} covers too much. Anyone in it could pretend to be someone else, so enter only your proxy's address")
    return net


def split_proxies(text: str) -> list[str]:
    return [p for p in re.split(r"[\s,]+", text) if p]


class Gate:
    """Outermost layer. Believes a proxy about the visitor's address and https only if it is on the list, and refuses oversized requests."""
    trusted: list = []  # shared, so a change in the management page counts from the next request on

    def __init__(self, app):
        self.app = app

    @classmethod
    def load(cls, items: list[str]):
        nets = []
        for i in items:
            try:
                nets.append(read_proxy(i))
            except ValueError as e:
                log.warning("Ignored a trusted proxy: %s", e)
        cls.trusted = nets

    @classmethod
    def trusts(cls, address: str) -> bool:
        ip = plain_ip(address)
        return ip is not None and any(ip.version == n.version and ip in n for n in cls.trusted)

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        peer = scope["client"][0] if scope.get("client") else ""
        scope["pring_peer"] = peer
        h: dict[bytes, list[bytes]] = {}
        for k, v in scope["headers"]:
            h.setdefault(k, []).append(v)
        if self.trusts(peer):
            proto = h.get(b"x-forwarded-proto", [b""])[-1].decode("latin1").split(",")[-1].strip().lower()
            if proto in ("http", "https", "ws", "wss"):
                safe = proto in ("https", "wss")
                scope["scheme"] = ("wss" if safe else "ws") if scope["type"] == "websocket" else ("https" if safe else "http")
            # The last address that isn't one of our own proxies. Anything before it was written by the visitor.
            for hop in reversed(b",".join(h.get(b"x-forwarded-for", [])).decode("latin1").split(",")):
                ip = plain_ip(hop)
                if ip is None:
                    break
                scope["client"] = (str(ip), 0)
                if not self.trusts(str(ip)):
                    break
        if scope["type"] == "websocket":
            return await self.app(scope, receive, send)
        size = h.get(b"content-length", [b"0"])[-1]
        if not size.isdigit() or int(size) > MAX_BODY:
            body = json.dumps({"detail": "That is too large"}).encode()
            await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"connection", b"close")]})
            return await send({"type": "http.response.body", "body": body})
        got = 0

        async def limited():  # a request that doesn't say how long it is still can't go on forever
            nonlocal got
            m = await receive()
            got += len(m.get("body", b""))
            if got > MAX_BODY:
                raise HTTPException(413, "That is too large")
            return m
        await self.app(scope, limited, send)


def plain_ip(text: str):
    text = text.strip().strip('"')
    if m := re.fullmatch(r"\[([^\]]+)\](:\d+)?|(\d+\.\d+\.\d+\.\d+):\d+", text):
        text = m[1] or m[3]
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def neighborhood(address: str) -> str:
    """What one visitor can hold: a single IPv4 address, but a whole /64 of IPv6."""
    ip = plain_ip(address)
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip and ip.version == 6 else address


# ---------------------------------------------------------------- limits

class Limits:
    """Counts attempts. An attempt counts before it is judged, so many at once can't slip through; a success gives it back."""

    def __init__(self):
        self.lock = threading.Lock()
        self.seen: dict[tuple[str, int], deque] = {}

    def clear(self):
        self.seen.clear()

    def take(self, *rules: tuple[str, int, int]):
        """rules: (who, how many, in how many seconds). Raises 429 if any is used up."""
        now = time.monotonic()
        with self.lock:
            if len(self.seen) > 5000:
                self.seen = {k: q for k, q in self.seen.items() if q and q[-1] > now - k[1]}
            for who, limit, window in rules:
                q = self.seen.setdefault((who, window), deque())
                while q and q[0] <= now - window:
                    q.popleft()
                if len(q) >= limit:
                    wait = max(1, round((q[0] + window - now) / 60))
                    raise HTTPException(429, f"Too many attempts. Try again in {f'{wait} minute' if wait < 60 else f'{round(wait / 60)} hour'}"
                                        f"{'' if wait == 1 or 60 <= wait < 90 else 's'}.", headers={"Retry-After": str(wait * 60)})
            for who, _, window in rules:
                self.seen[who, window].append(now)

    def give_back(self, *rules):
        with self.lock:
            for who, _, window in rules:
                if q := self.seen.get((who, window)):
                    q.pop()


# ---------------------------------------------------------------- two-step codes (RFC 6238, what every authenticator app uses)

def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, step: int) -> str:
    mac = hmac.digest(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1)
    at = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret: str, code: str, after: int = 0) -> int | None:
    """The half minute this code belongs to, give or take one for clocks that are off. Each code works once: only later ones count."""
    code, now = re.sub(r"\s", "", code), int(time.time()) // 30
    hits = [s for s in (now - 1, now, now + 1) if s > after and hmac.compare_digest(code_at(secret, s).encode(), code.encode())]
    return hits[0] if hits else None


def recovery_codes() -> list[str]:
    a = "abcdefghjkmnpqrstuvwxyz23456789"
    return ["-".join("".join(secrets.choice(a) for _ in range(5)) for _ in range(2)) for _ in range(8)]


def tidy_recovery(code: str) -> str:
    raw = re.sub(r"[^a-z0-9]", "", code.lower())
    return f"{raw[:5]}-{raw[5:]}"


# ---------------------------------------------------------------- passwords, browsers

COMMON = {"password", "passwort", "passw0rd", "p@ssword", "p@ssw0rd", "qwerty", "qwertyuiop", "qwertyuiopasdf", "asdfghjkl", "letmein", "welcome",
          "iloveyou", "admin", "administrator", "changeme", "trustno", "sunshine", "princess", "football", "baseball", "superman", "family", "location", "pring"}


def judge_password(pw: str, username: str | None):
    """Length does most of the work. This only stops the ones that are guessed first."""
    low = pw.lower()
    core = re.sub(r"^[\W\d_]+|[\W\d_]+$", "", low)
    if len(set(low)) < 5 or core in COMMON or not core and len(pw) < 14:
        raise HTTPException(400, "That password is among the first ones people try. Three or four unrelated words work well.")
    if username and len(username) > 2 and username.lower() in low:
        raise HTTPException(400, "The password can't contain the username")


def browser_name(agent: str) -> str:
    def first(pairs, other):
        return next((name for mark, name in pairs if mark in agent), other)
    b = first((("Edg", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")), "")
    s = first((("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"), ("CrOS", "ChromeOS"), ("Mac OS", "Mac"), ("Linux", "Linux")), "")
    return f"{b} on {s}" if b and s else b or s or "Unknown browser"
