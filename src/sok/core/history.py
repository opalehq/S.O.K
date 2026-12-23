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
"""Rename history: what each rename did, and how to undo it.

A rename runs inside record(): the file operations report each move
(move_file), each folder they create (make_folders) and each poster they
save to the active Journal. At the end, the journal becomes an Operation of
the HistoryStore, saved in history.json next to the settings.

Undoing puts the files back where they were, but never replaces a file: a
file moved or deleted since, or an old place taken by another file, is
skipped. A hard link or a copy is deleted when its source is still there. The .backup kept for a replaced file is put back, the posters the
rename saved are deleted once all their files are back, and the folders it
created are removed when they are empty.
"""

import hashlib
import json
import logging
import os
import shutil
import threading
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Union

logger = logging.getLogger(__name__)

# Operations kept; older ones are dropped.
MAX_OPERATIONS = 100

# How a file reached its new place (Move.mode).
MOVE = "move"
# A hard link: the source stays where it was.
LINK = "link"
COPY = "copy"
FILE_MODES = (MOVE, LINK, COPY)

# Why a file was not put back (UndoReport.skipped).
# The kind of an operation that added a subtitle to a video of the library,
# downloaded by hand (server/added_subtitles.py): its only move, whose source
# is its target, follows the video.
SUBTITLE_KIND = "subtitle"

MISSING = "missing"
OCCUPIED = "occupied"
FAILED = "failed"


@dataclass
class Move:
    """One file of a rename: where it was, where it went."""

    source: str
    target: str
    # The file it replaced, kept as "<target>.backup".
    backup: Optional[str] = None
    undone: bool = False
    # New path of the file it goes with (the video of a subtitle).
    follows: Optional[str] = None
    mode: str = MOVE
    # Converted to MKV on the way (remux.py): the target is a new file.
    converted: bool = False
    # The track languages written into the target (track_languages.py), per
    # kind: {"audio": ["fr"]}; and why they could not be, if so. Undoing
    # keeps them.
    languages: Optional[Dict[str, List[str]]] = None
    languages_error: Optional[str] = None
    # The information written into the target (file_metadata.py): the
    # fields, ["title", "year", "cover"]; and why it could not be, if so.
    # Undoing keeps it.
    metadata: Optional[List[str]] = None
    metadata_error: Optional[str] = None
    # The tags written into a music track (music_tags.py): the fields,
    # ["title", "cover"]; what they were before (None: absent), which
    # undoing puts back; and why they could not be written, if so. For a
    # book or a comic (book_sheets.py): the fields of its sheet, and before
    # {"entry", "sheet"}, the sheet it had.
    tags: Optional[List[str]] = None
    tags_before: Optional[Dict[str, Optional[str]]] = None
    tags_error: Optional[str] = None
    # What the fake FLAC check says of a lossless track (flac_check.kept):
    # {"status": "ok"}, "suspect" with its clue, "unreadable", or "pending"
    # while its sound is not read. None: not checked.
    flac: Optional[Dict[str, Any]] = None
    # The date the S.O.K trash was emptied of the target (library check): it
    # can no longer be put back.
    purged: Optional[str] = None
    # The subtitles a video lacked, by language (server/subtitles.py):
    # "waiting", "downloaded" or "not_found". None: not looked for.
    subtitles: Optional[Dict[str, str]] = None
    # A subtitle downloaded after the rename: it never was at its source.
    downloaded: bool = False
    # Subtitles put into their MKV after the rename (embed_subtitles.py). On
    # the subtitle: it is a track of its video, no longer a file at target.
    # On the video: it was written again, with tracks it did not have.
    embedded: bool = False
    # A copy of the file of an embedded subtitle that came with its video,
    # which undoing puts back at its source.
    kept: Optional[str] = None
    # And the SHA-256 of that file: sorted again after an undo, the same file
    # is known to be in the video already. On one added by hand, from the
    # start: undoing never deletes another file.
    digest: Optional[str] = None
    # Of a subtitle added by hand (SUBTITLE_KIND) and embedded: the UID of its
    # track, which undoing takes out of the video, and where that is:
    # "waiting", or why it could not be (MISSING, FAILED).
    track: Optional[int] = None
    removal: Optional[str] = None
    # Two files renamed by hand exchanged their names: this one stepped aside
    # under this path meanwhile, and does so again when they are undone.
    via: Optional[str] = None


@dataclass
class Artwork:
    """A poster or cover saved by a rename, and the files it belongs to."""

    path: str
    files: List[str]
    removed: bool = False


@dataclass
class Operation:
    """One rename: all the files of one click on "Rename all"."""

    id: str
    date: str
    kind: str
    moves: List[Move] = field(default_factory=list)
    folders: List[str] = field(default_factory=list)
    artwork: List[Artwork] = field(default_factory=list)
    # Empty folders the operation removed (library check): undoing makes
    # them again.
    removed_folders: List[str] = field(default_factory=list)

    # True once the removed folders were made again.
    folders_back: bool = False

    @property
    def undone(self) -> bool:
        """True when every file was put back (and every removed folder made)."""
        return all(move.undone for move in self.moves) and (
            self.folders_back or not self.removed_folders
        )

    @property
    def partly_undone(self) -> bool:
        """True when some files, but not all, were put back."""
        return any(move.undone for move in self.moves) and not self.undone

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Operation":
        return cls(
            id=data["id"],
            date=data["date"],
            kind=data.get("kind", ""),
            moves=[Move(**move) for move in data.get("moves", [])],
            folders=list(data.get("folders", [])),
            artwork=[Artwork(**art) for art in data.get("artwork", [])],
            removed_folders=list(data.get("removed_folders", [])),
            folders_back=bool(data.get("folders_back", False)),
        )


@dataclass
class UndoReport:
    """What an undo did: the files put back and the files left in place."""

    restored: List[Move] = field(default_factory=list)
    # (move, MISSING / OCCUPIED / FAILED)
    skipped: List[tuple] = field(default_factory=list)


class Journal:
    """What a rename does, reported by the file operations as it goes."""

    def __init__(self) -> None:
        self.moves: List[Move] = []
        self.folders: List[str] = []
        self.artwork: List[Artwork] = []
        self.removed_folders: List[str] = []
        # What the fake FLAC check says of the tracks, by source
        # (flac_check.hear): kept on their moves at the end of record().
        self.flac: Dict[str, Any] = {}
        # Id of the Operation saved at the end of record(), if any.
        self.operation_id: Optional[str] = None

    def moved(
        self,
        source: str,
        target: str,
        backup: Optional[str],
        follows: Optional[str] = None,
        mode: str = MOVE,
        converted: bool = False,
        via: Optional[str] = None,
    ) -> None:
        self.moves.append(
            Move(
                str(source),
                str(target),
                backup,
                follows=follows and str(follows),
                mode=mode,
                converted=converted,
                via=via,
            )
        )

    def created_folders(self, folders: List[str]) -> None:
        self.folders.extend(str(folder) for folder in folders)

    def saved_artwork(self, path: str, files: List[str]) -> None:
        self.artwork.append(Artwork(str(path), [str(f) for f in files]))

    def removed_folder(self, folder: str) -> None:
        self.removed_folders.append(str(folder))


def content_kind(media_item: Any) -> str:
    """The kind of an operation: the ContentType value of its item."""
    content_type = getattr(media_item, "content_type", None)
    return getattr(content_type, "value", "") or ""


_journal: ContextVar[Optional[Journal]] = ContextVar("rename_journal", default=None)


def current_journal() -> Optional[Journal]:
    """The journal of the rename running in this thread, if any."""
    return _journal.get()


@contextmanager
def record(kind: str, store: Optional["HistoryStore"] = None) -> Iterator[Journal]:
    """Record the rename run in the block as one operation of the history.

    Args:
        kind: What was renamed, a ContentType value such as "movie".
        store: The history to add it to (get_history() by default).

    Yields:
        The journal; its operation_id is set at the end when files moved.
    """
    journal = Journal()
    token = _journal.set(journal)
    try:
        yield journal
    finally:
        _journal.reset(token)
        for move in journal.moves:
            move.flac = journal.flac.get(move.source)
        if journal.moves or journal.removed_folders:
            operation = Operation(
                id=uuid.uuid4().hex,
                date=datetime.now().isoformat(timespec="seconds"),
                kind=kind,
                moves=journal.moves,
                folders=journal.folders,
                artwork=journal.artwork,
                removed_folders=journal.removed_folders,
            )
            (store or get_history()).add(operation)
            journal.operation_id = operation.id


class HistoryStore:
    """The operations of the history, newest first, saved in a JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._operations: List[Operation] = self._load()

    def _load(self) -> List[Operation]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return [Operation.from_dict(op) for op in data.get("operations", [])]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Unreadable rename history %s: %s", self.path, exc)
            return []

    def _save(self) -> None:
        data = {"operations": [asdict(op) for op in self._operations]}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            partial = self.path.with_name(self.path.name + ".part")
            partial.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            os.replace(partial, self.path)
        except OSError as exc:
            logger.warning("Could not save the rename history: %s", exc)

    def operations(self) -> List[Operation]:
        """The operations, newest first."""
        with self._lock:
            return list(self._operations)

    def get(self, operation_id: str) -> Optional[Operation]:
        with self._lock:
            return next((op for op in self._operations if op.id == operation_id), None)

    def add(self, operation: Operation) -> None:
        """Add an operation, dropping the oldest beyond MAX_OPERATIONS."""
        with self._lock:
            self._operations.insert(0, operation)
            del self._operations[MAX_OPERATIONS:]
            self._save()

    def video(self, operation_id: str, target: str) -> Optional[Move]:
        """The video an operation put at target, None once it was undone."""
        with self._lock:
            operation = self.get(operation_id)
            return next(
                (
                    move
                    for move in (operation.moves if operation else [])
                    if move.target == target and not move.follows and not move.undone
                ),
                None,
            )

    def set_subtitles(
        self, operation_id: str, target: str, found: Optional[Dict[str, str]]
    ) -> None:
        """Keep what became of the subtitles a video lacked."""
        with self._lock:
            move = self.video(operation_id, target)
            if move is not None and move.subtitles != found:
                move.subtitles = found
                self._save()

    def add_subtitle(self, operation_id: str, video: str, path: str) -> bool:
        """Add a downloaded subtitle to the operation of its video, which it
        then follows: undoing puts it next to the video, or deletes it with
        a video that was linked or copied.

        Returns:
            False when the video was undone meanwhile: nothing is added.
        """
        with self._lock:
            move = self.video(operation_id, video)
            operation = self.get(operation_id)
            if move is None or operation is None:
                return False
            ending = os.path.basename(path)[len(Path(video).stem) :]
            operation.moves.append(
                Move(
                    os.path.splitext(back_path(move))[0] + ending,
                    path,
                    follows=video,
                    mode=move.mode,
                    downloaded=True,
                )
            )
            self._save()
            return True

    def flac_to_read(self) -> List[str]:
        """The sorted tracks whose sound was not read before the sort, at
        their new place."""
        with self._lock:
            return [
                move.target
                for operation in self._operations
                for move in operation.moves
                if _to_read(move) and os.path.exists(move.target)
            ]

    def set_flac(self, found: Dict[str, Dict[str, Any]]) -> None:
        """Keep what the fake FLAC check says of tracks of flac_to_read()."""
        with self._lock:
            changed = False
            for operation in self._operations:
                for move in operation.moves:
                    if _to_read(move) and move.target in found:
                        move.flac = found[move.target]
                        changed = True
            if changed:
                self._save()

    def mark_purged(self, folder: str, date: str) -> None:
        """Note that the files moved into a folder (of the S.O.K trash) were
        deleted for good: they can no longer be put back.
        """
        prefix = os.path.join(folder, "")
        with self._lock:
            changed = False
            for operation in self._operations:
                for move in operation.moves:
                    inside = move.target == folder or move.target.startswith(prefix)
                    if inside and not move.undone and not move.purged:
                        move.purged = date
                        changed = True
            if changed:
                self._save()

    def clear(self) -> None:
        with self._lock:
            self._operations = []
            self._save()

    def undo(self, operation_id: str, index: Optional[int] = None) -> UndoReport:
        """Put the files of an operation back where they were.

        Args:
            operation_id: The operation.
            index: One file of it (its position in moves), or None for all.
                The files that follow it, such as its subtitles, go back too.

        Returns:
            The files put back and the ones left in place, with why.
        """
        report = UndoReport()
        with self._lock:
            operation = self.get(operation_id)
            if operation is None:
                return report
            if index is None:
                moves = operation.moves
            else:
                target = operation.moves[index].target
                moves = [
                    move
                    for i, move in enumerate(operation.moves)
                    if i == index or move.follows == target
                ]
            # Last moved, first put back: a later file may have taken the
            # place of an earlier one.
            aside: List[Move] = []
            for move in reversed(moves):
                if move.undone:
                    continue
                if index is None and move.via and _step_aside(move):
                    aside.append(move)
                    continue
                original = os.path.exists(move.source)
                if move.follows and move.embedded:
                    reason = _give_back(move, _video_undone(operation, move))
                else:
                    reason = _put_back(move)
                if reason:
                    report.skipped.append((move, reason))
                else:
                    move.undone = True
                    report.restored.append(move)
                    if not move.follows:
                        gone = original and (move.mode != MOVE or move.converted)
                        self._added_follow(move, gone)
            for move in aside:
                reason = _come_back(move)
                if reason:
                    report.skipped.append((move, reason))
                    continue
                move.undone = True
                report.restored.append(move)
                if not move.follows:
                    self._added_follow(move, False)
            if index is None and operation.removed_folders:
                for folder in operation.removed_folders:
                    try:
                        os.makedirs(folder, exist_ok=True)
                    except OSError as exc:
                        logger.warning("Could not make %s again: %s", folder, exc)
                operation.folders_back = True
            _remove_artwork(operation)
            _remove_folders(operation)
            self._save()
        return report

    def _added_follow(self, video: Move, gone: bool) -> None:
        """The subtitles added by hand to a video go where undoing its rename
        put it, or are deleted with it.

        Args:
            gone: The video was deleted: its original never moved.
        """
        ending = len(os.path.splitext(video.target)[0])
        back = back_path(video)
        for operation in self._operations:
            if operation.kind != SUBTITLE_KIND:
                continue
            for move in operation.moves:
                if move.undone or move.follows != video.target:
                    continue
                if gone:
                    if not move.embedded and not _is_another(move):
                        _delete(move.target)
                    move.undone = True
                    continue
                path = os.path.splitext(back)[0] + move.target[ending:]
                if not move.embedded:
                    if not os.path.exists(move.target) or os.path.exists(path):
                        continue
                    try:
                        shutil.move(move.target, path)
                    except OSError as exc:
                        logger.warning("Subtitle left at %s: %s", move.target, exc)
                        continue
                move.source = move.target = path
                move.follows = back


def file_digest(path: str) -> Optional[str]:
    """The SHA-256 of a small file, None when it cannot be read."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _is_another(move: Move) -> bool:
    """Whether another file took the place of a subtitle added by hand."""
    return move.digest is not None and file_digest(move.target) != move.digest


def _delete(path: str) -> None:
    try:
        os.remove(path)
    except OSError as exc:
        logger.warning("Could not delete %s: %s", path, exc)


def _to_read(move: Move) -> bool:
    return not move.undone and (move.flac or {}).get("status") == "pending"


def _is_original(move: Move) -> bool:
    """Whether the file at the source is still the one linked or copied."""
    try:
        if move.mode == LINK:
            return os.path.samefile(move.source, move.target)
        return os.path.getsize(move.source) == os.path.getsize(move.target)
    except OSError:
        return False


def back_path(move: Move) -> str:
    """Where undoing a file puts it: its source, or for a video converted to
    MKV, its source with the .mkv extension (the original is gone)."""
    if move.converted:
        return os.path.splitext(move.source)[0] + os.path.splitext(move.target)[1]
    return move.source


def same_entry(path: Union[str, Path], other: Union[str, Path]) -> bool:
    """Whether another path is this very file, on a disk that takes "heat" and
    "Heat" for one name: renaming one into the other overwrites nothing."""
    path, other = Path(path), Path(other)
    if path == other or str(path).casefold() != str(other).casefold():
        return False
    try:
        # Two hard links are one file too, but two names in the folder.
        return os.path.samefile(path, other) and other.name not in os.listdir(
            other.parent
        )
    except OSError:
        return False


def _step_aside(move: Move) -> bool:
    """Free the place of a file that exchanged its name (Move.via), for the
    one that goes back there."""
    if not move.via or os.path.lexists(move.via) or not os.path.exists(move.source):
        return False
    try:
        os.rename(move.target, move.via)
    except OSError as exc:
        logger.warning("Undo failed for %s: %s", move.target, exc)
        return False
    return True


def _come_back(move: Move) -> Optional[str]:
    """Put a file that stepped aside back at its source, or at its target
    when the source is taken; return why, if so."""
    assert move.via is not None
    reason = OCCUPIED
    for place in (move.source, move.target):
        if os.path.lexists(place):
            continue
        try:
            os.rename(move.via, place)
        except OSError as exc:
            logger.warning("Undo failed for %s: %s", move.via, exc)
            reason = FAILED
            continue
        return None if place == move.source else reason
    # Neither place is free: the history follows the file where it is.
    move.target, move.via = move.via, None
    return reason


def _put_back(move: Move) -> Optional[str]:
    """Put a file back as it was; return why it could not be, if so.

    A moved file goes back to its source. A link or a copy is deleted when
    the source is still the original; with the source gone, it goes back
    in its place. A video converted to MKV is deleted when its original is
    still there (a copy), else goes back next to where it was, as an MKV.
    """
    if not os.path.exists(move.target):
        return MISSING
    remove = False
    back = back_path(move)
    if move.downloaded and _is_another(move):
        return OCCUPIED
    if move.downloaded:
        # Its video stays in the downloads: the subtitle never was there.
        remove = move.mode != MOVE
        if not remove and os.path.exists(back):
            return OCCUPIED
    elif move.converted or (
        move.mode == COPY
        and (move.languages or move.metadata or move.tags or move.embedded)
    ):
        # A copy whose languages, information, tags or subtitles were written
        # is no longer the same size.
        if os.path.exists(move.source):
            remove = True
        elif os.path.exists(back):
            return OCCUPIED
    elif os.path.exists(move.source) and not same_entry(move.target, move.source):
        if move.mode == MOVE or not _is_original(move):
            return OCCUPIED
        remove = True
    try:
        if remove:
            os.remove(move.target)
        else:
            os.makedirs(os.path.dirname(back) or ".", exist_ok=True)
            try:
                os.replace(move.target, back)
            except OSError:
                shutil.move(move.target, back)
            if move.tags_before:
                _restore_tags(back, move.tags_before)
        if move.backup and os.path.exists(move.backup):
            os.replace(move.backup, move.target)
    except OSError as exc:
        logger.warning("Undo failed for %s: %s", move.target, exc)
        return FAILED
    return None


def _video_undone(operation: Operation, subtitle: Move) -> bool:
    return any(
        move.undone and not move.follows and move.target == subtitle.follows
        for move in operation.moves
    )


def _give_back(move: Move, video_undone: bool) -> Optional[str]:
    """Undo a subtitle put into its video: the video goes back with it inside,
    and the file it came as is made again; return why not, if so.

    Args:
        video_undone: The video went back before, when the place of this file
            was taken: only the file is left to make.
    """
    if not video_undone and not os.path.exists(move.follows or ""):
        return MISSING
    try:
        if move.downloaded:
            pass
        elif os.path.exists(move.source):
            if move.mode == MOVE:
                return OCCUPIED
            if move.kept and os.path.exists(move.kept):
                os.remove(move.kept)
        elif move.kept and os.path.exists(move.kept):
            os.makedirs(os.path.dirname(move.source) or ".", exist_ok=True)
            shutil.move(move.kept, move.source)
        else:
            return MISSING
        # The place is free since then: another file may be there now.
        if (
            move.backup
            and os.path.exists(move.backup)
            and not os.path.lexists(move.target)
        ):
            os.replace(move.backup, move.target)
    except OSError as exc:
        logger.warning("Undo failed for %s: %s", move.source, exc)
        return FAILED
    return None


def _restore_tags(path: str, before: Dict[str, Optional[str]]) -> None:
    """Put back the tags a sort wrote into a music track, or the sheet of a
    book or a comic (book_sheets.py); the file stays back even when they
    cannot be."""
    from sok.file_operations.book_sheets import SheetError, restore_sheet, writable
    from sok.file_operations.music_tags import TagsError, restore_tags

    try:
        if writable(path):
            restore_sheet(path, before)
        else:
            restore_tags(path, before)
    except (TagsError, SheetError) as exc:
        logger.warning("%s", exc)


def _remove_artwork(operation: Operation) -> None:
    """Delete the posters saved by the operation whose files are all back."""
    undone = {move.target for move in operation.moves if move.undone}
    for art in operation.artwork:
        if art.removed or not all(f in undone for f in art.files):
            continue
        try:
            os.remove(art.path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            logger.warning("Could not delete %s: %s", art.path, exc)
            continue
        art.removed = True


# Files the system adds to a folder that was opened: a folder holding only
# these is empty.
SYSTEM_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def _remove_folders(operation: Operation) -> None:
    """Remove the folders the operation created, deepest first, if empty."""
    folders = sorted(set(operation.folders), key=lambda f: len(f), reverse=True)
    for folder in folders:
        try:
            names = os.listdir(folder)
            if any(name not in SYSTEM_FILES for name in names):
                continue
            for name in names:
                os.remove(os.path.join(folder, name))
            os.rmdir(folder)
        except OSError:
            # Already gone, or not allowed: leave it.
            pass


_history: Optional[HistoryStore] = None
_history_lock = threading.Lock()


def get_history() -> HistoryStore:
    """The history of the application, in history.json next to the settings."""
    global _history
    with _history_lock:
        if _history is None:
            from sok.config.config_manager import get_config_manager

            folder = get_config_manager().config_path.parent
            _history = HistoryStore(folder / "history.json")
        return _history
