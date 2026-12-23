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
"""Files of the library renamed by hand (sok.library.by_hand)."""

import os

import pytest

from sok.core.history import HistoryStore
from sok.library import by_hand
from sok.library.by_hand import rename_by_hand


@pytest.fixture
def store(tmp_path):
    return HistoryStore(tmp_path / "history.json")


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "Worlds" / "Saison 8 (2018)"
    folder.mkdir(parents=True)
    return folder


def write(folder, *names):
    """Files that hold their own first name."""
    for name in names:
        (folder / name).write_text(name)


def held(folder):
    return {path.name: path.read_text() for path in folder.iterdir()}


def rename(folder, names, store, media=None):
    media = media or [p for p in folder.iterdir() if p.suffix in (".mkv", ".mp4")]
    return rename_by_hand(
        {str(folder / old): new for old, new in names.items()},
        [str(path) for path in media],
        store,
    )


def by_name(problems):
    return {os.path.basename(path): code for path, code in problems.items()}


def test_a_file_keeps_its_extension_and_takes_its_subtitles(folder, store):
    write(folder, "KT vs TL.mkv", "KT vs TL.fr.srt", "KT vs TL.nfo", "EDG vs MAD.mkv")
    before = held(folder)

    result = rename(folder, {"KT vs TL.mkv": " S08E01 KT vs TL "}, store)

    assert not result.problems
    assert result.renamed == {
        str(folder / "KT vs TL.mkv"): str(folder / "S08E01 KT vs TL.mkv")
    }
    assert held(folder) == {
        "S08E01 KT vs TL.mkv": "KT vs TL.mkv",
        "S08E01 KT vs TL.fr.srt": "KT vs TL.fr.srt",
        "S08E01 KT vs TL.nfo": "KT vs TL.nfo",
        "EDG vs MAD.mkv": "EDG vs MAD.mkv",
    }
    operation = store.get(result.operation_id)
    assert operation.kind == by_hand.BY_HAND_KIND
    assert not store.undo(result.operation_id).skipped
    assert held(folder) == before


@pytest.mark.parametrize(
    "name, code",
    [
        ("  ", by_hand.EMPTY),
        ("KT: Game 1", by_hand.FORBIDDEN),
        ("../KT", by_hand.FORBIDDEN),
        ("a\\b", by_hand.FORBIDDEN),
        ("two\nlines", by_hand.FORBIDDEN),
        (".hidden", by_hand.FORBIDDEN),
        ("é" * 126, by_hand.TOO_LONG),
        ("C", by_hand.TAKEN),
        ("c", by_hand.TAKEN),
    ],
)
def test_one_wrong_name_renames_nothing(folder, store, name, code):
    write(folder, "A.mkv", "B.mkv", "C.mkv", "c.mkv")
    before = held(folder)

    result = rename(folder, {"A.mkv": name, "B.mkv": "Good"}, store)

    assert by_name(result.problems) == {"A.mkv": code}
    assert result.operation_id is None and not result.renamed
    assert held(folder) == before
    assert not store.operations()


def test_two_files_cannot_have_one_name(folder, store):
    write(folder, "A.mkv", "B.mkv", "C.mp4")
    result = rename(folder, {"A.mkv": "Same", "B.mkv": "same", "C.mp4": "Same"}, store)
    assert by_name(result.problems) == {
        "A.mkv": by_hand.SAME_NAME,
        "B.mkv": by_hand.SAME_NAME,
    }


def test_the_place_of_a_subtitle_must_be_free_too(folder, store):
    write(folder, "A.mkv", "A.fr.srt", "B.fr.srt")
    result = rename(folder, {"A.mkv": "B"}, store)
    assert by_name(result.problems) == {"A.mkv": by_hand.TAKEN}
    assert held(folder)["B.fr.srt"] == "B.fr.srt"


def test_a_file_gone_is_told(folder, store):
    write(folder, "A.mkv")
    result = rename(folder, {"Gone.mkv": "B", "A.mkv": "C"}, store)
    assert by_name(result.problems) == {"Gone.mkv": by_hand.GONE}
    assert held(folder) == {"A.mkv": "A.mkv"}


def test_a_name_that_does_not_change_is_no_rename(folder, store):
    write(folder, "A.mkv")
    result = rename(folder, {"A.mkv": "A"}, store)
    assert not result.renamed and not result.problems and not store.operations()


@pytest.mark.parametrize("backwards", [False, True])
def test_numbers_are_shifted_by_one(folder, store, backwards):
    files = [f"E0{n}.mkv" for n in range(1, 6)]
    write(folder, *files, "E01.srt")
    before = held(folder)
    order = reversed(range(1, 6)) if backwards else range(1, 6)

    result = rename(folder, {f"E0{n}.mkv": f"E0{n + 1}" for n in order}, store)

    assert not result.problems and len(result.renamed) == 5
    assert held(folder) == {
        **{f"E0{n + 1}.mkv": f"E0{n}.mkv" for n in range(1, 6)},
        "E02.srt": "E01.srt",
    }
    assert not store.undo(result.operation_id).skipped
    assert held(folder) == before


def test_files_exchange_their_names_with_their_subtitles(folder, store):
    write(folder, "1.mkv", "2.mkv", "3.mkv", "4.mkv", "5.mkv")
    write(folder, "1.fr.srt", "2.fr.srt")
    before = held(folder)
    circle = {"1.mkv": "2", "2.mkv": "1", "3.mkv": "4", "4.mkv": "5", "5.mkv": "3"}

    result = rename(folder, circle, store)

    assert not result.problems and len(result.renamed) == 5
    assert held(folder) == {
        **{f"{new}.mkv": old for old, new in circle.items()},
        "2.fr.srt": "1.fr.srt",
        "1.fr.srt": "2.fr.srt",
    }
    # The history survives a restart, and names no file that stepped aside.
    again = HistoryStore(store.path)
    moves = again.get(result.operation_id).moves
    assert not any("sok-rename" in move.source + move.target for move in moves)
    assert not again.undo(result.operation_id).skipped
    assert held(folder) == before
    assert again.get(result.operation_id).undone


def test_undoing_an_exchange_never_overwrites(folder, store):
    write(folder, "1.mkv", "2.mkv")
    result = rename(folder, {"1.mkv": "2", "2.mkv": "1"}, store)
    (folder / "2.mkv").rename(folder / "elsewhere.mkv")  # it was 1.mkv
    write(folder, "2.mkv")

    store.undo(result.operation_id)

    # Every file is still there, whatever could go back.
    assert sorted(held(folder).values()) == ["1.mkv", "2.mkv", "2.mkv"]


def test_undoing_one_file_of_an_exchange_leaves_it(folder, store):
    write(folder, "1.mkv", "2.mkv")
    result = rename(folder, {"1.mkv": "2", "2.mkv": "1"}, store)
    after = held(folder)
    for index in (0, 1):
        assert store.undo(result.operation_id, index).skipped
        assert held(folder) == after
    assert not store.undo(result.operation_id).skipped
    assert held(folder) == {"1.mkv": "1.mkv", "2.mkv": "2.mkv"}


def test_capitals_alone_can_change(folder, store):
    write(folder, "worlds.mkv")
    result = rename(folder, {"worlds.mkv": "Worlds"}, store)
    assert not result.problems
    assert held(folder) == {"Worlds.mkv": "worlds.mkv"}
    assert not store.undo(result.operation_id).skipped
    assert held(folder) == {"worlds.mkv": "worlds.mkv"}


def test_a_subtitle_goes_with_its_own_video(folder, store):
    write(folder, "Heat.mkv", "Heat.part 2.mkv", "Heat.srt", "Heat.part 2.srt")
    rename(folder, {"Heat.mkv": "New"}, store)
    assert set(held(folder)) == {
        "New.mkv",
        "New.srt",
        "Heat.part 2.mkv",
        "Heat.part 2.srt",
    }


def test_another_video_of_the_same_name_stays(folder, store):
    write(folder, "Heat.mkv", "Heat.mp4", "Heat.srt")
    rename(folder, {"Heat.mkv": "New"}, store)
    assert set(held(folder)) == {"New.mkv", "Heat.mp4", "Heat.srt"}


def test_a_refused_file_stays_and_the_others_go(folder, store, monkeypatch):
    write(folder, "A.mkv", "B.mkv", "C.mkv")
    real = os.rename

    def refuse(source, target):
        if os.path.basename(source) == "A.mkv":
            raise PermissionError("no")
        real(source, target)

    monkeypatch.setattr(by_hand.os, "rename", refuse)
    # B waits for the place of A, which never gets free.
    result = rename(folder, {"A.mkv": "X", "B.mkv": "A", "C.mkv": "Z"}, store)

    assert by_name(result.problems) == {
        "A.mkv": by_hand.FAILED,
        "B.mkv": by_hand.TAKEN,
    }
    assert held(folder) == {"A.mkv": "A.mkv", "B.mkv": "B.mkv", "Z.mkv": "C.mkv"}
    assert len(store.get(result.operation_id).moves) == 1


def test_an_exchange_refused_half_way_loses_nothing(folder, store, monkeypatch):
    write(folder, "1.mkv", "2.mkv")
    real = os.rename

    def refuse(source, target):
        if os.path.basename(source) == "2.mkv":
            raise PermissionError("no")
        real(source, target)

    monkeypatch.setattr(by_hand.os, "rename", refuse)
    result = rename(folder, {"1.mkv": "2", "2.mkv": "1"}, store)

    assert result.problems and not result.renamed
    assert held(folder) == {"1.mkv": "1.mkv", "2.mkv": "2.mkv"}
