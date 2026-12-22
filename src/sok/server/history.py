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
"""The rename history of S.O.K Server, in the database, and the files
already processed.

The history of the desktop app (sok.core.history) records the renames and
undoes them; only where it keeps them changes: the history table of sok.db
instead of history.json. Each operation is one row, newest first
(position 0), with the media type of its tab.

An operation made by the automatic sorting is told apart by its rename: the
renames table keeps whether it was automatic, and the result names the
operation.

A file renamed is also "processed": with a hard link or a copy it stays in
the downloads, and the next analyses leave it out while it keeps its path,
size and date. The processed table is not limited to the 100 operations of
the history. It is written in the same transaction as the history: a
rename adds its files, an undo removes them.
"""

import json
import logging
import os
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Set

from sok.core.history import (
    COPY,
    MAX_OPERATIONS,
    MISSING,
    SUBTITLE_KIND,
    HistoryStore,
    Move,
    Operation,
    UndoReport,
    back_path,
    file_digest,
)
from sok.file_operations.embed_subtitles import EmbedError
from sok.file_operations.subtitles import SUBTITLE_EXTENSIONS
from sok.server.db import Database

logger = logging.getLogger(__name__)

# The folder, next to sok.db, of the subtitle files put into their video, by
# operation: undoing puts them back.
KEPT_FOLDER = "kept_subtitles"

# The media type (tab) of the kind of an operation, a ContentType value.
MEDIA_TYPE_OF_KIND = {
    "movie": "movies",
    "tv_series": "tv",
    "episode": "tv",
    "album": "music",
    "track": "music",
    "book": "books",
    "game": "games",
}

# The kind of an operation that sent new copies the user did not keep to
# the S.O.K trash of their source (Renamer.discard): no tab, no rename.
DISCARD_KIND = "discard"


# Move.removal of a track to take out of its video.
WAITING = "waiting"


class UnknownOperation(LookupError):
    """No operation of the history has this id, or no file this index."""


class History(HistoryStore):
    """The operations of the history, newest first, saved in the database."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self._kept = db.path.parent / KEPT_FOLDER
        super().__init__(db.path)

    def _load(self) -> List[Operation]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT operation FROM history ORDER BY position"
            ).fetchall()
        return [Operation.from_dict(json.loads(row["operation"])) for row in rows]

    def _save(self) -> None:
        with self._db.transaction() as conn:
            self._write(conn)
        self._drop_kept()

    def _drop_kept(self) -> None:
        """Delete the subtitle files kept for operations that no longer need
        them: undone, or out of the history."""
        if not self._kept.is_dir():
            return
        needed = {
            op.id
            for op in self._operations
            if any(move.kept and not move.undone for move in op.moves)
        }
        for folder in self._kept.iterdir():
            if folder.name not in needed:
                shutil.rmtree(folder, ignore_errors=True)

    def subtitles_beside(self, operation_id: str, video: str) -> List[str]:
        """The subtitle files an operation put next to a video, those that
        came with it and those downloaded, still there."""
        with self._lock:
            operation = self.get(operation_id)
            return [
                move.target
                for move in (operation.moves if operation else [])
                if move.follows == video
                and not move.undone
                and not move.embedded
                and Path(move.target).suffix.lower() in SUBTITLE_EXTENSIONS
                and os.path.exists(move.target)
            ]

    def put_in_before(self, operation_id: str, video: str) -> Set[str]:
        """The files of subtitles_beside() that a sort put into this very
        video before it was undone: the same bytes, whatever their name."""
        beside = self.subtitles_beside(operation_id, video)
        with self._lock:
            move = self.video(operation_id, video)
            if move is None:
                return set()
            known = {
                subtitle.digest
                for operation in self._operations
                for old in operation.moves
                if old.embedded
                and old.undone
                and not old.follows
                and back_path(old) == move.source
                for subtitle in operation.moves
                if subtitle.follows == old.target and subtitle.digest
            }
        return {file for file in beside if known and file_digest(file) in known}

    @contextmanager
    def embedding(
        self,
        operation_id: str,
        video: str,
        files: Sequence[str],
        uids: Sequence[int] = (),
    ) -> Iterator[None]:
        """Around the moment a video gets these subtitle files inside
        (embed_subtitles): no undo comes in between. Then the files next to
        the video are deleted; a copy of those that came with it is kept.

        Args:
            uids: The UIDs of the new tracks, there at the end: one added by
                hand is taken out by its own.

        Raises:
            EmbedError: The video or one of the files was undone meanwhile,
                or a file cannot be copied.
        """
        with self._lock:
            operation, move = self.get(operation_id), self.video(operation_id, video)
            subtitles = [
                m
                for m in (operation.moves if operation else [])
                if m.follows == video and m.target in files and not m.undone
            ]
            added = operation is not None and operation.kind == SUBTITLE_KIND
            if (
                operation is None
                or (move is None and not added)
                or len(subtitles) != len(files)
            ):
                raise EmbedError(f"{video} was undone meanwhile")
            folder = self._kept / operation.id
            copies: Dict[str, str] = {}
            digests: Dict[str, Optional[str]] = {}
            try:
                for subtitle in subtitles:
                    digests[subtitle.target] = file_digest(subtitle.target)
                    if subtitle.downloaded:
                        continue
                    copy = folder / (uuid.uuid4().hex + Path(subtitle.target).suffix)
                    copies[subtitle.target] = str(copy)
                    try:
                        folder.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(subtitle.target, copy)
                    except OSError as exc:
                        raise EmbedError(
                            f"Cannot keep a copy of {subtitle.target}: {exc}"
                        ) from exc
                yield
            except BaseException:
                for path in copies.values():
                    Path(path).unlink(missing_ok=True)
                raise
            # The video is no longer the file its rename copied.
            for video_move in [move] if move else self._videos(video):
                video_move.embedded = True
            for subtitle in subtitles:
                subtitle.track = uids[0] if added and len(uids) == 1 else None
                subtitle.embedded = True
                subtitle.kept = copies.get(subtitle.target)
                subtitle.digest = digests[subtitle.target]
            self._save()
            for subtitle in subtitles:
                try:
                    os.remove(subtitle.target)
                except OSError as exc:
                    logger.warning("Subtitle left at %s: %s", subtitle.target, exc)

    def _videos(self, path: str) -> List[Move]:
        """The moves that put this video where it is, the latest first: a fix
        of the library may have moved it after its sort."""
        found: List[Move] = []
        for operation in self._operations:
            for move in operation.moves:
                if move.target == path and not move.follows and not move.undone:
                    found.append(move)
                    path = move.source
                    break
        return found

    # ----------------------------------------------------- Added by hand

    def subtitle_added(self, video: str, path: str) -> str:
        """Add a subtitle downloaded by hand, next to its video, as an
        operation of its own; returns its id."""
        operation = Operation(
            id=uuid.uuid4().hex,
            date=datetime.now().isoformat(timespec="seconds"),
            kind=SUBTITLE_KIND,
            moves=[
                Move(
                    path,
                    path,
                    follows=video,
                    mode=COPY,
                    downloaded=True,
                    digest=file_digest(path),
                )
            ],
        )
        self.add(operation)
        return operation.id

    def added(self, operation_id: str) -> Optional[Move]:
        """A subtitle added by hand and still there, else None."""
        with self._lock:
            operation = self.get(operation_id)
            if operation is None or operation.kind != SUBTITLE_KIND:
                return None
            return next((move for move in operation.moves if not move.undone), None)

    def set_removal(self, operation_id: str, state: str) -> None:
        """Note that the track of a subtitle added by hand waits to be taken
        out, or why it could not be."""
        with self._lock:
            move = self.added(operation_id)
            if move is not None:
                move.removal = state
                self._save()

    @contextmanager
    def removing(self, operation_id: str) -> Iterator[None]:
        """Around the moment a video loses the track of a subtitle added by
        hand: it is undone then.

        Raises:
            EmbedError: It was undone meanwhile.
        """
        with self._lock:
            move = self.added(operation_id)
            if move is None:
                raise EmbedError("undone meanwhile")
            yield
            move.undone, move.removal = True, None
            self._save()

    def _write(self, conn: sqlite3.Connection) -> None:
        """Save the operations; the files undone are no longer processed."""
        conn.execute("DELETE FROM history")
        conn.executemany(
            "INSERT INTO history (id, position, date, kind, media_type, operation)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    op.id,
                    position,
                    op.date,
                    op.kind,
                    MEDIA_TYPE_OF_KIND.get(op.kind, ""),
                    json.dumps(asdict(op), ensure_ascii=False),
                )
                for position, op in enumerate(self._operations)
            ],
        )
        conn.executemany(
            "DELETE FROM processed WHERE path = ? AND operation_id = ?",
            [
                (move.source, op.id)
                for op in self._operations
                for move in op.moves
                if move.undone
            ],
        )

    def add(self, operation: Operation) -> None:
        """Add an operation, and its files still at their old place (linked or
        copied) to the files processed."""
        with self._lock:
            self._operations.insert(0, operation)
            del self._operations[MAX_OPERATIONS:]
            with self._db.transaction() as conn:
                self._write(conn)
                conn.executemany(
                    "INSERT OR REPLACE INTO processed"
                    " (path, size, mtime_ns, target, operation_id, date)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    _processed(operation),
                )
            self._drop_kept()

    def covers(self) -> Dict[str, List[str]]:
        """The posters of each operation, as its rename kept them."""
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT result FROM renames WHERE result IS NOT NULL"
            ).fetchall()
        found: Dict[str, List[str]] = {}
        for row in rows:
            result = json.loads(row["result"])
            if result.get("operation"):
                found[result["operation"]] = result.get("covers", [])
        return found

    def automatic(self) -> Set[str]:
        """The ids of the operations made by the automatic sorting."""
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT result FROM renames WHERE auto = 1 AND result IS NOT NULL"
            ).fetchall()
        return {
            operation
            for row in rows
            if (operation := json.loads(row["result"]).get("operation"))
        }

    def undo_checked(self, operation_id: str, index: Any = None) -> UndoReport:
        """undo(), for an operation and a file that exist.

        Raises:
            UnknownOperation: No operation has this id, or no file this index.
        """
        operation = self.get(operation_id)
        if operation is None:
            raise UnknownOperation(operation_id)
        if index is not None and not 0 <= index < len(operation.moves):
            raise UnknownOperation(index)
        with self._lock:
            move = self.added(operation_id)
            if move is not None and move.embedded:
                # Its track is taken out by SubtitleFetcher.remove().
                return UndoReport(skipped=[(move, MISSING)])
            return self.undo(operation_id, index)


def _processed(operation: Operation) -> Iterable[tuple]:
    """The rows of the processed table for the files of an operation.

    The subtitles are left out: the analyses never list them.
    """
    for move in operation.moves:
        if move.follows:
            continue
        try:
            stat = os.stat(move.source)
        except OSError:
            # Moved: nothing left to hide.
            continue
        yield (
            move.source,
            stat.st_size,
            stat.st_mtime_ns,
            move.target,
            operation.id,
            operation.date,
        )


def describe(
    operation: Operation, auto: bool = False, covers: Optional[List[str]] = None
) -> Dict[str, Any]:
    """An operation as the History page shows it.

    Args:
        operation: The operation.
        auto: Made by the automatic sorting.
        covers: The posters its rename kept (up to 3).
    """
    return {
        "id": operation.id,
        "date": operation.date,
        "kind": operation.kind,
        "media_type": MEDIA_TYPE_OF_KIND.get(operation.kind, ""),
        "auto": auto,
        "covers": covers or [],
        "undone": operation.undone,
        "partly_undone": operation.partly_undone,
        # The empty folders a fix of the library check removed, and whether
        # undoing made them again.
        "removed_folders": list(operation.removed_folders),
        "folders_back": operation.folders_back,
        "files": [
            {
                "index": index,
                "source": move.source,
                "target": move.target,
                "mode": move.mode,
                # Converted to MKV on the way.
                "converted": move.converted,
                # The track languages written, and why not, if so.
                "languages": move.languages,
                "languages_error": move.languages_error,
                # The information written (its fields), and why not, if so.
                "metadata": move.metadata,
                "metadata_error": move.metadata_error,
                # The tags written into a music track, or the series into a
                # book or a comic (its fields), and why not, if so; undoing
                # puts the old ones back.
                "tags": move.tags,
                "tags_error": move.tags_error,
                # What the fake FLAC check says of a lossless track.
                "flac": move.flac,
                "undone": move.undone,
                # The day the S.O.K trash was emptied of it: it can no
                # longer be put back.
                "purged": move.purged,
                # The subtitles a video lacked, by language, and whether this
                # file is one of them, downloaded after the rename.
                "subtitles": move.subtitles,
                "downloaded": move.downloaded,
                # Whether this subtitle is inside its video; on a video,
                # whether it got some.
                "embedded": move.embedded,
                # Of a subtitle added by hand, whose track is to leave the
                # video: "waiting", or why it could not (missing, failed).
                "removal": move.removal,
                # The new path of the video a subtitle goes with.
                "follows": move.follows,
            }
            for index, move in enumerate(operation.moves)
        ],
    }


def undo_report(report: UndoReport) -> Dict[str, Any]:
    """What an undo did, for the answer of the request."""
    return {
        # A subtitle downloaded into its video is no file of its own.
        "restored": [
            back_path(move)
            for move in report.restored
            if not (move.embedded and move.downloaded)
        ],
        "skipped": [
            {"source": move.source, "target": move.target, "reason": reason}
            for move, reason in report.skipped
        ],
    }


def processed_files(db: Database) -> List[Dict[str, Any]]:
    """The files processed, newest first: the filter "already processed"."""
    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT * FROM processed ORDER BY date DESC, path"
        ).fetchall()
    return [
        {
            "path": row["path"],
            "target": row["target"],
            "size": row["size"],
            "date": row["date"],
            "operation": row["operation_id"],
        }
        for row in rows
    ]


def forget_processed(db: Database, paths: List[str]) -> int:
    """Analyze these files again: they are no longer processed.

    Returns:
        How many were processed.
    """
    with db.transaction() as conn:
        return conn.executemany(
            "DELETE FROM processed WHERE path = ?", [(p,) for p in paths]
        ).rowcount


def unchanged(path: str, size: int, mtime_ns: int) -> bool:
    """Whether a file still has the size and the date it was processed with."""
    try:
        stat = os.stat(path)
    except OSError:
        return False
    return stat.st_size == size and stat.st_mtime_ns == mtime_ns
