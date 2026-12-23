# ===----------------------------------------------------------------------=== #
#
# This source file is part of the S.O.K open source project
#
# Copyright (c) 2026 Opale
# Licensed under the MIT License
#
# See LICENSE for license information
#
# ===----------------------------------------------------------------------=== #
"""The account of S.O.K Server and its sessions.

One account, created on the first visit or from SOK_USERNAME and
SOK_PASSWORD. The password is hashed with Argon2. A login opens a session
of 30 days, kept in a cookie; the database only holds the SHA-256 of its
token. After 5 failed logins, the next attempts wait 30 seconds.

The sort key lets another program say that a download is finished
(server/api/sort_now.py), and nothing else. The database holds its SHA-256
only: it is shown once, when it is made.

A phone has an access of its own (server/phones.py).
"""

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from sok.server.db import Database

logger = logging.getLogger(__name__)

COOKIE_NAME = "sok_session"
SESSION_DAYS = 30
MAX_FAILURES = 5
WAIT_SECONDS = 30
MIN_PASSWORD_LENGTH = 8

# The sort key in the options table: {"hash", "created"}.
SORT_KEY = "sort_key"


def auth_disabled() -> bool:
    """Whether SOK_AUTH=none turns the login off (behind a reverse proxy)."""
    return os.environ.get("SOK_AUTH", "").strip().lower() == "none"


class AccountExists(Exception):
    """The account is already created."""


class InvalidAccount(ValueError):
    """An empty user name, or a password shorter than MIN_PASSWORD_LENGTH."""


class TooManyAttempts(Exception):
    """Too many failed logins: wait retry_after seconds."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(retry_after)
        self.retry_after = retry_after


class Attempts:
    """Counts the failures in a row: after MAX_FAILURES, each new attempt
    waits WAIT_SECONDS after the last failure. In memory: a restart clears it.
    """

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: List[float] = []

    def check(self) -> None:
        """Raises TooManyAttempts while the next attempt has to wait."""
        with self._lock:
            if len(self._failures) >= MAX_FAILURES:
                wait = self._failures[-1] + WAIT_SECONDS - self._clock()
                if wait > 0:
                    raise TooManyAttempts(int(wait) + 1)

    def failed(self) -> None:
        with self._lock:
            self._failures.append(self._clock())

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


class Accounts:
    """The account, its login and its sessions, in the database."""

    def __init__(self, db: Database, clock: Callable[[], float] = time.time) -> None:
        self._db = db
        self._clock = clock
        self._hasher = PasswordHasher()
        self._attempts = Attempts(clock)

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), timezone.utc)

    def username(self) -> Optional[str]:
        """The user name of the account, or None before it is created."""
        with self._db.transaction() as db:
            row = db.execute("SELECT username FROM account WHERE id = 1").fetchone()
        return row["username"] if row else None

    def exists(self) -> bool:
        return self.username() is not None

    def create(self, username: str, password: str) -> None:
        """Create the account.

        Raises:
            InvalidAccount: An empty user name or a too short password.
            AccountExists: The account is already created.
        """
        username = username.strip()
        if not username or len(password) < MIN_PASSWORD_LENGTH:
            raise InvalidAccount(username)
        password_hash = self._hasher.hash(password)
        with self._db.transaction() as db:
            if db.execute("SELECT 1 FROM account").fetchone():
                raise AccountExists(username)
            db.execute(
                "INSERT INTO account (id, username, password_hash, created) "
                "VALUES (1, ?, ?, ?)",
                (username, password_hash, iso(self._now())),
            )
        logger.info("Account %s created", username)

    def create_from_env(self) -> bool:
        """Create the account from SOK_USERNAME and SOK_PASSWORD, if none exists.

        Returns:
            True when the account was created.
        """
        username = os.environ.get("SOK_USERNAME", "")
        password = os.environ.get("SOK_PASSWORD", "")
        if not username or not password or self.exists():
            return False
        try:
            self.create(username, password)
        except InvalidAccount:
            logger.warning(
                "SOK_USERNAME/SOK_PASSWORD ignored: the password needs %d characters",
                MIN_PASSWORD_LENGTH,
            )
            return False
        except AccountExists:
            return False
        return True

    def reset_from_env(self) -> bool:
        """Give the account the password of SOK_PASSWORD, with
        SOK_RESET_PASSWORD=1: the way back from a forgotten password.

        SOK_USERNAME, when set, renames the account too. The open sessions
        are closed and the linked phones removed: someone else may have had
        the password. Nothing else changes: the settings, the history and the
        analyses stay.

        Returns:
            True when the password was changed.
        """
        if os.environ.get("SOK_RESET_PASSWORD", "").strip().lower() not in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return False
        password = os.environ.get("SOK_PASSWORD", "")
        username = os.environ.get("SOK_USERNAME", "").strip() or self.username()
        if not self.exists():
            return False
        if not username or len(password) < MIN_PASSWORD_LENGTH:
            logger.warning(
                "SOK_RESET_PASSWORD ignored: SOK_PASSWORD needs %d characters",
                MIN_PASSWORD_LENGTH,
            )
            return False
        password_hash = self._hasher.hash(password)
        with self._db.transaction() as db:
            db.execute(
                "UPDATE account SET username = ?, password_hash = ? WHERE id = 1",
                (username, password_hash),
            )
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM phones")
        self._attempts.clear()
        logger.warning(
            "Password of %s reset from SOK_PASSWORD: remove SOK_RESET_PASSWORD",
            username,
        )
        return True

    def check(self, username: str, password: str) -> bool:
        """Check a login.

        Raises:
            TooManyAttempts: After MAX_FAILURES failures, until WAIT_SECONDS
                have passed since the last one.
        """
        self._attempts.check()
        with self._db.transaction() as db:
            row = db.execute(
                "SELECT username, password_hash FROM account WHERE id = 1"
            ).fetchone()
        valid = False
        if row is not None:
            try:
                valid = self._hasher.verify(row["password_hash"], password)
            except (VerificationError, InvalidHashError):
                valid = False
            valid = valid and secrets.compare_digest(
                row["username"].encode(), username.strip().encode()
            )

        if valid:
            self._attempts.clear()
        else:
            self._attempts.failed()
        if valid and self._hasher.check_needs_rehash(row["password_hash"]):
            with self._db.transaction() as db:
                db.execute(
                    "UPDATE account SET password_hash = ? WHERE id = 1",
                    (self._hasher.hash(password),),
                )
        return valid

    def open_session(self) -> str:
        """Open a session of SESSION_DAYS days and return its token."""
        token = secrets.token_urlsafe(32)
        now = self._now()
        with self._db.transaction() as db:
            db.execute("DELETE FROM sessions WHERE expires <= ?", (iso(now),))
            db.execute(
                "INSERT INTO sessions (token_hash, created, expires) VALUES (?, ?, ?)",
                (
                    token_hash(token),
                    iso(now),
                    iso(now + timedelta(days=SESSION_DAYS)),
                ),
            )
        return token

    def session_valid(self, token: Optional[str]) -> bool:
        """Whether a token is the one of an open, unexpired session."""
        if not token:
            return False
        with self._db.transaction() as db:
            row = db.execute(
                "SELECT expires FROM sessions WHERE token_hash = ?",
                (token_hash(token),),
            ).fetchone()
        return row is not None and row["expires"] > iso(self._now())

    def close_session(self, token: Optional[str]) -> None:
        if not token:
            return
        with self._db.transaction() as db:
            db.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),)
            )

    def make_sort_key(self) -> str:
        """A new sort key; the one before no longer works."""
        key = secrets.token_urlsafe(32)
        value = {"hash": token_hash(key), "created": iso(self._now())}
        with self._db.transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                (SORT_KEY, json.dumps(value)),
            )
        return key

    def remove_sort_key(self) -> None:
        with self._db.transaction() as db:
            db.execute("DELETE FROM options WHERE key = ?", (SORT_KEY,))

    def _sort_key(self) -> Optional[Dict[str, str]]:
        with self._db.transaction() as db:
            row = db.execute(
                "SELECT value FROM options WHERE key = ?", (SORT_KEY,)
            ).fetchone()
        return json.loads(row["value"]) if row else None

    def sort_key_created(self) -> Optional[str]:
        """When the sort key was made; None without one."""
        kept = self._sort_key()
        return kept["created"] if kept else None

    def sort_key_valid(self, key: str) -> bool:
        kept = self._sort_key()
        return kept is not None and hmac.compare_digest(kept["hash"], token_hash(key))
