"""Bezpečnostní utility pro FastAPI portál (SSRF ochrana a rate limiting)."""

from collections import defaultdict, deque
import ipaddress
import socket
import threading
import time
from urllib.parse import urlparse
from fastapi import HTTPException, Request
from aiaudit.config import get_settings

_FORBIDDEN_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "host.docker.internal",
    "metadata.google.internal",
}


def _is_disallowed_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def validate_target_url(url: str, field_name: str = "URL") -> str:
    """Ověří formát URL a v produkčním režimu blokuje interní/SSRF cíle."""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise HTTPException(
            status_code=400,
            detail=f"Neplatná {field_name}: povoleny jsou pouze HTTP/HTTPS adresy.",
        )

    settings = get_settings()
    if settings.allow_private_targets:
        return cleaned

    host = parsed.hostname.lower().rstrip(".")
    if host in _FORBIDDEN_HOSTS or host.endswith((".local", ".internal")):
        raise HTTPException(
            status_code=400,
            detail=f"Zakázaná {field_name}: interní síťové adresy nejsou povoleny.",
        )

    # Kontrola literální IP adresy
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None

    if addr is not None:
        if _is_disallowed_ip(addr):
            raise HTTPException(
                status_code=400,
                detail=f"Zakázaná {field_name}: privátní nebo loopback IP není povolena.",
            )
        return cleaned

    # DNS resoluce – pokud se přeloží na privátní IP, zablokujeme
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return cleaned

    for info in infos:
        ip_str = info[4][0]
        try:
            resolved_addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if _is_disallowed_ip(resolved_addr):
            raise HTTPException(
                status_code=400,
                detail=f"Zakázaná {field_name}: doména směřuje do interní sítě.",
            )
    return cleaned


class SlidingWindowRateLimiter:
    """Jednoduchý in-memory rate limiter s klouzavým oknem."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, bucket: str, key: str, limit: int, window_seconds: int = 60) -> None:
        if limit <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        full_key = f"{bucket}:{key}"
        with self._lock:
            q = self._buckets[full_key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail="Příliš mnoho požadavků. Zkuste to prosím za chvíli.",
                )
            q.append(now)

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    """Vrátí IP adresu klienta (s respektováním X-Forwarded-For za reverse proxy)."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
