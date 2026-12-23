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
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from sok.core.batch import STATUS_READY, BatchMatch
from sok.core.interfaces import ContentType
from sok.ui.components.organize.copies import CompareTable
from sok.ui.pages.music_page import ALBUM, TRACK, MusicPage, length_text


def touch(folder: Path, *names: str) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for name in names:
        path = folder / name
        path.write_bytes(b"")
        files.append(path)
    return files


def test_an_album_folder_is_one_item_searched_as_an_album(qtbot, tmp_path):
    album = touch(
        tmp_path / "Daft Punk - Discovery (2001)",
        "01 - One More Time.flac",
        "02 - Aerodynamic.flac",
        "03 - Digital Love.flac",
    )
    loose = touch(tmp_path / "Loose", "Radiohead - Paranoid Android.mp3")
    page = MusicPage()
    qtbot.addWidget(page)

    items = page.group_files(album + loose)

    assert sorted(len(item) for item in items) == [1, 3]
    album_item = next(item for item in items if len(item) == 3)
    assert page.search_spec(album_item) is ALBUM
    assert page.search_spec(loose) is TRACK
    assert ALBUM.content_type is ContentType.ALBUM


def test_length_of_a_track():
    assert length_text(320.4) == "5:20"
    assert length_text(None) == ""


# ----------------------------------------------------------------- copies


class FakeConfig:
    def __init__(self, **values):
        self._values = values

    def get(self, key, default=None):
        return self._values.get(key, default)

    def set(self, key, value):
        self._values[key] = value


def _album_page(qtbot, tmp_path, monkeypatch, sound=None, gate=None):
    """Discovery arrives in FLAC; the library has two of its tracks in MP3.

    Without sound, the fake FLAC check is off; with sound ("genuine" or a
    cutoff in Hz), it is on, its verdicts in tmp_path. The reading is faked:
    these tests check the page, and trueflac takes seconds a track on a slow
    machine (the engine reads real sound in tests/unit/test_flac_check.py).
    With a gate (threading.Event), each reading waits until it is set."""
    from sok.ui import i18n
    from sok.ui.pages import music_page

    monkeypatch.setattr(i18n._translator_instance, "_translations", {})
    monkeypatch.setattr(i18n._translator_instance, "_loaded", True)
    config = FakeConfig(
        music_better_version=True, language="en", find_suspect_flac=bool(sound)
    )
    monkeypatch.setattr(music_page, "get_config_manager", lambda: config)
    files = touch(
        tmp_path / "dl" / "Daft Punk - Discovery (2001)",
        "01 - One More Time.flac",
        "02 - Aerodynamic.flac",
        "03 - Digital Love.flac",
    )
    if sound:
        import numpy as np
        import soundfile as sf
        from trueflac import Cancelled, Clue, Status, Verdict

        from sok.library import flac_check

        def read(path, cancel):
            while gate is not None and not gate.wait(0.02):
                if cancel():
                    raise Cancelled()
            if sound == "genuine":
                return Verdict(path=str(path), status=Status.OK)
            return Verdict(
                path=str(path),
                status=Status.SUSPECT,
                clue=Clue.CUT,
                cutoff_hz=float(sound),
            )

        monkeypatch.setattr(flac_check, "_analyze", read)
        # Real FLAC files, for the comparison with the MP3 (its format).
        for file in files:
            sf.write(file, np.zeros(4410), 44100, subtype="PCM_16")
    dest = tmp_path / "Music"
    dest.mkdir()
    page = MusicPage()
    qtbot.addWidget(page)
    page._dest_drop.set_path(dest)
    page._list.add_files(files)
    page._search_runner.run = lambda *args, **kwargs: None
    candidate = {"id": 1, "title": "Discovery", "artist": "Daft Punk"}
    candidate["release_date"] = "2001-03-12"
    page._on_batch_search_done(
        [BatchMatch(files, "Discovery", 2001, [candidate], 0, STATUS_READY)]
    )
    (entry,) = page._list.entries()
    # The library has the first two tracks, where the album goes, in MP3.
    for file in files[:2]:
        old = dest / page.preview_name(page._media_item(candidate, files), file)
        old = old.with_suffix(".mp3")
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b"x" * 3)
    entry.copies_for = ()
    page._refresh_previews_and_action()
    return page, entry


@pytest.fixture
def library_page(qtbot, tmp_path, monkeypatch):
    return _album_page(qtbot, tmp_path, monkeypatch)


def _read(qtbot, page, entry):
    """Once the sound of the FLAC is read and the album compared again."""
    qtbot.waitUntil(
        lambda: entry.copies
        and all(v is None or v.reason != "checking" for v in entry.copies),
        timeout=30000,
    )


def test_a_flac_waits_to_be_read_then_is_better(qtbot, tmp_path, monkeypatch):
    gate = threading.Event()
    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound="genuine", gate=gate)
    assert [v and v.reason for v in entry.copies][:2] == ["checking", "checking"]
    assert page._row_data(entry).verdict == "Reading the sound…"

    gate.set()
    _read(qtbot, page, entry)

    assert [v and v.verdict for v in entry.copies] == ["better", "better", None]
    assert entry.copies[0].flac == {"status": "ok"}
    assert (tmp_path / "data" / "flac-checks.json").exists()


def test_the_tracks_sorted_before_they_are_read_are_read_for_the_history(
    qtbot, tmp_path, monkeypatch, rename_history
):
    from sok.core.history import Move, Operation

    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound=16000)
    _read(qtbot, page, entry)
    qtbot.waitUntil(lambda: not page._flac_runner.is_running(), timeout=30000)
    target = tmp_path / "Music" / "04 - Harder.flac"
    target.write_bytes(entry.files[0].read_bytes())
    move = Move("/dl/04.flac", str(target), flac={"status": "pending"})
    rename_history.add(Operation("a", "2026-12-21T10:00:00", "album", [move]))

    page._phase = "end"
    page._read_flac()

    qtbot.waitUntil(lambda: move.flac["status"] == "suspect", timeout=30000)
    assert move.flac["cutoff_hz"] == 16000
    assert not rename_history.flac_to_read()


def test_a_sort_keeps_what_the_sound_said(qtbot, tmp_path, monkeypatch, rename_history):
    from sok.core.history import current_journal
    from sok.ui.workers.batch_worker import BatchOrganizeWorker

    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound=16000)
    _read(qtbot, page, entry)
    unread = tmp_path / "dl" / "new.flac"
    unread.write_bytes(entry.files[0].read_bytes())
    album = page._media_item(entry.candidate, entry.files)

    def organize(mappings, dest_path, **_options):
        for file, _item in mappings:
            current_journal().moved(str(file), f"{dest_path}/{file.name}", None)
        return {"moved": []}

    BatchOrganizeWorker(
        [(entry.files[0], album), (unread, album)],
        str(tmp_path / "out"),
        organize,
        flac=page.flac_checks(),
    ).execute()

    first, second = rename_history.operations()[0].moves
    assert (first.flac["status"], first.flac["clue"]) == ("suspect", "cut")
    assert second.flac == {"status": "pending"}


def test_an_album_matched_at_the_end_of_a_sort_is_read_back_in_the_list(
    qtbot, tmp_path, monkeypatch
):
    gate = threading.Event()
    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound="genuine", gate=gate)
    # The album is matched at the end of a sort: only the sorted tracks are
    # read there.
    page._flac_runner.stop(cancel=True)
    page._set_phase("end")
    gate.set()
    qtbot.wait(100)
    page._refresh_previews_and_action()
    assert not page._flac_runner.is_running()

    page._back_to_idle()

    _read(qtbot, page, entry)
    assert [v and v.verdict for v in entry.copies] == ["better", "better", None]


def test_a_suspect_flac_waits_for_the_user(qtbot, tmp_path, monkeypatch):
    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound=16000)
    _read(qtbot, page, entry)

    assert [v and v.reason for v in entry.copies] == ["suspect", "suspect", None]
    data = page._row_data(entry)
    assert data.verdict == "Suspect FLAC · to pick"
    assert data.status_tone == "caution"
    assert "does not count as a better version" in page.scene_note(entry)
    table = page.copies_extra(entry)
    assert table is not None


def test_an_album_in_flac_is_a_better_version_of_the_mp3(library_page):
    page, entry = library_page

    assert [v and v.verdict for v in entry.copies] == ["better", "better", None]
    data = page._row_data(entry)
    assert data.verdict == "MP3 → FLAC · to replace"
    assert data.status_tone == "accent-text"
    # It waits for Replace: nothing is ready to sort.
    assert page._action_btn._count in (None, 0)


def test_the_scene_compares_the_album_and_counts_tracks(library_page):
    page, entry = library_page
    page._list.set_current(entry.key)
    page._show_scene(entry.key)

    table = page._scene._extra
    assert isinstance(table, CompareTable)
    assert [row[:3] for row in table._rows()][0] == ("Format", "MP3", "FLAC")
    assert not page._replace_btn.isHidden()
    _label, _path, _note, fields = page._copies_scene(entry)
    trash = dict(fields)["Goes to the trash"]
    assert trash.startswith("2 tracks · ")


def test_off_the_music_is_not_compared(qtbot, monkeypatch):
    from sok.ui.pages import music_page

    monkeypatch.setattr(music_page, "get_config_manager", lambda: FakeConfig())
    page = MusicPage()
    qtbot.addWidget(page)

    assert page.compares_copies is False


def test_the_number_of_a_track_that_stays(qtbot):
    page = MusicPage()
    qtbot.addWidget(page)

    assert page.copy_code(Path("/dl/3 - Digital Love.flac")) == "03"


def test_no_reading_starts_once_stopped(qtbot, tmp_path, monkeypatch):
    gate = threading.Event()  # never set: the reading runs until stopped
    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound="genuine", gate=gate)
    page.stop_workers()
    assert not page._flac_runner.is_running()

    entry.copies_for = ()
    page._refresh_previews_and_action()

    assert not page._flac_runner.is_running()


# ------------------------------------------------- a FLAC over another FLAC


def _two_flac(reason, verdict="better", **sides):
    """The verdict of a 24-bit, 96 kHz FLAC over the CD the library has."""
    from sok.library.better_version import Quality, Verdict

    new = Quality(
        format="flac", lossless=True, bits=24, sample_rate=96000, read_from="file"
    )
    old = replace(new, bits=16, sample_rate=44100, real_bits=16, real_rate=44100)
    real = sides.pop("real", (24, 96000))
    new = replace(new, real_bits=real[0], real_rate=real[1])
    return Verdict(verdict, reason, new, old, "/music/01.flac", **sides)


def test_the_scene_compares_two_flac_by_their_real_resolution(qtbot, tmp_path):
    from sok.ui.components.organize.copies import CompareTable, change_text

    ok = {"status": "ok"}
    better = _two_flac("real", flac=ok, old_flac=ok)
    assert change_text(better) == "16/44.1 → 24/96"
    table = CompareTable(better, str)
    qtbot.addWidget(table)
    labels = [row[0] for row in table._rows()]
    assert labels == ["Format", "Quality", "Checked", "Size"]
    assert [row[3] for row in table._rows()] == ["", "new", "new", ""]

    # A CD blown up: one more line, what its sound really has.
    fake = _two_flac("same", "not_better", real=(0, 44100), flac=ok, old_flac=ok)
    table = CompareTable(fake, str)
    qtbot.addWidget(table)
    assert table._rows()[2] == ("In reality", "16 bits · 44.1 kHz", "44.1 kHz", "")

    suspect = {"status": "suspect", "clue": "cut", "cutoff_hz": 16000}
    waits = _two_flac("old_suspect", "unsure", flac=ok, old_flac=suspect)
    table = CompareTable(waits, str)
    qtbot.addWidget(table)
    assert table._rows()[2][1:] == (
        "highs cut at 16.0 kHz",
        "nothing suspect",
        "caution-old",
    )


def test_the_scene_says_why_two_flac_wait_or_stay(qtbot, tmp_path, monkeypatch):
    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound="genuine")
    qtbot.waitUntil(lambda: not page._flac_runner.is_running(), timeout=5000)
    for verdict, said in (
        (_two_flac("old_suspect", "unsure"), "The FLAC of your library was likely"),
        (_two_flac("mixed", "unsure"), "This FLAC has more bits or more kHz"),
        (_two_flac("same", "not_better", real=(16, 44100)), "a CD saved in a bigger"),
        (_two_flac("real"), ""),
    ):
        entry.copies = [verdict, None, None]
        note = page.scene_note(entry)
        assert said in note if said else note == ""


def test_the_copy_of_the_library_is_read_too(qtbot, tmp_path, monkeypatch):
    """Two FLAC: both are read, then compared again."""
    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound="genuine")
    qtbot.waitUntil(lambda: not page._flac_runner.is_running(), timeout=5000)
    old = Path(entry.copies[0].old_path)
    flac = old.with_suffix(".flac")
    flac.write_bytes(entry.files[0].read_bytes() + b"x")
    old.unlink()
    entry.copies_for = ()
    page._refresh_previews_and_action()

    qtbot.waitUntil(lambda: bool(entry.copies[0].old_flac), timeout=5000)

    assert entry.copies[0].old_path == str(flac)
    assert entry.copies[0].reason == "same"


def test_replace_waits_for_the_sound_and_keep_stays(qtbot, tmp_path, monkeypatch):
    gate = threading.Event()
    page, entry = _album_page(qtbot, tmp_path, monkeypatch, sound="genuine", gate=gate)
    page._list.set_current(entry.key)
    page._show_scene(entry.key)
    assert entry.copies[0].reason == "checking"
    assert page._replace_btn.isHidden()
    page._keep_old()

    gate.set()
    qtbot.waitUntil(lambda: entry.copies[0].reason == "format", timeout=5000)

    assert entry.kept
    assert not page._replace_btn.isHidden()


def test_a_replace_never_becomes_a_replace_anyway():
    from sok.library import copies as rules

    better = _two_flac("real")
    left = _two_flac("same", "not_better")
    assert rules.outdated("unsure", rules.LEFT, [left])
    assert rules.outdated("better", "unsure", [_two_flac("checking", "unsure")])
    assert not rules.outdated("better", "better", [better])
    # Replace anyway, asked of a copy left, stays.
    assert not rules.outdated(rules.LEFT, rules.LEFT, [left])
