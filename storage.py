"""The database (SQLite).

What is saved: coded user ids, consent, dates of use, payments.
What is never saved: audio, voice numbers, names, usernames, phone numbers, IP addresses.

The coded id is an HMAC of the Telegram id with a secret key that is kept in its own file.
Without that key the codes cannot be turned back into Telegram ids. Only the payments table
holds the real Telegram id, because Telegram needs it for refunds.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    user_key TEXT PRIMARY KEY, consent_version INTEGER NOT NULL DEFAULT 0, consent_at INTEGER,
    created_at INTEGER NOT NULL, last_seen INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payments(
    charge_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, product TEXT NOT NULL, stars INTEGER NOT NULL,
    payload TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('paid','delivered','refunded')),
    created_at INTEGER NOT NULL);
"""


def _private(path: Path) -> None:
    try:
        os.chmod(path, 0o600)       # full effect on Linux only
    except OSError:
        pass


class Storage:
    def __init__(self, db_path=None, key_path=None):
        db_path, key_path = Path(db_path or config.SQLITE_PATH), Path(key_path or config.SECRET_KEY_PATH)
        for folder in (db_path.parent, key_path.parent):
            folder.mkdir(parents=True, exist_ok=True)
        if not key_path.exists():
            key_path.write_bytes(secrets.token_bytes(32))
            _private(key_path)
        self._key = key_path.read_bytes()
        self._lock = threading.RLock()
        self._db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA secure_delete=ON")      # overwrite deleted rows with zeros
        self._db.executescript(SCHEMA)
        _private(db_path)

    def close(self):
        self._db.close()

    def _run(self, sql: str, *args) -> sqlite3.Cursor:
        with self._lock:
            return self._db.execute(sql, args)

    def _one(self, sql: str, *args):
        with self._lock:
            return self._db.execute(sql, args).fetchone()

    def _all(self, sql: str, *args) -> list:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def key(self, user_id: int) -> str:
        return hmac.new(self._key, str(user_id).encode(), hashlib.sha256).hexdigest()[:32]

    # ------------------------------------------------------------ users and consent
    def get_or_create_user(self, user_id: int) -> dict:
        k, now = self.key(user_id), int(time.time())
        self._run("INSERT INTO users(user_key, created_at, last_seen) VALUES(?,?,?) "
                  "ON CONFLICT(user_key) DO UPDATE SET last_seen=excluded.last_seen", k, now, now)
        return dict(self._one("SELECT * FROM users WHERE user_key=?", k))

    def has_consent(self, user_id: int) -> bool:
        row = self._one("SELECT consent_version FROM users WHERE user_key=?", self.key(user_id))
        return bool(row and row[0] >= config.CONSENT_VERSION)

    def give_consent(self, user_id: int) -> None:
        self.get_or_create_user(user_id)
        self._run("UPDATE users SET consent_version=?, consent_at=? WHERE user_key=?",
                  config.CONSENT_VERSION, int(time.time()), self.key(user_id))

    # ------------------------------------------------------------ payments
    def record_payment(self, charge_id: str, user_id: int, product: str, stars: int, payload: str) -> bool:
        """False if this payment was already recorded (Telegram can send an update twice)."""
        cur = self._run("INSERT OR IGNORE INTO payments VALUES(?,?,?,?,?,'paid',?)",
                        charge_id, user_id, product, stars, payload, int(time.time()))
        return cur.rowcount == 1

    def mark_delivered(self, charge_id: str) -> bool:
        return self._run("UPDATE payments SET status='delivered' WHERE charge_id=? AND status='paid'", charge_id).rowcount == 1

    def mark_refunded(self, charge_id: str) -> bool:
        return self._run("UPDATE payments SET status='refunded' WHERE charge_id=? AND status<>'refunded'", charge_id).rowcount == 1

    def payment(self, charge_id: str) -> dict | None:
        row = self._one("SELECT * FROM payments WHERE charge_id=?", charge_id)
        return dict(row) if row else None

    def payments_of(self, user_id: int, limit: int = 5) -> list:
        return [dict(r) for r in self._all(
            "SELECT * FROM payments WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?", user_id, limit)]

    def undelivered(self) -> list:
        return [dict(r) for r in self._all("SELECT * FROM payments WHERE status='paid'")]

    # ------------------------------------------------------------ privacy
    def delete_user_data(self, user_id: int) -> None:
        """Delete everything except payments (tax law)."""
        self._run("DELETE FROM users WHERE user_key=?", self.key(user_id))

    def forget_inactive(self, days: int) -> int:
        limit = int(time.time()) - days * 86400
        return self._run("DELETE FROM users WHERE last_seen<?", limit).rowcount
