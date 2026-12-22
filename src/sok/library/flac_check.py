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
"""The fake FLAC check: whether a lossless track was made from a lossy one.

trueflac (https://opalehq.github.io/trueflac/) reads the sound and answers
ok, suspect or unreadable. S.O.K never says "fake": an old recording or a
filtered master can look the same, so a suspect track is only flagged, and
the user decides.

An analysis takes about a second for a genuine track, so the
verdicts are kept in `flac-checks.json` in the data folder, by path, with
the size and the modification time of the file: a file that did not change
is not read again. A verdict of another trueflac version (major.minor) is
read again too, since its detector changed. The verdicts of files that no
longer exist are dropped when the cache is saved. shared() gives the one
cache of a data folder that the library check and the analysis of new files
both use, so that neither overwrites what the other found.

No Qt: the library check and the analysis of new files call check_files()
from their worker threads.
"""

import json
import logging
import os
import tempfile
import threading
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import trueflac
from trueflac import Cancelled, Clue, Status, Verdict

from sok.core.history import HistoryStore

logger = logging.getLogger(__name__)

CHECKS_FILE = "flac-checks.json"

# The lossless formats trueflac reads. ALAC (.m4a), APE, WavPack and DSD
# are not read: they stay unchecked.
CHECKED_EXTENSIONS = frozenset({".flac", ".wav", ".aiff", ".aif"})

# Analyses at once: enough to use a few cores, not to swamp a small server.
MAX_WORKERS = 4

# The verdict fields kept in the cache, besides the status.
_FIELDS = (
    "clue",
    "codec",
    "cutoff_hz",
    "grid_contrast",
    "error",
    "sample_rate",
    "bit_depth",
    "source_sample_rate",
    "source_bit_depth",
)


def is_checked(path: Path) -> bool:
    """Whether the fake FLAC check reads this file, by its extension."""
    return path.suffix.lower() in CHECKED_EXTENSIONS


# The status of a sorted track whose sound is not read yet (kept()).
PENDING = "pending"


def _detector() -> str:
    """The trueflac version whose verdicts stay valid: major.minor."""
    return ".".join(trueflac.__version__.split(".")[:2])


def _to_entry(verdict: Verdict, size: int, mtime_ns: int) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "size": size,
        "mtime": mtime_ns,
        "status": verdict.status.value,
    }
    for field in _FIELDS:
        value = getattr(verdict, field)
        if value is not None:
            entry[field] = value.value if isinstance(value, Clue) else value
    return entry


def _from_entry(path: Path, entry: Dict[str, Any]) -> Optional[Verdict]:
    try:
        clue = entry.get("clue")
        return Verdict(
            path=str(path),
            status=Status(entry["status"]),
            clue=Clue(clue) if clue else None,
            codec=entry.get("codec"),
            cutoff_hz=entry.get("cutoff_hz"),
            grid_contrast=entry.get("grid_contrast"),
            error=entry.get("error"),
            sample_rate=entry.get("sample_rate"),
            bit_depth=entry.get("bit_depth"),
            source_sample_rate=entry.get("source_sample_rate"),
            source_bit_depth=entry.get("source_bit_depth"),
        )
    except (KeyError, ValueError, TypeError):
        return None


class FlacChecks:
    """The verdicts already known, kept in a JSON file between checks.

    Thread-safe: the analyses of check_files() store their verdicts from
    several threads.
    """

    def __init__(self, path: Optional[Path]):
        """Read the cache file. A missing or broken file starts an empty cache.

        Args:
            path: The cache file, or None to keep nothing on disk.
        """
        self.path = path
        self._lock = threading.Lock()
        self._entries: Dict[str, Dict[str, Any]] = {}
        if path is None:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            if (
                isinstance(data, dict)
                and data.get("detector") == _detector()
                and isinstance(data.get("files"), dict)
            ):
                self._entries = data["files"]
        except (OSError, ValueError):
            pass

    def get(self, path: Path) -> Optional[Verdict]:
        """The kept verdict of a file, if the file did not change since."""
        try:
            stat = path.stat()
        except OSError:
            return None
        with self._lock:
            entry = self._entries.get(str(path))
        if (
            not isinstance(entry, dict)
            or entry.get("size") != stat.st_size
            or entry.get("mtime") != stat.st_mtime_ns
        ):
            return None
        return _from_entry(path, entry)

    def put(self, path: Path, verdict: Verdict) -> None:
        """Keep the verdict of a file, with its current size and date.

        An unreadable file is kept while S.O.K runs, not on disk: it is read
        again at the next launch, or once it changed (fully copied).
        """
        try:
            stat = path.stat()
        except OSError:
            return
        entry = _to_entry(verdict, stat.st_size, stat.st_mtime_ns)
        with self._lock:
            self._entries[str(path)] = entry

    def forget(self, path: Path) -> None:
        """Drop the verdict of a file (it moved, or was replaced)."""
        with self._lock:
            self._entries.pop(str(path), None)

    def save(self) -> None:
        """Write the verdicts of the files that still exist."""
        if self.path is None:
            return
        with self._lock:
            self._entries = {
                key: entry
                for key, entry in self._entries.items()
                if os.path.exists(key)
            }
            files = {
                key: entry
                for key, entry in self._entries.items()
                if entry.get("status") != Status.UNREADABLE.value
            }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump({"detector": _detector(), "files": files}, out)
            os.replace(name, self.path)
        except OSError as exc:
            logger.warning("Could not save the fake FLAC checks: %s", exc)


_SHARED: Dict[Path, FlacChecks] = {}
_SHARED_LOCK = threading.Lock()


def shared(folder: Path) -> FlacChecks:
    """The verdicts kept in the data folder `folder`, read once per process:
    the library check and the analysis of new files share them."""
    path = Path(folder) / CHECKS_FILE
    with _SHARED_LOCK:
        checks = _SHARED.get(path)
        if checks is None:
            checks = _SHARED[path] = FlacChecks(path)
        return checks


def clue(verdict: Verdict) -> Dict[str, Any]:
    """Why a track is suspect, for the screens: {"clue": cut or grid, and
    "codec" or "cutoff_hz" (rounded, Hz)}."""
    found: Dict[str, Any] = {"clue": verdict.clue.value if verdict.clue else None}
    if verdict.codec:
        found["codec"] = verdict.codec
    if verdict.cutoff_hz:
        found["cutoff_hz"] = int(round(verdict.cutoff_hz))
    return found


def real_resolution(verdict: Verdict) -> Tuple[int, int]:
    """(bits, sample rate in Hz) the sound of a track really has; 0 for what
    is not known.

    A CD blown up to 96 kHz can still say 24 bits: once its rate is proven
    lower, its bits are trusted only when they are proven lower too.
    """
    rate, bits = verdict.source_sample_rate or 0, verdict.source_bit_depth or 0
    blown_up = rate < (verdict.sample_rate or 0)
    if blown_up and bits > 16 and bits == verdict.bit_depth:
        bits = 0
    return bits, rate


def kept(path: Path, checks: FlacChecks) -> Optional[Dict[str, Any]]:
    """What the history keeps of a track (Move.flac): {"status"}, with the
    clue of a suspect one; "pending" when it was not read yet, None for a
    file that is not checked."""
    if not is_checked(path):
        return None
    verdict = checks.get(path)
    if verdict is None:
        return {"status": PENDING}
    found: Dict[str, Any] = {"status": verdict.status.value}
    if verdict.status == Status.SUSPECT:
        found.update(clue(verdict))
    return found


def hear(files: Iterable[Path], checks: Optional[FlacChecks]) -> Dict[str, Any]:
    """What the history will keep of the tracks of a sort, by path: asked
    before they move and get their tags. Nothing without checks (the setting
    find_suspect_flac off)."""
    return {str(f): kept(f, checks) for f in files} if checks is not None else {}


def learn(history: HistoryStore, checks: FlacChecks) -> List[Path]:
    """Tell the history what is known of the tracks sorted before their
    sound was read; return those still not read, at their new place."""
    known: Dict[str, Dict[str, Any]] = {}
    unread: List[Path] = []
    for target in history.flac_to_read():
        found = kept(Path(target), checks)
        if found is not None and found["status"] != PENDING:
            known[target] = found
        else:
            unread.append(Path(target))
    history.set_flac(known)
    return unread


def summary(paths: Iterable[Path], checks: FlacChecks) -> Optional[Dict[str, Any]]:
    """What the screens say of the lossless tracks of an item: None when it
    has none, else {"tracks": how many, "pending": how many not read yet,
    "suspect": [{"path", clue…}] of the suspect ones}."""
    tracks = [path for path in paths if is_checked(path)]
    if not tracks:
        return None
    pending = 0
    suspect: List[Dict[str, Any]] = []
    for path in tracks:
        verdict = checks.get(path)
        if verdict is None:
            pending += 1
        elif verdict.status == Status.SUSPECT:
            suspect.append({"path": str(path), **clue(verdict)})
    return {"tracks": len(tracks), "pending": pending, "suspect": suspect}


def _analyze(path: Path, cancel: Optional[Callable[[], bool]]) -> Verdict:
    try:
        return trueflac.analyze(path, cancel=cancel)
    except Cancelled:
        raise
    except Exception as exc:  # trueflac reports bad files itself; be safe
        logger.warning("Fake FLAC check failed on %s: %s", path, exc)
        return Verdict(path=str(path), status=Status.UNREADABLE, error=str(exc))


def check_files(
    paths: Iterable[Path],
    checks: FlacChecks,
    cancel: Optional[Callable[[], bool]] = None,
    progress: Optional[Callable[[int, int], None]] = None,
    workers: int = MAX_WORKERS,
) -> Dict[Path, Verdict]:
    """Check lossless tracks, reading only those not checked before.

    Files of other formats are skipped. The verdicts are stored in `checks`
    but not saved: the caller saves once, at the end.

    Args:
        paths: The files to check.
        checks: The verdicts already known.
        cancel: Asked between steps; when it returns True, the analyses stop
            within about a second and the verdicts found so far are returned.
        progress: Called with (done, total) after each file. It may raise to
            stop the check: the analyses running stop within about a second,
            then the exception goes on to the caller.
        workers: Analyses at once.

    Returns:
        The verdict of each file checked, by path. A stopped check returns
        fewer files than it was given.
    """
    wanted: List[Path] = []
    seen: Set[Path] = set()
    for path in paths:
        if is_checked(path) and path not in seen:
            seen.add(path)
            wanted.append(path)
    total = len(wanted)
    verdicts: Dict[Path, Verdict] = {}
    todo: List[Path] = []
    for path in wanted:
        known = checks.get(path)
        if known is None:
            todo.append(path)
        else:
            verdicts[path] = known
    if progress is not None:
        progress(len(verdicts), total)
    if not todo:
        return verdicts

    stopped = threading.Event()

    def stop() -> bool:
        if not stopped.is_set() and cancel is not None and cancel():
            stopped.set()
        return stopped.is_set()

    queue = iter(todo)
    error: Optional[BaseException] = None
    with ThreadPoolExecutor(
        max_workers=max(1, workers), thread_name_prefix="flac-check"
    ) as pool:
        running: Dict[Future, Path] = {}

        def submit() -> None:
            if stop():
                return
            path = next(queue, None)
            if path is not None:
                running[pool.submit(_analyze, path, stop)] = path

        for _ in range(max(1, workers)):
            submit()
        while running:
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                path = running.pop(future)
                try:
                    verdict = future.result()
                except Cancelled:
                    continue
                verdicts[path] = verdict
                checks.put(path, verdict)
                if progress is not None and error is None:
                    try:
                        progress(len(verdicts), total)
                    except BaseException as exc:  # the caller's stop
                        error = exc
                        stopped.set()
                submit()
    if error is not None:
        raise error
    return verdicts


def checker(
    folder: Path, progress: Optional[Callable[[int, int], None]] = None
) -> Callable[[List[Path]], Dict[Path, Verdict]]:
    """The fake FLAC step of the library check, for check_library(flac=).

    It reads the verdicts kept in `folder`, checks the tracks not checked
    before, and saves the verdicts, a stopped check included: the next one
    goes on from there.

    Args:
        folder: The data folder, where `flac-checks.json` is kept.
        progress: Called with (done, total); it may raise to stop.
    """

    def check(paths: List[Path]) -> Dict[Path, Verdict]:
        checks = shared(folder)
        try:
            return check_files(paths, checks, progress=progress)
        finally:
            checks.save()

    return check
