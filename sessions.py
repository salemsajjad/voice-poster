"""Short-lived results and orders. They live in RAM only and are gone after a restart."""
from __future__ import annotations

import secrets
import time
from collections import deque
from dataclasses import dataclass, field

import config
from analysis import VoiceProfile

PRODUCTS = ("poster",)


@dataclass
class Session:
    """The results of one upload. It has no audio."""
    sid: str
    user_id: int
    profile: VoiceProfile
    created: float


@dataclass
class Order:
    oid: str
    user_id: int
    product: str
    session: Session
    options: dict
    created: float
    paid: bool = False


def make_payload(product: str, user_id: int, order_id: str) -> str:
    return f"{product}:{user_id}:{order_id}"


def parse_payload(payload: str) -> tuple | None:
    """Return (product, user_id, order_id), or None if the payload is not valid."""
    parts = payload.split(":")
    if len(parts) != 3 or parts[0] not in PRODUCTS or not parts[2]:
        return None
    if not (parts[1].isascii() and parts[1].isdigit()):
        return None
    return parts[0], int(parts[1]), parts[2]


@dataclass
class Sessions:
    ttl: float = field(default_factory=lambda: config.KEEP_RESULTS_HOURS * 3600)
    _sessions: dict = field(default_factory=dict)      # user_id: Session
    _orders: dict = field(default_factory=dict)        # order_id: Order
    _uploads: dict = field(default_factory=dict)       # user_id: upload times

    def _fresh(self, item) -> bool:
        return time.time() - item.created < self.ttl

    def add(self, user_id: int, profile: VoiceProfile) -> Session:
        s = Session(secrets.token_hex(4), user_id, profile, time.time())
        self._sessions[user_id] = s
        return s

    def get(self, user_id: int, sid: str | None = None) -> Session | None:
        s = self._sessions.get(user_id)
        return s if s and self._fresh(s) and sid in (None, s.sid) else None

    def new_order(self, session: Session, product: str, **options) -> Order:
        o = Order(secrets.token_hex(6), session.user_id, product, session, options, time.time())
        self._orders[o.oid] = o
        return o

    def check_order(self, payload: str, user_id: int) -> tuple:
        """Return (Order, "") or (None, reason for the user)."""
        parsed = parse_payload(payload)
        if not parsed:
            return None, "This invoice is not valid. Please start again."
        product, owner, oid = parsed
        if owner != user_id:
            return None, "This invoice belongs to another person. Please send your own voice first."
        o = self._orders.get(oid)
        if not o or o.product != product or o.user_id != user_id or not self._fresh(o):
            return None, "This result has expired. Please send your voice again, you were not charged."
        return o, ""

    def allow_upload(self, user_id: int) -> bool:
        times = self._uploads.setdefault(user_id, deque())
        now = time.time()
        while times and now - times[0] > 3600:
            times.popleft()
        if len(times) >= config.MAX_UPLOADS_PER_HOUR:
            return False
        times.append(now)
        return True

    def forget(self, user_id: int) -> None:
        self._sessions.pop(user_id, None)
        self._orders = {k: o for k, o in self._orders.items() if o.user_id != user_id}

    def cleanup(self) -> None:
        now = time.time()
        self._sessions = {k: s for k, s in self._sessions.items() if self._fresh(s)}
        self._orders = {k: o for k, o in self._orders.items() if self._fresh(o)}
        self._uploads = {k: t for k, t in self._uploads.items() if t and now - t[-1] < 3600}
