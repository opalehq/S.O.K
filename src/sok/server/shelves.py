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
"""What the library holds, kept for the Library page.

A check, or a count after a rename, gives the contents (library/contents.py):
Shelves keeps them in library_items and library_files, and the quality read
in the files in library_quality, so that each file is opened once.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from sok.library.contents import (
    LISTED,
    Content,
    HeldFile,
    file_order,
    needs_reading,
    quality_of,
    read_details,
)
from sok.library.inventory import TRASH_FOLDER
from sok.library.report import Finding
from sok.server.db import Database

# Files opened at once, and readings saved together: a check stopped goes on
# from there.
READERS = 4
BATCH = 40


def _data_of(content: Content) -> Dict[str, Any]:
    return {
        "title": content.title,
        "year": content.year,
        "by": content.by,
        "poster": content.poster,
        "known": bool(content.known),
        **_sums(content.media_type, content.files),
    }


def _sums(media_type: str, files: List[HeldFile]) -> Dict[str, Any]:
    """What the grid says of a content, from its files."""
    seasons: Dict[str, Set[Any]] = {}
    for file in files:
        if file.numbers:
            seasons.setdefault(str(file.season or 0), set()).update(file.numbers)
    return {
        "size": sum(file.size for file in files),
        "files": len(files),
        "quality": quality_of(media_type, files),
        # The folders of a series: two when it is on two disks.
        "folders": sorted({file.folder for file in files if file.folder}),
        # How many episodes, tracks or volumes, by season or disc.
        "seasons": {season: len(numbers) for season, numbers in seasons.items()},
    }


def _file_data(file: HeldFile) -> str:
    return json.dumps(
        {
            "mtime": file.mtime,
            "title": file.title,
            "season": file.season,
            "numbers": file.numbers,
            "quality": file.quality,
            "folder": file.folder,
        },
        ensure_ascii=False,
    )


def _file_of(row: Any) -> HeldFile:
    return HeldFile(path=row["path"], size=row["size"], **json.loads(row["data"]))


class Shelves:
    """The contents of the library, in the database."""

    def __init__(self, db: Database) -> None:
        self._db = db

    # -------------------------------------------------------------- Kept

    def paths(self) -> Set[str]:
        """The files listed."""
        with self._db.transaction() as conn:
            return {
                row["path"] for row in conn.execute("SELECT path FROM library_files")
            }

    def save(self, contents: List[Content], gone: Iterable[str] = ()) -> None:
        """Replace the contents by those of a check or a count. A content
        without a poster keeps the one it had: a service may be down.

        Args:
            gone: Folders that could not be read (a disk unplugged): the
                files they had stay listed.
        """
        with self._db.transaction() as conn:
            before = {
                row["id"]: json.loads(row["data"])
                for row in conn.execute("SELECT id, data FROM library_items")
            }
            for content in contents:
                old = before.get(content.id)
                if old:
                    content.poster = content.poster or old["poster"]
                    if content.known is None:
                        content.known = old["known"]
            listed = {content.id: content for content in contents}
            roots = tuple(os.path.join(os.path.abspath(root), "") for root in gone)
            kept: Set[str] = set()
            if roots:
                read = {file.path for content in contents for file in content.files}
                rows = conn.execute("SELECT * FROM library_files").fetchall()
                out_of_reach = [
                    row
                    for row in rows
                    if row["path"].startswith(roots) and row["path"] not in read
                ]
                for row in out_of_reach:
                    if row["item"] in listed:
                        listed[row["item"]].files.append(_file_of(row))
                    else:
                        kept.add(row["item"])
                for item in {row["item"] for row in out_of_reach} & set(listed):
                    listed[item].files.sort(key=file_order)
                stay = {row["path"] for row in out_of_reach}
                conn.executemany(
                    "DELETE FROM library_files WHERE path = ?",
                    [(row["path"],) for row in rows if row["path"] not in stay],
                )
            dropped = [(item,) for item in before if item not in kept]
            conn.executemany("DELETE FROM library_items WHERE id = ?", dropped)
            conn.executemany("DELETE FROM library_files WHERE item = ?", dropped)
            for item in kept:
                self._sum_again(conn, item)
            conn.executemany(
                "INSERT INTO library_items (id, media_type, folder, data)"
                " VALUES (?, ?, ?, ?)",
                [
                    (
                        content.id,
                        content.media_type,
                        content.folder,
                        json.dumps(_data_of(content), ensure_ascii=False),
                    )
                    for content in contents
                ],
            )
            conn.executemany(
                "INSERT OR REPLACE INTO library_files (path, item, place, size, data)"
                " VALUES (?, ?, ?, ?, ?)",
                [
                    (file.path, content.id, place, file.size, _file_data(file))
                    for content in contents
                    for place, file in enumerate(content.files)
                ],
            )

    def identified(
        self, item: str, poster: Optional[str], known: Optional[bool]
    ) -> None:
        """The user said which series or album a content is. `known` as in
        Content; None: as it was."""
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT data FROM library_items WHERE id = ?", (item,)
            ).fetchone()
            if row is None:
                return
            data = json.loads(row["data"])
            data["poster"] = poster or data["poster"]
            data["known"] = data["known"] if known is None else known
            conn.execute(
                "UPDATE library_items SET data = ? WHERE id = ?",
                (json.dumps(data, ensure_ascii=False), item),
            )

    def moved(self, moves: Iterable[Tuple[str, str]]) -> None:
        """Follow the files a fix moved, until the next count: a file sent to
        the trash leaves its content."""
        with self._db.transaction() as conn:
            touched: Set[str] = set()
            for source, target in moves:
                row = conn.execute(
                    "SELECT item FROM library_files WHERE path = ?", (source,)
                ).fetchone()
                if row is None:
                    continue
                touched.add(row["item"])
                if TRASH_FOLDER in target.replace(os.sep, "/").split("/"):
                    conn.execute("DELETE FROM library_files WHERE path = ?", (source,))
                else:
                    conn.execute(
                        "UPDATE OR REPLACE library_files SET path = ? WHERE path = ?",
                        (target, source),
                    )
            for item in touched:
                self._sum_again(conn, item)

    def _sum_again(self, conn: Any, item: str) -> None:
        files = [
            _file_of(row)
            for row in conn.execute(
                "SELECT * FROM library_files WHERE item = ? ORDER BY place", (item,)
            )
        ]
        if not files:
            conn.execute("DELETE FROM library_items WHERE id = ?", (item,))
            return
        row = conn.execute(
            "SELECT media_type, data FROM library_items WHERE id = ?", (item,)
        ).fetchone()
        if row is not None:
            data = {**json.loads(row["data"]), **_sums(row["media_type"], files)}
            conn.execute(
                "UPDATE library_items SET data = ? WHERE id = ?",
                (json.dumps(data, ensure_ascii=False), item),
            )

    # ----------------------------------------------------------- Quality

    def fill_quality(self, contents: List[Content]) -> List[Tuple[Content, HeldFile]]:
        """Give the files the quality read before (a renamed file is known by
        its size and date).

        Returns:
            Those still to read.
        """
        with self._db.transaction() as conn:
            rows = conn.execute("SELECT * FROM library_quality").fetchall()
        by_path = {row["path"]: row for row in rows}
        by_stamp = {(row["size"], row["mtime"]): row for row in rows}
        todo = []
        renamed = []
        for content in contents:
            for file in content.files:
                if not needs_reading(content.media_type, file):
                    continue
                stamp = (file.size, file.mtime)
                row = by_path.get(file.path)
                if row is None or (row["size"], row["mtime"]) != stamp:
                    row = by_stamp.get(stamp)
                    if row is not None:
                        renamed.append((file.path, *stamp, row["quality"]))
                if row is None:
                    todo.append((content, file))
                else:
                    file.quality = {**json.loads(row["quality"]), **file.quality}
        self._keep_readings(renamed)
        return todo

    def _keep_readings(self, readings: List[Tuple[str, int, float, str]]) -> None:
        with self._db.transaction() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO library_quality"
                " (path, size, mtime, quality) VALUES (?, ?, ?, ?)",
                readings,
            )

    def read_quality(
        self,
        todo: List[Tuple[Content, HeldFile]],
        progress: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        """Read the quality in the files. Blocks: run it in a thread.

        Args:
            progress: Called with the files read and their total; it may
                raise to stop: what is read is kept.
        """
        total = len(todo)
        with ThreadPoolExecutor(READERS) as pool:
            for start in range(0, total, BATCH):
                if progress:
                    progress(start, total)
                batch = todo[start : start + BATCH]
                answers = list(
                    pool.map(
                        lambda one: read_details(one[0].media_type, one[1].path), batch
                    )
                )
                read = []
                for (_, file), quality in zip(batch, answers):
                    if quality is None:
                        continue
                    file.quality = {**quality, **file.quality}
                    read.append((file.path, file.size, file.mtime, json.dumps(quality)))
                self._keep_readings(read)

    def apply_quality(self) -> None:
        """Give the files listed the quality read since. By what is listed
        now: files may have been fixed or sorted during the reading."""
        with self._db.transaction() as conn:
            readings = conn.execute("SELECT * FROM library_quality").fetchall()
            by_stamp = {(r["size"], r["mtime"]): r["quality"] for r in readings}
            by_path = {
                (r["path"], r["size"], r["mtime"]): r["quality"] for r in readings
            }
            touched = set()
            for row in conn.execute(
                "SELECT library_files.*, media_type FROM library_files"
                " JOIN library_items ON library_items.id = library_files.item"
            ).fetchall():
                file = _file_of(row)
                stamp = (file.size, file.mtime)
                read = by_path.get((file.path, *stamp)) or by_stamp.get(stamp)
                if read is None or not needs_reading(row["media_type"], file):
                    continue
                quality = {**json.loads(read), **file.quality}
                if quality == file.quality:
                    continue
                file.quality = quality
                touched.add(row["item"])
                conn.execute(
                    "UPDATE library_files SET data = ? WHERE path = ?",
                    (_file_data(file), file.path),
                )
            for item in touched:
                self._sum_again(conn, item)

    def forget_quality(self, contents: List[Content]) -> None:
        """Drop the readings of files the library no longer holds. Not the
        ones of a folder unplugged: the caller asks only when all are there."""
        paths = {file.path for content in contents for file in content.files}
        with self._db.transaction() as conn:
            gone = [
                (row["path"],)
                for row in conn.execute("SELECT path FROM library_quality")
                if row["path"] not in paths
            ]
            conn.executemany("DELETE FROM library_quality WHERE path = ?", gone)

    # ------------------------------------------------------------ Asked

    def totals(self) -> Dict[str, Dict[str, int]]:
        """How many contents of each media type, and their size."""
        totals = {media_type: {"items": 0, "size": 0} for media_type in LISTED}
        with self._db.transaction() as conn:
            for row in conn.execute(
                "SELECT media_type, COUNT(*) AS items,"
                " SUM(json_extract(data, '$.size')) AS size"
                " FROM library_items GROUP BY media_type"
            ):
                totals[row["media_type"]] = {
                    "items": row["items"],
                    "size": row["size"] or 0,
                }
        return totals

    def items(self, media_type: str) -> List[Dict[str, Any]]:
        """The contents of a media type, without their files."""
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM library_items WHERE media_type = ?", (media_type,)
            ).fetchall()
        return [_item_of(row) for row in rows]

    def item(self, item_id: str) -> Optional[Dict[str, Any]]:
        """A content with its files, in order."""
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM library_items WHERE id = ?", (item_id,)
            ).fetchone()
            if row is None:
                return None
            files = conn.execute(
                "SELECT * FROM library_files WHERE item = ? ORDER BY place", (item_id,)
            ).fetchall()
        held = [
            {"path": f["path"], "size": f["size"], **json.loads(f["data"])}
            for f in files
        ]
        for file in held:
            del file["folder"]  # in "folders" of the item
        return {**_item_of(row), "held": held}

    def items_of(self, findings: List[Finding]) -> List[Optional[str]]:
        """The content each finding is about: the one of its files, else the
        one of its folder; None for an empty folder, a game…"""
        with self._db.transaction() as conn:
            by_path = {
                row["path"]: row["item"]
                for row in conn.execute("SELECT path, item FROM library_files")
            }
            by_folder: Dict[Tuple[str, str], List[Tuple[str, str]]] = {}
            for row in conn.execute(
                "SELECT id, media_type, folder, json_extract(data, '$.title') AS title"
                " FROM library_items WHERE folder IS NOT NULL"
            ):
                by_folder.setdefault((row["media_type"], row["folder"]), []).append(
                    (row["title"].casefold(), row["id"])
                )
        found: List[Optional[str]] = []
        for finding in findings:
            item = next(
                (by_path[f.path] for f in finding.files if f.path in by_path), None
            )
            if item is None and finding.folder and not finding.files:
                # Two series of books may share a folder: told by the title.
                near = by_folder.get((finding.media_type, finding.folder), [])
                same = [i for title, i in near if title == finding.title.casefold()]
                if same or len(near) == 1:
                    item = (same or [near[0][1]])[0]
            found.append(item)
        return found


def _item_of(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "media_type": row["media_type"],
        "folder": row["folder"],
        **json.loads(row["data"]),
    }


__all__ = ["Shelves"]
