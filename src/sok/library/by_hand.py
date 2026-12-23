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
"""The files of the library the user renames by hand.

rename_by_hand() gives files the names the user wrote, as one operation of
the history. A file keeps its folder and its extension, and the files of the
same name (its subtitles, its .nfo) follow it.

Every name is checked before anything moves: with one problem, nothing is
renamed. Nothing is overwritten. Names can be exchanged ("E01" and "E02") or
shifted by one: a file waits until its place is free, and one file of a
circle steps aside under a name of its own (Move.via) meanwhile.
"""

import logging
import os
import re
import unicodedata
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Set

from sok.core.history import HistoryStore, Journal, get_history, record, same_entry
from sok.library.actions import side_files

logger = logging.getLogger(__name__)

# The kind of the history operation.
BY_HAND_KIND = "by_hand"

# Why a name cannot be given (NamesReport.problems).
EMPTY = "empty"
FORBIDDEN = "forbidden"
"""A character no file name can have on every system, or a hidden file."""
TOO_LONG = "too_long"
SAME_NAME = "same_name"
"""Two files would have this name."""
TAKEN = "taken"
"""Another file of the folder has this name, or one its subtitles need."""
GONE = "gone"
"""The file is no longer there."""
FAILED = "failed"
"""The system refused (rights, disk): the other files were renamed."""

# What Windows, or a disk shared with it, refuses; "/" everywhere.
NOT_IN_NAMES = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
# The bytes a name can have on the usual file systems.
MAX_BYTES = 255


@dataclass
class NamesReport:
    """What rename_by_hand() did.

    Attributes:
        renamed: The new path of each file renamed, by its old one.
        problems: Why the others were not, by path.
        operation_id: The history operation, or None when nothing moved.
    """

    renamed: Dict[str, str] = field(default_factory=dict)
    problems: Dict[str, str] = field(default_factory=dict)
    operation_id: Optional[str] = None


@dataclass
class _Step:
    """A file to rename: a video, or one that follows it."""

    source: Path
    target: Path
    video: Path
    follows: Optional[Path] = None


def _key(path: Path) -> str:
    """Two paths of one key are one file on some systems: "Heat", "heat"."""
    return unicodedata.normalize("NFC", str(path)).casefold()


def name_problem(name: str, extension: str) -> Optional[str]:
    """Why a name, without its extension, cannot be given; None if it can."""
    if not name:
        return EMPTY
    if NOT_IN_NAMES.search(name) or name.startswith("."):
        return FORBIDDEN
    if len(os.fsencode(name + extension)) > MAX_BYTES:
        return TOO_LONG
    return None


def followers(path: Path, media: Iterable[Path]) -> List[Path]:
    """The files that take the name of a video with it.

    Args:
        path: The video.
        media: The videos of the library in its folder. They are never
            followers, and keep theirs: "Heat.part 2.fr.srt" goes with
            "Heat.part 2.mkv", not with "Heat.mkv".
    """
    others = [other for other in media if other != path]
    longer = [
        other.stem + "." for other in others if other.stem.startswith(path.stem + ".")
    ]
    if any(other.stem == path.stem for other in others):
        # "Heat.srt" next to "Heat.mkv" and "Heat.mp4": whose, no one knows.
        return []
    return [
        side
        for side in side_files(path)
        if side not in others and not side.name.startswith(tuple(longer))
    ]


def _plan(
    names: Mapping[Path, str], media: Iterable[Path], report: NamesReport
) -> List[_Step]:
    """What to rename for these names; the problems go to the report."""
    by_folder: Dict[Path, List[Path]] = defaultdict(list)
    for path in {*media, *names}:
        by_folder[path.parent].append(path)
    steps: List[_Step] = []
    for path, name in names.items():
        problem = name_problem(name, path.suffix)
        if problem is None and not path.is_file():
            problem = GONE
        if problem:
            report.problems[str(path)] = problem
            continue
        target = path.with_name(name + path.suffix)
        if target == path:
            continue
        steps.append(_Step(path, target, path))
        for side in followers(path, by_folder[path.parent]):
            other = side.with_name(name + side.name[len(path.stem) :])
            if len(os.fsencode(other.name)) > MAX_BYTES:
                report.problems[str(path)] = TOO_LONG
            steps.append(_Step(side, other, path, follows=target))
    leaving = {_key(step.source) for step in steps}
    wanted: Dict[str, List[_Step]] = defaultdict(list)
    for step in steps:
        wanted[_key(step.target)].append(step)
    for key, found in wanted.items():
        if len(found) > 1:
            for step in found:
                report.problems.setdefault(str(step.video), SAME_NAME)
        elif key not in leaving and os.path.lexists(found[0].target):
            report.problems.setdefault(str(found[0].video), TAKEN)
    return steps


def _rename(step: _Step, source: Path, target: Path, report: NamesReport) -> bool:
    """Rename a file, never over another one."""
    if os.path.lexists(target) and not same_entry(source, target):
        report.problems[str(step.video)] = TAKEN
        return False
    try:
        os.rename(source, target)
    except OSError as exc:
        logger.warning("Could not rename %s: %s", source, exc)
        report.problems[str(step.video)] = FAILED
        return False
    return True


def _run(steps: List[_Step], journal: Journal, report: NamesReport) -> None:
    """Rename the files, each one once its place is free."""

    def done(step: _Step, via: Optional[Path] = None) -> None:
        journal.moved(
            str(step.source),
            str(step.target),
            None,
            follows=str(step.follows) if step.follows else None,
            via=str(via) if via else None,
        )
        if step.follows is None:
            report.renamed[str(step.source)] = str(step.target)

    waiting = {_key(step.source): step for step in steps}
    # The places of the files that could not leave.
    stuck: Set[str] = set()
    # The file of a circle that stepped aside, and where it is.
    aside: List[tuple] = []
    while waiting:
        moved = False
        for key, step in list(waiting.items()):
            place = _key(step.target)
            if place in waiting and place != key:
                continue
            del waiting[key]
            moved = True
            if place in stuck:
                report.problems[str(step.video)] = TAKEN
                stuck.add(key)
            elif _rename(step, step.source, step.target, report):
                done(step)
            else:
                stuck.add(key)
        if moved or not waiting:
            continue
        # Only circles are left: one file of one of them steps aside.
        key, step = next(iter(waiting.items()))
        del waiting[key]
        via = step.target.with_name(
            f"sok-rename-{uuid.uuid4().hex[:8]}{step.source.suffix}"
        )
        if _rename(step, step.source, via, report):
            aside.append((step, via))
        else:
            stuck.add(key)
    for step, via in aside:
        if _rename(step, via, step.target, report):
            done(step, via)
        elif not _rename(step, via, step.source, report):
            # Its old place was taken too: the history knows where it is.
            step.target = via
            done(step)


def rename_by_hand(
    names: Mapping[str, str],
    media: Iterable[str],
    store: Optional[HistoryStore] = None,
) -> NamesReport:
    """Rename files, as one operation of the history.

    Args:
        names: The new name of each file, without its extension, by path. A
            name that does not change is no rename.
        media: The media files the library holds next to them.
        store: The history (get_history() by default).

    Returns:
        What was renamed; or, when a name cannot be given, every problem and
        nothing renamed.
    """
    report = NamesReport()
    wanted = {
        # Names from a Mac may come decomposed: one form for every system.
        Path(path): unicodedata.normalize("NFC", name).strip()
        for path, name in names.items()
        if name.strip() != Path(path).stem
    }
    steps = _plan(wanted, [Path(path) for path in media], report)
    if report.problems or not steps:
        return report
    with record(BY_HAND_KIND, store or get_history()) as journal:
        _run(steps, journal, report)
    report.operation_id = journal.operation_id
    return report


__all__ = ["BY_HAND_KIND", "NamesReport", "followers", "name_problem", "rename_by_hand"]
