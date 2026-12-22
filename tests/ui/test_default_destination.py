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
from pathlib import Path

import pytest

from sok.core.batch import STATUS_READY, BatchMatch
from sok.file_operations import book_operations
from sok.media.books.book import Book
from sok.ui.pages import batch_page, books_page
from sok.ui.pages.books_page import BooksPage
from sok.ui.pages.games_page import GamesPage
from sok.ui.pages.movies_page import MoviesPage
from sok.ui.pages.music_page import MusicPage
from sok.ui.controllers import default_paths


class FakeConfig:
    def __init__(self, **values):
        self._values = values

    def get(self, key, default=None):
        return self._values.get(key, default)


@pytest.fixture
def config(monkeypatch):
    cfg = FakeConfig()
    monkeypatch.setattr(default_paths, "get_config_manager", lambda: cfg)
    return cfg


class TestDefaultDestination:
    def test_page_uses_default_folder_of_its_media_type(self, qtbot, tmp_path, config):
        config._values["default_music_path"] = str(tmp_path)

        page = MusicPage()
        qtbot.addWidget(page)

        assert page._dest_drop.get_path() == tmp_path

    def test_missing_folder_is_ignored(self, qtbot, tmp_path, config):
        config._values["default_books_path"] = str(tmp_path / "missing")

        page = BooksPage()
        qtbot.addWidget(page)

        assert page._dest_drop.get_path() is None

    def test_default_set_after_startup_is_applied_on_show(
        self, qtbot, tmp_path, config
    ):
        page = GamesPage()
        qtbot.addWidget(page)
        assert page._dest_drop.get_path() is None

        config._values["default_games_path"] = str(tmp_path)
        page.show()

        assert page._dest_drop.get_path() == tmp_path

    def test_user_choice_is_kept_on_show(self, qtbot, tmp_path, config):
        chosen = tmp_path / "chosen"
        chosen.mkdir()
        config._values["default_video_path"] = str(tmp_path)
        page = MoviesPage()
        qtbot.addWidget(page)

        page._dest_drop.set_path(chosen)
        page.show()

        assert page._dest_drop.get_path() == chosen


class TestComicsFolder:
    """The comics folder of the settings, and another folder picked."""

    @pytest.fixture
    def page(self, qtbot, tmp_path, config, monkeypatch):
        for name in ("Books", "Comics", "Picked", "dl"):
            (tmp_path / name).mkdir()
        config._values["default_books_path"] = str(tmp_path / "Books")
        config._values["default_comics_path"] = str(tmp_path / "Comics")
        for module in (books_page, book_operations):
            monkeypatch.setattr(module, "get_config_manager", lambda: config)
        page = BooksPage()
        qtbot.addWidget(page)
        page._search_runner.run = lambda *args, **kwargs: None
        file = tmp_path / "dl" / "Saga - T01.cbz"
        file.write_bytes(b"comic")
        page._list.add_files([file])
        found = {
            "id": f"file:{file.name}",
            "from_file": True,
            "title": "Saga",
            "authors": [],
            "series": "Saga",
            "series_number": 1,
            "series_source": "name",
        }
        page._on_batch_search_done(
            [BatchMatch([file], "Saga", None, [found], 0, STATUS_READY)]
        )
        return page

    def _pick(self, page, folder, monkeypatch):
        monkeypatch.setattr(
            batch_page.QFileDialog, "getExistingDirectory", lambda *a: str(folder)
        )
        page._choose_destination()

    def _sorted_to(self, page, tmp_path):
        """Where the scene says the comic goes, and where a sort puts it."""
        (entry,) = page._list.entries()
        item = Book("Saga", "fr", None, "")
        report = page.organize_method()(
            mappings=[(entry.files[0], item)],
            dest_path=str(page._dest_drop.get_path()),
            dry_run=True,
            progress_callback=None,
        )
        assert report["errors"] == []
        shown = Path(page.scene_destination(entry))
        return [
            path.relative_to(tmp_path).parts[0]
            for path in (shown, Path(report["moved"][0]["to"]))
        ]

    def test_comics_go_to_their_folder(self, page, tmp_path):
        assert page.comics_destination() == tmp_path / "Comics"
        assert self._sorted_to(page, tmp_path) == ["Comics", "Comics"]

    def test_a_picked_folder_takes_the_comics_too(self, page, tmp_path, monkeypatch):
        self._pick(page, tmp_path / "Picked", monkeypatch)

        assert page.comics_destination() is None
        assert self._sorted_to(page, tmp_path) == ["Picked", "Picked"]

    def test_the_usual_folder_picked_again_brings_it_back(
        self, page, tmp_path, monkeypatch
    ):
        self._pick(page, tmp_path / "Picked", monkeypatch)
        self._pick(page, tmp_path / "Books", monkeypatch)

        assert self._sorted_to(page, tmp_path) == ["Comics", "Comics"]

    def test_without_a_books_folder_the_comics_keep_theirs(
        self, page, tmp_path, config, monkeypatch
    ):
        """A folder must be picked to sort at all: it is the one of the books."""
        config._values["default_books_path"] = ""
        self._pick(page, tmp_path / "Picked", monkeypatch)

        assert page.comics_destination() == tmp_path / "Comics"
        assert self._sorted_to(page, tmp_path) == ["Comics", "Comics"]


class TestSeriesFolder:
    def test_series_go_with_the_movies_without_a_folder_of_their_own(
        self, tmp_path, config
    ):
        config._values["default_video_path"] = str(tmp_path)

        assert default_paths.default_destination("series") == tmp_path

    def test_series_folder_comes_first(self, tmp_path, config):
        series = tmp_path / "series"
        series.mkdir()
        config._values["default_video_path"] = str(tmp_path)
        config._values["default_series_path"] = str(series)

        assert default_paths.default_destination("series") == series
        assert default_paths.default_destination("video") == tmp_path
