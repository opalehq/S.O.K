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
"""Two files of one operation never get the same name, whatever the settings."""

import pytest

from sok.core.history import record
from sok.file_operations import organize, video_operations
from sok.file_operations.organize import SAME_NAME_IN_BATCH, FileListOrganizerMixin
from sok.file_operations.video_operations import VideoFileOperations
from sok.media.video.movie import Movie


class Config:
    def __init__(self, mode):
        # Neither "Skip duplicates" nor the backup: nothing else protects.
        self._values = {"file_mode": mode, "log_operations": False}

    def get(self, key, default=None):
        return self._values.get(key, default)


@pytest.fixture(params=["move", "copy"])
def folders(request, tmp_path, monkeypatch):
    for module in (video_operations, organize):
        monkeypatch.setattr(module, "get_config_manager", lambda: Config(request.param))
    for name in ("downloads", "movies"):
        (tmp_path / name).mkdir()
    return tmp_path / "downloads", tmp_path / "movies"


def files(folder, *names):
    for name in names:
        (folder / name).write_text(name)
    return [folder / name for name in names]


def dune():
    movie = Movie("Dune", "en", None)
    movie.title, movie.year = "Dune", 2021
    return movie


def contents(folder):
    return {p.name: p.read_text() for p in folder.rglob("*") if p.is_file()}


def sort(paths, target, **options):
    return VideoFileOperations().organize_movies_batch(
        [(path, dune()) for path in paths], str(target), **options
    )


def test_the_parts_of_a_movie_are_all_sorted(folders):
    downloads, movies = folders
    names = [f"Dune.2021.DVDRip.XviD.CD{n}.avi" for n in (1, 2, 3)]
    paths = files(downloads, *names)
    (downloads / "Dune.2021.DVDRip.XviD.CD2.fr.srt").write_text("2")

    report = sort(paths, movies)

    assert report["total_moved"] == 3 and report["skipped"] == []
    assert contents(movies) == {
        "Dune (2021) - cd1.avi": names[0],
        "Dune (2021) - cd2.avi": names[1],
        "Dune (2021) - cd2.fr.srt": "2",
        "Dune (2021) - cd3.avi": names[2],
    }


@pytest.mark.parametrize("dry_run", [False, True])
def test_a_second_file_of_the_same_name_stays(folders, dry_run):
    downloads, movies = folders
    paths = files(downloads, "Dune.2021.720p.mkv", "Dune.2021.1080p.mkv")

    report = sort(paths, movies, dry_run=dry_run)

    assert report["total_moved"] == 1
    assert report["skipped"] == [{"file": str(paths[1]), "reason": SAME_NAME_IN_BATCH}]
    assert paths[1].exists()
    if not dry_run:
        assert contents(movies) == {"Dune (2021).mkv": "Dune.2021.720p.mkv"}


def test_two_batches_of_one_operation_do_not_share_a_name(folders):
    downloads, movies = folders
    paths = files(downloads, "Dune.2021.720p.mkv", "Dune.2021.1080p.mkv")

    with record("movie"):
        sort(paths[:1], movies)
        report = sort(paths[1:], movies)

    assert report["skipped"][0]["file"] == str(paths[1])
    assert contents(movies) == {"Dune (2021).mkv": "Dune.2021.720p.mkv"}


class SameName(FileListOrganizerMixin):
    def generate_new_filename(self, media_item, filename):
        # One file on a disk of macOS or Windows.
        return "Track.mp3" if filename.startswith("a") else "track.mp3"


@pytest.mark.parametrize("item", [None, dune()], ids=["no-item", "item"])
def test_the_other_media_are_protected_too(folders, item):
    downloads, movies = folders
    paths = files(downloads, "a.mp3", "b.mp3")

    report = SameName().organize_files_list(paths, str(movies), item)

    assert report["total_moved"] == 1 and paths[1].exists()
    assert list(contents(movies).values()) == ["a.mp3"]
