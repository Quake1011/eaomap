"""Short-lived, process-local admission control for the public API."""
from collections import OrderedDict, deque
from ipaddress import ip_address
from math import ceil
from threading import BoundedSemaphore, Lock
from time import monotonic

from flask import g, jsonify, request


# Per IP per minute, per browser per minute, all clients per 10 seconds.
# Writes and reads have separate budgets so a busy form can't block the map.
LIMITS = {
    "text": (12, 6, 40),
    "vote": (40, 20, 100),
    "status": (16, 10, 60),
    "visit": (30, 8, 100),
    "read": (180, 120, 400),
}


def _group(path: str) -> str:
    if request.method in {"GET", "HEAD"}:
        return "read"
    if path == "/api/engagement/visit":
        return "visit"
    if path == "/api/engagement/reports/status":
        return "status"
    if path.endswith(("/votes", "/feedback")):
        return "vote"
    return "text"


def _source() -> str:
    try:
        address = ip_address(request.remote_addr or "")
    except ValueError:
        return "unknown"
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # A rotating IPv6 interface identifier should not reset the budget.
        return address.exploded[:19]
    return str(address)


class PublicLimits:
    def __init__(self) -> None:
        self.lock = Lock()
        self.writes = BoundedSemaphore(6)
        self.windows: OrderedDict[tuple[str, str, int], deque[float]] = OrderedDict()
        self.totals = {group: deque() for group in LIMITS}

    def retry_after(self, group: str) -> int:
        per_ip, per_client, total = LIMITS[group]
        # Only transient process-salted identifiers, no raw IP or cookie storage.
        keys = [((group, "source", hash(_source())), per_ip)]
        token = request.cookies.get("eao_feedback_client", "")
        if 24 <= len(token) <= 120:
            keys.append(((group, "client", hash(token)), per_client))
        with self.lock:
            now = monotonic()
            checks = [(self.totals[group], 10, total)]
            for key, limit in keys:
                checks.append((self.windows.get(key, deque()), 60, limit))
            wait = 0
            for times, period, limit in checks:
                while times and times[0] <= now - period:
                    times.popleft()
                if len(times) >= limit:
                    wait = max(wait, ceil(times[0] + period - now))
            if wait:
                return wait
            self.totals[group].append(now)
            for key, _ in keys:
                self.windows.setdefault(key, deque()).append(now)
                self.windows.move_to_end(key)
            while len(self.windows) > 8192:
                self.windows.popitem(last=False)
            return 0

    def guard(self):
        if request.method == "OPTIONS" or not request.path.startswith(
            ("/api/objects/", "/api/engagement/", "/api/public/")
        ):
            return None
        group = _group(request.path)
        wait = self.retry_after(group)
        if wait:
            return jsonify(
                error="rate_limited", message=f"Слишком много запросов. Повторите через {wait} сек.",
                retry_after=wait,
            ), 429, {"Retry-After": str(wait), "Cache-Control": "no-store"}
        request.max_content_length = 32 * 1024 if group == "text" else 4 * 1024
        if (request.content_length or 0) > request.max_content_length:
            return jsonify(error="payload_too_large", message="Слишком большой объём данных."), 413
        if group != "read":
            if not self.writes.acquire(blocking=False):
                return jsonify(
                    error="rate_limited", message="Сейчас много отправок. Повторите через 3 сек.",
                    retry_after=3,
                ), 429, {"Retry-After": "3", "Cache-Control": "no-store"}
            g.public_write_slot = True
        return None

    def release(self, _error: BaseException | None) -> None:
        if g.pop("public_write_slot", False):
            self.writes.release()
