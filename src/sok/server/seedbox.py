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
"""The seedbox: fetch the finished downloads of a remote server.

A seedbox is reached in SFTP (asyncssh), FTPS or FTP (ftplib, in a thread).
Each pass (Fetcher.run_pass) lists its remote folder, subfolders included,
and takes a file only when it is finished: the same size and date as at the
pass before, and not fetched before (the table seedbox_files). A file fetched
whose date alone changed, or that moved to another folder there, is still the
same file: it is not fetched again. One gone from the list is remembered for
REMEMBER_DAYS, for a disk of the seedbox that comes back or a slow move.

The first time a place (host and folder) is listed, if it has files, nothing
is fetched: the user is asked what to fetch of what is there (Place, choose()).
What they leave stays LEFT; what arrives later is always fetched.

Files arrive by item: a file at the top of the remote folder, or a top
folder (an album, a season) with all its files. An item waits while one of
its files still moves on the seedbox. Its files are downloaded into the
hidden folder STAGING of the arrival, as `<name>.part`; a cut leaves the
.part, and the next pass goes on from its size. Once every file of the item
is complete, they move into the arrival under the same subfolders, so the
analysis and the automatic sorting never see half an album. The files stay
on the seedbox.

Before each download, the room left on the disk of the arrival folder, less
the margin kept free (free_space_margin_gb), must hold what is left to
fetch: else the file waits for the next pass. A maximum rate (MB/s) slows
every transfer.

SFTP trusts the key of the seedbox the first time and remembers it: a key
that changes later stops the pass (a server that pretends to be the
seedbox). FTPS checks the certificate as a browser does.
"""

import asyncio
import contextlib
import ftplib
import json
import logging
import os
import posixpath
import shutil
import ssl
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple, cast

from sok.server.db import Database

logger = logging.getLogger(__name__)

PROTOCOLS = ("sftp", "ftps", "ftp")
DEFAULT_PORTS = {"sftp": 22, "ftps": 21, "ftp": 21}

# The suffix of a file being fetched.
PART = ".part"

# The hidden folder of the arrival where an item is fetched before it moves
# out whole; the analysis and the automatic sorting skip hidden folders.
STAGING = ".sok-incoming"

# Bytes read at once.
CHUNK = 64 * 1024

# Seconds to wait for the seedbox to answer.
TIMEOUT = 30

# Days a fetched file gone from the seedbox is remembered.
REMEMBER_DAYS = 30

# The states of a file (seedbox_files.fetched). A file just left is LEAVING
# until the next pass: one that changed meanwhile was still downloading there,
# so it is to fetch like what arrives later.
TO_FETCH, FETCHED, LEFT, LEAVING = 0, 1, 2, 3

# Files a client leaves while it downloads, on the seedbox itself: never
# taken.
_PARTIAL = (".part", ".partial", ".!qb", ".!ut", ".crdownload", ".download")


class SeedboxError(Exception):
    """The seedbox cannot be used: `code` says why, for the screens.

    Codes: unreachable, sftp_port (FTP asked on a port that speaks SFTP),
    refused (user, password or key), host_key_changed,
    no_folder, certificate, arrival (the arrival folder cannot be written),
    cut (the connection dropped during a transfer).
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass
class Seedbox:
    """Where a seedbox is and how to reach it."""

    host: str
    remote_folder: str
    arrival: Path
    protocol: str = "sftp"
    port: Optional[int] = None
    username: str = ""
    password: str = ""
    # A private key in OpenSSH or PEM text (SFTP only).
    key: str = ""
    # MB/s; None or 0 for no limit.
    rate_mb: Optional[float] = None
    # Its id in the data model: several seedboxes may exist.
    id: str = "main"

    @property
    def real_port(self) -> int:
        return self.port or DEFAULT_PORTS.get(self.protocol, 22)


@dataclass(frozen=True)
class RemoteFile:
    """A file of the seedbox: its path under the remote folder, POSIX."""

    path: str
    size: int
    mtime: int


class Client(Protocol):
    """A connection to a seedbox."""

    host_key: Optional[str]

    async def list(self, folder: str) -> List[RemoteFile]: ...

    async def fetch(
        self, remote: str, local: Path, offset: int, on_bytes: Callable[[int], float]
    ) -> None:
        """Append `remote` from `offset` to `local`. on_bytes(count) is
        called after each chunk, from any thread; it returns the seconds to
        wait (the maximum rate) and may raise SeedboxError to stop."""
        ...

    async def close(self) -> None: ...


def seen_files(db: Database, seedbox: str) -> Dict[str, Tuple[int, int, int]]:
    """path → (size, mtime, fetched) as at the last pass, with the fetched
    files gone since."""
    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT path, size, mtime, fetched FROM seedbox_files WHERE seedbox = ?",
            (seedbox,),
        ).fetchall()
    return {row["path"]: (row["size"], row["mtime"], row["fetched"]) for row in rows}


def already_fetched(
    files: List[RemoteFile], seen: Dict[str, Tuple[int, int, int]]
) -> Dict[str, str]:
    """The files listed that were fetched before, or left there by the user,
    whatever their date.

    A file fetched whose path is gone from the list moved: the file of the
    same name and size found elsewhere is that one, once. While the first is
    still there, the other is a copy, and is to fetch.

    Args:
        files: The files on the seedbox now.
        seen: path → (size, mtime, fetched), as seen_files() gives them.

    Returns:
        path → the path it was fetched under (the same one, unless it moved).
    """
    listed = {file.path for file in files}
    gone: Dict[Tuple[str, int], List[str]] = {}
    for path, (size, _mtime, fetched) in seen.items():
        if fetched and path not in listed:
            gone.setdefault((PurePosixPath(path).name, size), []).append(path)
    found: Dict[str, str] = {}
    for file in files:
        before = seen.get(file.path)
        if before is not None and before[2] and before[0] == file.size:
            found[file.path] = file.path
            continue
        paths = gone.get((PurePosixPath(file.path).name, file.size))
        if paths:
            found[file.path] = paths.pop()
    return found


def settle_leaving(
    files: List[RemoteFile], seen: Dict[str, Tuple[int, int, int]]
) -> Dict[str, Tuple[int, int, int]]:
    """`seen` with each LEAVING file LEFT, or to fetch if it still moved."""
    now = {file.path: (file.size, file.mtime) for file in files}
    settled = dict(seen)
    for path, (size, mtime, state) in seen.items():
        if state == LEAVING:
            same = now.get(path, (size, mtime)) == (size, mtime)
            settled[path] = (size, mtime, LEFT if same else TO_FETCH)
    return settled


@dataclass
class Place:
    """The place last listed, and whether the user said what to fetch of what
    was there first."""

    host: str
    folder: str
    answered: bool

    @classmethod
    def of(cls, box: "Seedbox", answered: bool = False) -> "Place":
        return cls(box.host, box.remote_folder.rstrip("/") or "/", answered)

    def same(self, box: "Seedbox") -> bool:
        other = Place.of(box)
        return (self.host, self.folder) == (other.host, other.folder)


def read_place(db: Database, seedbox: str) -> Optional[Place]:
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT value FROM options WHERE key = ?", (f"seedbox_place:{seedbox}",)
        ).fetchone()
    return Place(**json.loads(row["value"])) if row else None


def write_place(db: Database, seedbox: str, place: Place) -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
            (f"seedbox_place:{seedbox}", json.dumps(asdict(place))),
        )


def is_asking(db: Database, box: "Seedbox") -> bool:
    """Whether this place was listed and waits for the user's choice."""
    place = read_place(db, box.id)
    return place is not None and place.same(box) and not place.answered


def items_to_choose(db: Database, box: "Seedbox") -> List[Dict[str, Any]]:
    """What the user can choose to fetch, the most recent first: all that was
    never fetched while the place asks, then what they left. Nothing while a
    new place is not listed yet: the files known are those of the old one.

    Returns:
        [{"name" (the top folder, or the file), "files", "size"}].
    """
    place = read_place(db, box.id)
    if place is None or not place.same(box):
        return []
    states = (LEFT, LEAVING) if place.answered else (TO_FETCH, LEFT, LEAVING)
    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT path, size, mtime, fetched FROM seedbox_files"
            " WHERE seedbox = ? AND gone IS NULL",
            (box.id,),
        ).fetchall()
    items: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        if row["fetched"] not in states:
            continue
        name = PurePosixPath(row["path"]).parts[0]
        item = items.setdefault(name, {"name": name, "files": 0, "size": 0, "at": 0})
        item["files"] += 1
        item["size"] += row["size"]
        item["at"] = max(item["at"], row["mtime"])
    ordered = sorted(items.values(), key=lambda item: (-item["at"], item["name"]))
    return [{k: item[k] for k in ("name", "files", "size")} for item in ordered]


def choose(db: Database, box: "Seedbox", fetch: List[str], leave: List[str]) -> None:
    """Keep the choice of the user, by item: `fetch` is to fetch, `leave`
    stays on the seedbox. An item in neither is as it was: one that arrived
    after the list was shown is fetched. Ignored when the place changed since:
    the new one must be listed, and ask, first."""
    place = read_place(db, box.id)
    if place is None or not place.same(box):
        return
    fetching, leaving = set(fetch), set(leave) - set(fetch)
    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT path, fetched FROM seedbox_files WHERE seedbox = ?", (box.id,)
        ).fetchall()
        for row in rows:
            name = PurePosixPath(row["path"]).parts[0]
            state = row["fetched"]
            if name in fetching and state in (LEFT, LEAVING):
                state = TO_FETCH
            elif name in leaving and state == TO_FETCH:
                state = LEAVING
            else:
                continue
            conn.execute(
                "UPDATE seedbox_files SET fetched = ? WHERE seedbox = ? AND path = ?",
                (state, box.id, row["path"]),
            )
        write_place(db, box.id, Place.of(box, answered=True))


def _skipped(name: str) -> bool:
    return name.startswith(".") or name.lower().endswith(_PARTIAL)


# --------------------------------------------------------------------- SFTP


class SftpClient:
    """A seedbox in SFTP, with asyncssh."""

    def __init__(self, connection: Any, sftp: Any, host_key: Optional[str]) -> None:
        self._connection = connection
        self._sftp = sftp
        self.host_key = host_key

    @classmethod
    async def open(cls, box: Seedbox) -> "SftpClient":
        import asyncssh

        options: Dict[str, Any] = {
            "host": box.host,
            "port": box.real_port,
            "username": box.username or None,
            # The key is checked by the Fetcher: trusted the first time.
            "known_hosts": None,
            "connect_timeout": TIMEOUT,
        }
        if box.key:
            try:
                options["client_keys"] = [asyncssh.import_private_key(box.key)]
            except (asyncssh.KeyImportError, ValueError) as exc:
                raise SeedboxError("refused", f"bad key: {exc}") from exc
            options["password"] = None
        else:
            options["password"] = box.password or None
            options["client_keys"] = None
        try:
            connection = cast(Any, await asyncssh.connect(**options))
        except asyncssh.PermissionDenied as exc:
            raise SeedboxError("refused", str(exc)) from exc
        except (OSError, asyncssh.Error, asyncio.TimeoutError) as exc:
            raise SeedboxError("unreachable", str(exc)) from exc
        server_key = connection.get_server_host_key()
        fingerprint = server_key.get_fingerprint() if server_key else None
        try:
            sftp = await connection.start_sftp_client()
        except (OSError, asyncssh.Error) as exc:
            connection.close()
            raise SeedboxError("unreachable", str(exc)) from exc
        return cls(connection, sftp, fingerprint)

    async def list(self, folder: str) -> List[RemoteFile]:
        import asyncssh

        found: List[RemoteFile] = []

        async def walk(path: str, relative: str) -> None:
            for entry in await self._sftp.readdir(path):
                name = entry.filename
                if name in (".", "..") or _skipped(name):
                    continue
                attrs = entry.attrs
                inner = posixpath.join(relative, name) if relative else name
                if attrs.type == asyncssh.FILEXFER_TYPE_DIRECTORY:
                    await walk(posixpath.join(path, name), inner)
                elif attrs.type == asyncssh.FILEXFER_TYPE_REGULAR:
                    found.append(RemoteFile(inner, attrs.size or 0, attrs.mtime or 0))

        try:
            await walk(folder, "")
        except asyncssh.SFTPNoSuchFile as exc:
            raise SeedboxError("no_folder", folder) from exc
        except (OSError, asyncssh.Error) as exc:
            raise SeedboxError("unreachable", str(exc)) from exc
        return found

    async def fetch(
        self, remote: str, local: Path, offset: int, on_bytes: Callable[[int], float]
    ) -> None:
        import asyncssh

        try:
            out = open(local, "ab")
        except OSError as exc:
            raise SeedboxError("arrival", str(exc)) from exc
        with out:
            try:
                async with self._sftp.open(remote, "rb") as source:
                    await source.seek(offset)
                    while True:
                        data = await source.read(CHUNK)
                        if not data:
                            return
                        # Asked first: a stop drops this chunk, the .part
                        # keeps only whole ones.
                        wait = on_bytes(len(data))
                        out.write(data)
                        await asyncio.sleep(wait)
            except (OSError, asyncssh.Error) as exc:
                raise SeedboxError("cut", str(exc)) from exc

    async def close(self) -> None:
        self._sftp.exit()
        self._connection.close()
        await self._connection.wait_closed()


# ----------------------------------------------------------------- FTP(S)


class _Ftp(ftplib.FTP):
    """An FTP connection that recognizes an SFTP server at its greeting.

    An SFTP server says "SSH-2.0-…" first. ftplib takes the dash for an
    answer in several lines and waits for the rest until the timeout.
    """

    def getline(self) -> str:
        line = super().getline()
        if line.startswith("SSH-"):
            raise SeedboxError("sftp_port", line)
        return line


class _Ftps(_Ftp, ftplib.FTP_TLS):
    """The same in FTPS: the greeting comes before the encryption."""


class FtpClient:
    """A seedbox in FTP or FTPS, with ftplib in a thread."""

    host_key: Optional[str] = None

    def __init__(self, ftp: ftplib.FTP) -> None:
        self._ftp = ftp
        self._lock = asyncio.Lock()

    @classmethod
    async def open(
        cls, box: Seedbox, context: Optional[ssl.SSLContext] = None
    ) -> "FtpClient":
        def connect() -> ftplib.FTP:
            ftp: ftplib.FTP
            if box.protocol == "ftps":
                ftp = _Ftps(
                    context=context or ssl.create_default_context(), timeout=TIMEOUT
                )
            else:
                ftp = _Ftp(timeout=TIMEOUT)
            try:
                ftp.connect(box.host, box.real_port)
            except SeedboxError:
                ftp.close()
                raise
            except ssl.SSLCertVerificationError as exc:
                raise SeedboxError("certificate", str(exc)) from exc
            except (OSError, EOFError, ftplib.Error) as exc:
                # Nothing there, or a server that does not speak FTP.
                raise SeedboxError("unreachable", str(exc)) from exc
            try:
                ftp.login(box.username or "anonymous", box.password)
            except ssl.SSLCertVerificationError as exc:
                ftp.close()
                raise SeedboxError("certificate", str(exc)) from exc
            except ftplib.error_perm as exc:
                ftp.close()
                raise SeedboxError("refused", str(exc)) from exc
            except (OSError, EOFError, ftplib.Error) as exc:
                ftp.close()
                raise SeedboxError("unreachable", str(exc)) from exc
            if isinstance(ftp, ftplib.FTP_TLS):
                ftp.prot_p()
            return ftp

        return cls(await asyncio.to_thread(connect))

    async def list(self, folder: str) -> List[RemoteFile]:
        def walk() -> List[RemoteFile]:
            found: List[RemoteFile] = []

            def visit(path: str, relative: str) -> None:
                for name, facts in self._ftp.mlsd(path, ["type", "size", "modify"]):
                    if name in (".", "..") or _skipped(name):
                        continue
                    inner = posixpath.join(relative, name) if relative else name
                    kind = facts.get("type", "")
                    if kind == "dir":
                        visit(posixpath.join(path, name), inner)
                    elif kind == "file":
                        modify = facts.get("modify", "0")
                        found.append(
                            RemoteFile(
                                inner, int(facts.get("size", 0)), int(modify[:14] or 0)
                            )
                        )

            try:
                visit(folder, "")
            except ftplib.error_perm as exc:
                raise SeedboxError("no_folder", f"{folder}: {exc}") from exc
            except (OSError, EOFError, ftplib.Error) as exc:
                raise SeedboxError("unreachable", str(exc)) from exc
            return found

        async with self._lock:
            return await asyncio.to_thread(walk)

    async def fetch(
        self, remote: str, local: Path, offset: int, on_bytes: Callable[[int], float]
    ) -> None:
        def download() -> None:
            try:
                out = open(local, "ab")
            except OSError as exc:
                raise SeedboxError("arrival", str(exc)) from exc
            with out:

                def write(data: bytes) -> None:
                    # Asked first: a stop drops this chunk.
                    wait = on_bytes(len(data))
                    out.write(data)
                    # In this thread: sleeping keeps the rate.
                    if wait:
                        time.sleep(wait)

                try:
                    self._ftp.retrbinary(
                        f"RETR {remote}", write, blocksize=CHUNK, rest=offset or None
                    )
                except (OSError, EOFError, ftplib.Error) as exc:
                    raise SeedboxError("cut", str(exc)) from exc

        async with self._lock:
            await asyncio.to_thread(download)

    async def close(self) -> None:
        def quit_() -> None:
            try:
                self._ftp.quit()
            except (OSError, EOFError, ftplib.Error):
                self._ftp.close()

        await asyncio.to_thread(quit_)


async def open_client(box: Seedbox, context: Optional[ssl.SSLContext] = None) -> Client:
    """A connection to the seedbox, by its protocol."""
    if box.protocol == "sftp":
        return await SftpClient.open(box)
    if box.protocol in ("ftp", "ftps"):
        return await FtpClient.open(box, context)
    raise SeedboxError("unreachable", f"unknown protocol {box.protocol}")


# ------------------------------------------------------------------ Passes


class Throttle:
    """Keep a transfer under `rate_mb` MB/s by sleeping as it goes."""

    def __init__(self, rate_mb: Optional[float]) -> None:
        self._rate = (rate_mb or 0) * 1_000_000
        self._start = time.monotonic()
        self._bytes = 0

    def delay(self, count: int) -> float:
        """Seconds to wait after `count` more bytes."""
        if self._rate <= 0:
            return 0.0
        self._bytes += count
        ahead = self._bytes / self._rate - (time.monotonic() - self._start)
        return max(0.0, ahead)


@dataclass
class Transfer:
    """A file being fetched, for the screens."""

    path: str
    size: int
    done: int = 0
    started: float = field(default_factory=time.monotonic)
    # Bytes at the start: a resumed file counts from there.
    resumed_from: int = 0

    @property
    def speed(self) -> float:
        """Bytes a second since it started."""
        elapsed = time.monotonic() - self.started
        return (self.done - self.resumed_from) / elapsed if elapsed > 0 else 0.0


@dataclass
class PassReport:
    """What a pass did."""

    fetched: List[str] = field(default_factory=list)
    # Files the seedbox is still writing, or seen for the first time.
    waiting: List[str] = field(default_factory=list)
    # Those of `waiting` whose item only has files seen for the first time:
    # nothing shows they still move, the next pass checks their size.
    checking: List[str] = field(default_factory=list)
    # The user is asked what to fetch first: nothing was fetched.
    asking: bool = False
    # (path, bytes left, bytes free) of the files without room.
    no_room: List[Tuple[str, int, int]] = field(default_factory=list)
    # Why the pass stopped, if it did (SeedboxError.code).
    error: Optional[str] = None
    detail: str = ""
    # Files on the seedbox, and those not fetched yet.
    remote_count: int = 0
    to_fetch: int = 0
    to_fetch_bytes: int = 0
    fetched_bytes: int = 0
    # The listing of the remote folder (the Test key).
    files: List[RemoteFile] = field(default_factory=list)


def _utc() -> datetime:
    return datetime.now(timezone.utc)


def _now() -> str:
    return _utc().isoformat(timespec="seconds")


class Fetcher:
    """Fetch what is finished on a seedbox, one pass at a time."""

    def __init__(
        self,
        db: Database,
        box: Seedbox,
        margin_bytes: int = 0,
        connect: Callable[[Seedbox], Any] = open_client,
    ) -> None:
        """Args:
        db: The database of the server: what was seen and fetched.
        box: The seedbox.
        margin_bytes: The room kept free on the disk of the arrival.
        connect: Opens a client (tests give their own TLS context).
        """
        self._db = db
        self.box = box
        self._margin = margin_bytes
        self._connect = connect
        self._stopping = False
        # The transfer running, for the screens.
        self.current: Optional[Transfer] = None
        # The item being fetched, between its files too (current is None
        # there), so the screens never show it as still on the seedbox.
        self.item: Optional[str] = None
        # Called with the files of each item once it is in the arrival.
        self.on_arrived: Optional[Callable[[List[str]], None]] = None

    def stop(self) -> None:
        """Stop at the next chunk: the .part stays, the next pass resumes."""
        self._stopping = True

    # ----------------------------------------------------------- the table

    def _seen(self) -> Dict[str, Tuple[int, int, int]]:
        return seen_files(self._db, self.box.id)

    def _remember(
        self,
        files: List[RemoteFile],
        seen: Dict[str, Tuple[int, int, int]],
        known: Dict[str, str],
    ) -> None:
        """Keep the sizes of this pass. The files of `known` (see
        already_fetched) stay fetched or left, the others are to fetch."""
        with self._db.transaction() as conn:
            for path, old in known.items():
                if path == old:
                    continue
                # Moved there: its row follows, with the date it was fetched.
                conn.execute(
                    "DELETE FROM seedbox_files WHERE seedbox = ? AND path = ?",
                    (self.box.id, path),
                )
                conn.execute(
                    "UPDATE seedbox_files SET path = ? WHERE seedbox = ? AND path = ?",
                    (path, self.box.id, old),
                )
            for file in files:
                old_path = known.get(file.path)
                fetched = seen[old_path][2] if old_path is not None else TO_FETCH
                conn.execute(
                    "INSERT INTO seedbox_files (seedbox, path, size, mtime, fetched, date)"
                    " VALUES (?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT (seedbox, path) DO UPDATE SET size = excluded.size,"
                    " mtime = excluded.mtime, fetched = excluded.fetched,"
                    " gone = NULL",
                    (self.box.id, file.path, file.size, file.mtime, fetched, _now()),
                )
            # A fetched file gone from the list is kept a while: it may come
            # back (a disk not mounted, a slow move). The others are not.
            for path in set(seen) - {file.path for file in files}:
                conn.execute(
                    "UPDATE seedbox_files SET gone = coalesce(gone, ?)"
                    " WHERE seedbox = ? AND path = ?",
                    (_now(), self.box.id, path),
                )
            limit = _utc() - timedelta(days=REMEMBER_DAYS)
            conn.execute(
                "DELETE FROM seedbox_files WHERE seedbox = ? AND gone IS NOT NULL"
                " AND (fetched = 0 OR gone < ?)",
                (self.box.id, limit.isoformat(timespec="seconds")),
            )

    def _mark_fetched(self, file: RemoteFile) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE seedbox_files SET fetched = 1, date = ?"
                " WHERE seedbox = ? AND path = ?",
                (_now(), self.box.id, file.path),
            )

    def _host_key(self) -> Optional[str]:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT value FROM options WHERE key = ?",
                (f"seedbox_host_key:{self.box.id}",),
            ).fetchone()
        # JSON, like every value of the options table.
        return json.loads(row["value"]) if row else None

    def _keep_host_key(self, fingerprint: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO options (key, value) VALUES (?, ?)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (f"seedbox_host_key:{self.box.id}", json.dumps(fingerprint)),
            )

    def forget_host_key(self) -> None:
        """Trust the next key of the seedbox (the user changed its host)."""
        with self._db.transaction() as conn:
            conn.execute(
                "DELETE FROM options WHERE key = ?",
                (f"seedbox_host_key:{self.box.id}",),
            )

    # -------------------------------------------------------------- a pass

    async def _open(self) -> Client:
        client = await self._connect(self.box)
        if client.host_key:
            known = self._host_key()
            if known is None:
                self._keep_host_key(client.host_key)
            elif known != client.host_key:
                await client.close()
                raise SeedboxError("host_key_changed", client.host_key)
        return client

    @staticmethod
    def _parts(file: RemoteFile) -> List[str]:
        return [p for p in PurePosixPath(file.path).parts if p not in ("..", "/")]

    def _target(self, file: RemoteFile) -> Path:
        """Where the file ends, in the arrival."""
        return self.box.arrival.joinpath(*self._parts(file))

    def _staged(self, file: RemoteFile) -> Path:
        """Where the file is fetched, until its item is complete."""
        return self.box.arrival.joinpath(STAGING, *self._parts(file))

    @staticmethod
    def _item(file: RemoteFile) -> str:
        """The item of a file: its top folder, or itself at the top."""
        return PurePosixPath(file.path).parts[0]

    def _free(self) -> int:
        try:
            return shutil.disk_usage(self.box.arrival).free - self._margin
        except OSError:
            return 0

    async def run_pass(
        self, on_progress: Optional[Callable[[Optional[Transfer]], None]] = None
    ) -> PassReport:
        """List the seedbox and fetch the items that are finished.

        Args:
            on_progress: Called with the transfer running as it goes, then
                with None at the end of each file; from a worker thread in
                FTP.
        """
        report = PassReport()
        self._stopping = False
        try:
            self.box.arrival.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            report.error, report.detail = "arrival", str(exc)
            return report
        try:
            client = await self._open()
        except SeedboxError as exc:
            report.error, report.detail = exc.code, exc.detail
            return report
        try:
            files = await client.list(self.box.remote_folder)
            # No await from here to _remember(): a choice made meanwhile
            # (choose(), on the same loop) would be lost.
            seen = settle_leaving(files, self._seen())
            known = already_fetched(files, seen)
            self._remember(files, seen, known)
            report.asking = self._asks(files)
            report.remote_count = len(files)
            items: Dict[str, List[RemoteFile]] = {}
            moving: set = set()
            # Items with a file whose size or date changed since the pass
            # before: they truly still move.
            changed: set = set()
            for file in files:
                if file.path in known:
                    continue
                before = seen.get(file.path)
                stable = before is not None and (before[0], before[1]) == (
                    file.size,
                    file.mtime,
                )
                report.to_fetch += 1
                report.to_fetch_bytes += file.size
                items.setdefault(self._item(file), []).append(file)
                if not stable:
                    moving.add(self._item(file))
                    if before is not None:
                        changed.add(self._item(file))
            for name, item in items.items():
                if report.asking:
                    break
                if name in moving:
                    # One of its files still moves, or is new: the whole
                    # item waits.
                    report.waiting.extend(f.path for f in item)
                    if name not in changed:
                        report.checking.extend(f.path for f in item)
                    continue
                if self._stopping:
                    break
                await self._fetch_item(client, item, report, on_progress)
        except SeedboxError as exc:
            report.error, report.detail = exc.code, exc.detail
        finally:
            self.current = None
            try:
                await client.close()
            except Exception as exc:  # noqa: BLE001 - closing a dropped link
                logger.debug("Seedbox close failed: %s", exc)
        return report

    def _asks(self, files: List[RemoteFile]) -> bool:
        """Whether the user must first say what to fetch of what is there: the
        first time this place is listed, if it has files never fetched. Once
        asked, only an answer ends it: an empty list may be a disk away."""
        place = read_place(self._db, self.box.id)
        if place is not None and place.same(self.box):
            return not place.answered
        rows = self._seen()
        asks = any(rows[file.path][2] != FETCHED for file in files)
        write_place(self._db, self.box.id, Place.of(self.box, answered=not asks))
        return asks

    async def _fetch_item(
        self,
        client: Client,
        item: List[RemoteFile],
        report: PassReport,
        on_progress: Optional[Callable[[Optional[Transfer]], None]],
    ) -> None:
        """Fetch the files of an item, then move them out together."""
        self.item = self._item(item[0])
        try:
            await self._fetch_files(client, item, report, on_progress)
        finally:
            self.item = None

    async def _fetch_files(
        self,
        client: Client,
        item: List[RemoteFile],
        report: PassReport,
        on_progress: Optional[Callable[[Optional[Transfer]], None]],
    ) -> None:
        for file in item:
            if self._stopping:
                return
            if not await self._fetch(client, file, report, on_progress):
                return  # no room: the item waits, its files stay staged
        arrived: List[str] = []
        for file in item:
            staged, target = self._staged(file), self._target(file)
            if not staged.exists():
                arrived.append(str(target))
                continue  # already in the arrival (see _fetch)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    target = _free_name(target)
                os.replace(staged, target)
            except OSError as exc:
                raise SeedboxError("arrival", str(exc)) from exc
            self._mark_fetched(file)
            arrived.append(str(target))
            report.fetched.append(file.path)
            report.fetched_bytes += file.size
        if self.on_arrived is not None:
            self.on_arrived(arrived)
        _prune(self.box.arrival / STAGING)

    async def _fetch(
        self,
        client: Client,
        file: RemoteFile,
        report: PassReport,
        on_progress: Optional[Callable[[Optional[Transfer]], None]],
    ) -> bool:
        """Fetch one file into the staging folder.

        Returns:
            False when the disk has no room for it.
        """
        target, staged = self._target(file), self._staged(file)
        if (
            not staged.exists()
            and target.exists()
            and target.stat().st_size == file.size
        ):
            # Moved before the database knew it (a crash after the move).
            self._mark_fetched(file)
            report.fetched.append(file.path)
            return True
        if staged.exists() and staged.stat().st_size == file.size:
            return True  # complete, its item waited
        part = staged.with_name(staged.name + PART)
        try:
            part.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise SeedboxError("arrival", str(exc)) from exc
        offset = part.stat().st_size if part.exists() else 0
        if offset > file.size:
            part.unlink()
            offset = 0
        left = file.size - offset
        free = self._free()
        if left > free:
            report.no_room.append((file.path, left, max(free, 0)))
            return False
        transfer = Transfer(file.path, file.size, done=offset, resumed_from=offset)
        self.current = transfer
        throttle = Throttle(self.box.rate_mb)
        remote = posixpath.join(self.box.remote_folder, file.path)

        def on_bytes(count: int) -> float:
            if self._stopping:
                raise SeedboxError("cut", "stopped")
            transfer.done += count
            if on_progress is not None:
                on_progress(transfer)
            return min(throttle.delay(count), 1.0)

        try:
            await client.fetch(remote, part, offset, on_bytes)
        finally:
            self.current = None
            if on_progress is not None:
                on_progress(None)
        if part.stat().st_size != file.size:
            raise SeedboxError(
                "cut", f"{file.path}: {part.stat().st_size} of {file.size}"
            )
        part.rename(staged)
        return True


def _prune(folder: Path) -> None:
    """Remove the empty folders left in the staging folder."""
    if not folder.is_dir():
        return
    for root, dirs, _files in os.walk(folder, topdown=False):
        for name in dirs:
            with contextlib.suppress(OSError):
                os.rmdir(os.path.join(root, name))
    with contextlib.suppress(OSError):
        folder.rmdir()


def _free_name(path: Path) -> Path:
    """`name (2).ext` beside a file already there."""
    for number in range(2, 1000):
        other = path.with_name(f"{path.stem} ({number}){path.suffix}")
        if not other.exists():
            return other
    return path.with_name(f"{path.stem} ({int(time.time())}){path.suffix}")


async def check_connection(
    box: Seedbox,
    known_key: Optional[str] = None,
    connect: Callable[[Seedbox], Any] = open_client,
) -> PassReport:
    """Connect and list the remote folder, without fetching (the Test key)."""
    report = PassReport()
    try:
        client = await connect(box)
    except SeedboxError as exc:
        report.error, report.detail = exc.code, exc.detail
        return report
    try:
        if known_key and client.host_key and client.host_key != known_key:
            raise SeedboxError("host_key_changed", client.host_key)
        files = await client.list(box.remote_folder)
        report.remote_count = len(files)
        report.files = files
    except SeedboxError as exc:
        report.error, report.detail = exc.code, exc.detail
    finally:
        try:
            await client.close()
        except Exception:  # noqa: BLE001
            pass
    return report


# ------------------------------------------------------------------ Runner

# Seconds between two looks at the clock: a change of the minutes applies
# within this time.
TICK = 30

# Seconds between two progress events of a transfer.
PROGRESS_EVERY = 1.0


class SeedboxRunner:
    """Fetch from the seedbox every few minutes, beside the jobs of the server.

    It never holds the slot of the analyses and renames: the files it fetches
    land in the arrival, a source, where the automatic sorting, when it is
    on, takes each item as soon as it is whole (or the next analysis by hand). The events "seedbox" carry
    its status, and the progress of a transfer once a second.
    """

    def __init__(
        self,
        db: Database,
        settings: Any,
        events: Any,
        clock: Callable[[], float] = time.monotonic,
        connect: Callable[[Seedbox], Any] = open_client,
    ) -> None:
        self._db = db
        self._settings = settings
        self._events = events
        self._clock = clock
        self.connect = connect
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._task: Optional[asyncio.Task] = None
        self._fetcher: Optional[Fetcher] = None
        self._last_pass: Optional[float] = None
        self._last: Optional[Dict[str, Any]] = None
        self._next_date: Optional[str] = None
        self._sent = 0.0
        self.running = False
        # Called after each pass with the host and the last report (the
        # notifications of the seedbox, server/notify.py).
        self.on_pass: Optional[Callable[[str, Dict[str, Any]], None]] = None
        # Called with the files of each item that arrived (the automatic
        # sorting, server/watcher.py).
        self.on_arrived: Optional[Callable[[List[str]], None]] = None

    async def run(self) -> None:
        """Pass forever, every `minutes` of the seedbox (the task of the
        server)."""
        self._loop = asyncio.get_running_loop()
        while True:
            try:
                if self._due():
                    await self.run_pass()
            except Exception as exc:  # noqa: BLE001 - the task must go on
                logger.exception("Seedbox pass failed", exc_info=exc)
            await asyncio.sleep(TICK)

    def _due(self) -> bool:
        if self._settings.seedbox_box() is None:
            self._last_pass = None
            return False
        minutes = self._settings.seedbox()["minutes"]
        return (
            self._last_pass is None or self._clock() - self._last_pass >= minutes * 60
        )

    def _margin(self) -> int:
        return int(self._settings.value("free_space_margin_gb") * 1_000_000_000)

    async def run_pass(self) -> Optional[PassReport]:
        """One pass now, unless one runs or the seedbox is off."""
        box = self._settings.seedbox_box()
        if box is None or self.running:
            return None
        self._loop = asyncio.get_running_loop()
        self.running = True
        self._last_pass = self._clock()
        self._fetcher = Fetcher(self._db, box, self._margin(), self.connect)
        self._fetcher.on_arrived = self.on_arrived
        self._publish()
        try:
            report = await self._fetcher.run_pass(self._on_progress)
        finally:
            self.running = False
        self._last = {
            "date": _now(),
            "error": report.error,
            "detail": report.detail,
            "fetched": report.fetched,
            "waiting": report.waiting,
            "checking": report.checking,
            "no_room": [
                {"path": path, "left": left, "free": free}
                for path, left, free in report.no_room
            ],
            "remote_count": report.remote_count,
            "to_fetch": report.to_fetch - len(report.fetched),
            "to_fetch_bytes": report.to_fetch_bytes - report.fetched_bytes,
        }
        minutes = self._settings.seedbox()["minutes"]
        self._next_date = (
            datetime.now(timezone.utc) + timedelta(minutes=minutes)
        ).isoformat(timespec="seconds")
        self._fetcher = None
        now = self._settings.seedbox_box()
        if now is not None and not Place.of(box).same(now):
            # The place changed during the pass: list the new one at once.
            self._last_pass = None
        if report.fetched:
            logger.info("Seedbox: %d files fetched", len(report.fetched))
        if report.error:
            logger.warning("Seedbox: %s %s", report.error, report.detail)
        if self.on_pass is not None:
            self.on_pass(box.host, self._last)
        self._publish()
        return report

    def choose(self, fetch: List[str], leave: List[str]) -> bool:
        """Keep what the user chose to fetch and to leave, then pass. Called
        on the loop of the server, never from a thread (see run_pass).

        Returns:
            False when the seedbox is off.
        """
        box = self._settings.seedbox_box()
        if box is None:
            return False
        choose(self._db, box, fetch, leave)
        # A pass runs: the next one comes right after it.
        self._last_pass = None
        self._publish()
        if not self.running:
            self.start_pass()
        return True

    def items(self) -> List[Dict[str, Any]]:
        """What the user can choose to fetch (see items_to_choose)."""
        box = self._settings.seedbox_box()
        return items_to_choose(self._db, box) if box is not None else []

    def _to_choose(self) -> Optional[Dict[str, Any]]:
        """What waits for a choice, for the screens; None without any."""
        box = self._settings.seedbox_box()
        items = self.items()
        if box is None or not items:
            return None
        try:
            free: Optional[int] = max(
                shutil.disk_usage(box.arrival).free - self._margin(), 0
            )
        except OSError:
            free = None
        return {
            "asking": is_asking(self._db, box),
            "items": len(items),
            "files": sum(item["files"] for item in items),
            "size": sum(item["size"] for item in items),
            "free": free,
        }

    def start_pass(self) -> None:
        """A pass now, in the background (the Pass now key)."""
        self._task = asyncio.get_running_loop().create_task(self.run_pass())

    async def stop(self) -> None:
        """Stop the transfer running (the server stops); its .part stays."""
        if self._fetcher is not None:
            self._fetcher.stop()
        if self._task is not None and not self._task.done():
            try:
                await asyncio.wait_for(self._task, 5)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._task.cancel()

    async def wait(self) -> None:
        """Wait for the pass started by start_pass (for the tests)."""
        if self._task is not None:
            await self._task

    def forget_host_key(self) -> None:
        """Trust the next key of the seedbox."""
        with self._db.transaction() as conn:
            conn.execute(
                "DELETE FROM options WHERE substr(key, 1, 17) = 'seedbox_host_key:'"
            )

    def _on_progress(self, transfer: Optional[Transfer]) -> None:
        # From the loop in SFTP, from a worker thread in FTP.
        now = time.monotonic()
        if transfer is not None and now - self._sent < PROGRESS_EVERY:
            return
        self._sent = now
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._publish)

    def _publish(self) -> None:
        self._events.publish({"type": "seedbox", **self.status()})

    def _today(self) -> Tuple[int, int]:
        """The files fetched today (UTC) and their bytes."""
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT count(*) AS n, coalesce(sum(size), 0) AS bytes"
                " FROM seedbox_files WHERE fetched = 1 AND date >= ?",
                (start.isoformat(timespec="seconds"),),
            ).fetchone()
        return row["n"], row["bytes"]

    def status(self) -> Dict[str, Any]:
        """What the Analysis page shows of the seedbox."""
        settings = self._settings.seedbox()
        fetcher = self._fetcher
        transfer = fetcher.current if fetcher is not None else None
        count, size = self._today()
        return {
            "enabled": settings["enabled"],
            "host": settings["host"],
            "protocol": settings["protocol"],
            "running": self.running,
            "transfer": None
            if transfer is None
            else {
                "path": transfer.path,
                "size": transfer.size,
                "done": transfer.done,
                "speed": round(transfer.speed),
                "resumed_from": transfer.resumed_from,
            },
            "fetching": fetcher.item if fetcher is not None else None,
            "to_choose": self._to_choose(),
            "last": self._last,
            "next": self._next_date,
            "today": {"files": count, "bytes": size},
        }
