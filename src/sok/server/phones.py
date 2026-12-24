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
"""The phones linked to S.O.K Server.

A logged-in user makes a code, shown as a QR code and as text, which works
once and for CODE_MINUTES minutes. The app gives it back with the name of the
phone, and gets a token of its own: valid until the phone is removed, here or
by the app. The database only holds the SHA-256 of the token; the code stays
in memory, so a restart forgets it. Its row also holds where to notify it
(server/push.py), gone with it.

What a phone can do is decided by the routes (for_phones in api/auth.py).
"""

import hmac
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from sok.server.auth import Attempts, iso, token_hash
from sok.server.db import Database

# What the app and this server agree on. Raised only when a change breaks an
# app already installed: a route or a field it uses that goes away or changes
# its meaning. Something added does not count.
APP_API = 1

TOKEN_PREFIX = "sokp_"
CODE_MINUTES = 5
CODE_LENGTH = 8
# No I, L, O, 0 nor 1: the code is also typed by hand.
CODE_SIGNS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
MAX_NAME_LENGTH = 60
# last_seen is a date to read, not a log: written at most this often.
SEEN_EVERY = timedelta(minutes=5)

_COLUMNS = "id, name, created, last_seen"


class WrongCode(Exception):
    """Not the code shown, or no longer: used, expired or replaced."""


class InvalidName(ValueError):
    """An empty name, or one longer than MAX_NAME_LENGTH."""


class UnknownPhone(Exception):
    """No phone has this id."""


def _name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME_LENGTH or not name.isprintable():
        raise InvalidName(name)
    return name


class Phones:
    """The linked phones, in the database, and the code that links one."""

    def __init__(self, db: Database, clock: Callable[[], float] = time.time) -> None:
        self._db = db
        self._clock = clock
        self._lock = threading.Lock()
        # The hash of the code shown, and when it ends.
        self._code: Optional[Tuple[str, float]] = None
        self._attempts = Attempts(clock)

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), timezone.utc)

    # ---------------------------------------------------------------- Code

    def make_code(self) -> Dict[str, Any]:
        """A new code; the one before no longer works.

        Returns:
            {"code", "expires" (ISO, UTC), "seconds"}.
        """
        code = "".join(secrets.choice(CODE_SIGNS) for _ in range(CODE_LENGTH))
        seconds = CODE_MINUTES * 60
        with self._lock:
            self._code = (token_hash(code), self._clock() + seconds)
        self._attempts.clear()
        expires = self._now() + timedelta(seconds=seconds)
        return {"code": code, "expires": iso(expires), "seconds": seconds}

    def forget_code(self) -> None:
        with self._lock:
            self._code = None

    def link(self, code: str, name: str) -> Dict[str, Any]:
        """Link a phone with the code shown, which then no longer works.

        Returns:
            The phone, and its "token", given this once.

        Raises:
            InvalidName: The code still works.
            TooManyAttempts: After several wrong codes.
            WrongCode: Wrong, used or expired.
        """
        name = _name(name)
        self._attempts.check()
        given = token_hash(re.sub(r"[\s-]", "", code).upper())
        with self._lock:
            kept = self._code
            valid = (
                kept is not None
                and kept[1] > self._clock()
                and hmac.compare_digest(kept[0], given)
            )
            if valid:
                self._code = None
        if not valid:
            self._attempts.failed()
            raise WrongCode()
        self._attempts.clear()
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        now = iso(self._now())
        with self._db.transaction() as db:
            row = db.execute(
                "INSERT INTO phones (name, token_hash, created, last_seen) "
                f"VALUES (?, ?, ?, ?) RETURNING {_COLUMNS}",
                (name, token_hash(token), now, now),
            ).fetchone()
        return {**dict(row), "token": token}

    # -------------------------------------------------------------- Phones

    def all(self) -> List[Dict[str, Any]]:
        """The phones, the last linked first: {id, name, created, last_seen}."""
        with self._db.transaction() as db:
            rows = db.execute(
                f"SELECT {_COLUMNS} FROM phones ORDER BY id DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def of(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        """The phone of a token, seen now; None when it is not linked."""
        if not token:
            return None
        now = self._now()
        with self._db.transaction() as db:
            row = db.execute(
                f"SELECT {_COLUMNS} FROM phones WHERE token_hash = ?",
                (token_hash(token),),
            ).fetchone()
            if row is None:
                return None
            phone = dict(row)
            if phone["last_seen"] <= iso(now - SEEN_EVERY):
                phone["last_seen"] = iso(now)
                db.execute(
                    "UPDATE phones SET last_seen = ? WHERE id = ?",
                    (phone["last_seen"], phone["id"]),
                )
        return phone

    def rename(self, phone_id: int, name: str) -> None:
        """Raises InvalidName or UnknownPhone."""
        name = _name(name)
        with self._db.transaction() as db:
            done = db.execute(
                "UPDATE phones SET name = ? WHERE id = ?", (name, phone_id)
            )
        if not done.rowcount:
            raise UnknownPhone(phone_id)

    def remove(self, phone_id: int) -> None:
        """Its token no longer works. Raises UnknownPhone."""
        with self._db.transaction() as db:
            done = db.execute("DELETE FROM phones WHERE id = ?", (phone_id,))
        if not done.rowcount:
            raise UnknownPhone(phone_id)
