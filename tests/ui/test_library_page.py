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
"""The library screen of the desktop app, and its words."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from sok.core import name_patterns
from sok.core.history import Move, Operation
from sok.library.store import LibraryStore
from sok.ui.pages import history_page, library_page
from sok.ui.pages import library_texts as texts
from sok.ui.pages.history_page import operation_title
from sok.ui.pages.library_page import LibraryPage

sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
from test_library_store import Fake  # noqa: E402

RESOURCES = Path(library_page.__file__).parents[2] / "resources"


@pytest.fixture(autouse=True)
def no_user_patterns(monkeypatch):
    monkeypatch.setattr(name_patterns, "user_patterns", lambda kind: [])


@pytest.fixture(autouse=True)
def english(monkeypatch):
    """The English texts, whatever the language of the settings."""

    def plural(key, n, one, other, shown=None):
        return (one if n == 1 else other).replace("{n}", shown or str(n))

    for module in (texts, history_page):
        monkeypatch.setattr(module, "tr", lambda key, default=None: default)
        monkeypatch.setattr(module, "trn", plural)


@pytest.fixture
def store(tmp_path, rename_history):
    movies = tmp_path / "Movies"
    (movies / "Dune (2021)").mkdir(parents=True)
    (movies / "Dune (2021)" / "Dune (2021).mkv").write_text("big copy")
    (movies / "Dune (2021)" / "Dune.2021.720p.mp4").write_text("x")
    (movies / "arrival.2016.1080p.mkv").write_text("arrival")
    (movies / "Old").mkdir()
    settings = {"language": "en", "default_video_path": str(movies)}
    return LibraryStore(
        tmp_path / "data", lambda: settings, services=Fake, history=rename_history
    )


def finding(kind, **values):
    base = {
        "id": "x",
        "kind": kind,
        "media_type": "movies",
        "title": "Dune (2021)",
        "folder": "/m/Dune (2021)",
        "files": [],
        "target": None,
        "details": {},
    }
    base.update(values)
    return base


def test_the_status_of_a_finding():
    dup = finding("duplicate", details={"items": [["a"], ["b"]], "keep": None})
    assert texts.status_of(dup, {}) == texts.PICK
    assert texts.status_of(dup, {"x": 1}) == texts.READY
    assert texts.status_of(finding("unidentified"), {}) == texts.IDENT
    assert texts.status_of(finding("missing_episodes"), {}) == texts.INFO
    assert texts.status_of(finding("name_format", ready=True), {}) == texts.READY
    assert texts.status_of(finding("name_format", left=True), {}) == texts.LEFT


def test_the_words_of_a_row():
    season = finding("empty_folder", folder="/tv/Lost/Season 2")
    assert texts.row_title(season) == "Lost/Season 2"
    renamed = finding(
        "name_format",
        target="/m/Arrival (2016).mkv",
        files=[{"path": "/m/arrival.2016.mkv", "size": 1}],
    )
    assert texts.row_title(renamed) == "Arrival (2016)"
    assert texts.row_sub(renamed, {}) == "was arrival.2016.mkv"
    assert texts.act_text(renamed, texts.READY) == "Rename"
    dup = finding("duplicate", details={"items": [["/m/a.mkv"], ["/m/b.mp4"]]})
    assert texts.row_sub(dup, {"x": 1}) == "keep b.mp4, the other to the trash"
    assert texts.lead_counts({texts.READY: 2, texts.INFO: 1}) == (
        "2 ready and 1 for info"
    )


def test_the_words_of_a_suspect_album(monkeypatch):
    monkeypatch.setattr(texts, "decimal", lambda value: f"{value:.1f}")
    cut = finding(
        "suspect_flac",
        media_type="music",
        details={
            "tracks": 11,
            "clue": "cut",
            "cutoff_hz": 16400,
            "suspect": [
                {"path": f"/a/0{n} - T.flac", "clue": "cut"} for n in (1, 4, 7)
            ],
        },
    )
    assert texts.status_of(cut, {}) == texts.INFO
    assert texts.row_sub(cut, {}) == "3 tracks of 11 suspect · highs cut at 16.4 kHz"
    grid = {"clue": "grid", "codec": "MP3"}
    assert texts.clue_text(grid) == "MP3 encoder traces"
    # Tracks with different clues: the row gives the count only.
    mixed = finding("suspect_flac", details={"tracks": 2, "suspect": [{"path": "a"}]})
    assert texts.row_sub(mixed, {}) == "1 track of 2 suspect"


def test_the_scene_of_a_suspect_album_and_a_suspect_copy(qtbot):
    from sok.ui.pages.library_page import LibraryScene

    scene = LibraryScene()
    qtbot.addWidget(scene)
    album = finding(
        "suspect_flac",
        media_type="music",
        folder="/music/Album",
        details={
            "tracks": 5,
            "clue": "grid",
            "codec": "MP3",
            "suspect": [
                {"path": "/music/Album/04 - T.flac", "clue": "grid", "codec": "MP3"}
            ],
        },
    )
    shown = []
    scene.reveal.connect(shown.append)
    scene.show_finding(album, {}, 30)
    dup = finding(
        "duplicate",
        media_type="music",
        files=[{"path": "/m/a.flac", "size": 2}, {"path": "/m/a.mp3", "size": 1}],
        details={
            "items": [["/m/a.flac"], ["/m/a.mp3"]],
            "keep": None,
            "suspect": {"/m/a.flac": {"clue": "cut", "cutoff_hz": 16000}},
        },
    )
    scene.show_finding(dup, {}, 30)


@pytest.fixture
def tv_store(tmp_path, rename_history):
    office = tmp_path / "TV" / "The Office" / "Season 1"
    office.mkdir(parents=True)
    (office / "The Office S01E02.mkv").write_text("office")
    settings = {"language": "en", "default_series_path": str(tmp_path / "TV")}
    return LibraryStore(
        tmp_path / "data", lambda: settings, services=Fake, history=rename_history
    )


def test_a_series_is_searched_by_hand_and_picked(qtbot, tv_store):
    asyncio.run(tv_store.check(lambda **v: None))
    page = LibraryPage(tv_store)
    qtbot.addWidget(page)
    (row,) = [r for r in page._rows if r.finding["kind"] == "unidentified"]
    page._open(row.finding["id"])
    scene = page._scene

    # One field, filled with what S.O.K read.
    (field,) = scene._fields
    assert field.text() == "The Office"
    field.setText("The Office UK")
    with qtbot.waitSignal(scene.search):
        field.returnPressed.emit()
    # The task thread ends just after its answer: a pick waits for it.
    qtbot.waitUntil(
        lambda: not scene.searching and not page._tasks.is_running(), timeout=5000
    )
    finding = next(f for f in page._findings() if f["kind"] == "unidentified")
    assert [c["id"] for c in finding["details"]["searched"]] == ["2996", "2316"]
    # The words stay while the scene is drawn again.
    assert scene._fields[0].text() == "The Office UK"

    scene.choose.emit(finding["id"], 1, True)
    qtbot.waitUntil(
        lambda: all(f["kind"] != "unidentified" for f in page._findings()),
        timeout=5000,
    )
    assert any(f["kind"] == "missing_episodes" for f in page._findings())


def test_an_album_to_identify_has_two_fields(qtbot):
    from sok.ui.pages.library_page import LibraryScene

    scene = LibraryScene()
    qtbot.addWidget(scene)
    album = finding(
        "unidentified",
        media_type="music",
        title="Air - Moon Safari (Live)",
        folder="/music/Air - Moon Safari (Live)",
        details={
            "reason": "unknown",
            "candidates": [],
            "artist": "Air",
            "album": "Moon Safari (Live)",
            "searched": [
                {"id": "1", "title": "Moon Safari", "artist": "Air", "tracks": 10}
            ],
        },
    )
    scene.show_finding(album, {}, 30)
    assert [f.text() for f in scene._fields] == ["Air", "Moon Safari (Live)"]
    scene._fields[0].setText(" ")
    with qtbot.assertNotEmitted(scene.search):
        scene._fields[1].returnPressed.emit()
    # The result found by hand is picked as such.
    from PySide6.QtCore import Qt

    from sok.ui.pages.library_page import _Pick

    scene.show()
    result = [p for p in scene.findChildren(_Pick) if p.isVisible()][-1]
    with qtbot.waitSignal(scene.choose) as picked:
        qtbot.mouseClick(result, Qt.MouseButton.LeftButton)
    assert picked.args == ["x", 0, True]


def test_the_scene_of_the_library_opens_no_window(qtbot):
    """The scene is drawn again at each step of a check: none of its parts
    may show as a window of its own, even for an instant (a white window
    flashed on Windows at each FLAC read)."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QWidget

    from sok.ui.pages.library_page import LibraryScene

    scene = LibraryScene()
    qtbot.addWidget(scene)
    scene.show()
    windows = []

    class Spy(QObject):
        def eventFilter(self, obj, event):  # noqa: N802 - Qt API
            if (
                event.type() == QEvent.Type.Show
                and isinstance(obj, QWidget)
                and obj.isWindow()
                and obj is not scene
            ):
                windows.append(type(obj).__name__)
            return False

    spy = Spy()
    QApplication.instance().installEventFilter(spy)
    try:
        for done in range(3):
            scene.show_library({"tracks": 10 + done}, [], "12 files", True)
    finally:
        QApplication.instance().removeEventFilter(spy)
    assert windows == []


def test_a_partial_check_says_why():
    report = {
        "roots": [{"path": "/gone", "available": False}],
        "online": {"tv": "quota", "music": "done"},
    }
    found = texts.warnings_of(report, {"tv": "TV Shows"})
    assert len(found) == 2
    assert "/gone" in found[0]
    assert found[1].startswith("TV Shows:")


def test_the_page_before_any_check(qtbot, store):
    page = LibraryPage(store)
    qtbot.addWidget(page)
    assert page._stack.currentIndex() == 0


def test_the_page_shows_the_report_and_fixes(qtbot, store, tmp_path):
    asyncio.run(store.check(lambda **v: None))
    page = LibraryPage(store)
    qtbot.addWidget(page)

    kinds = {row.finding["kind"]: row for row in page._rows}
    assert {"duplicate", "name_format", "empty_folder"} <= set(kinds)
    # S.O.K cannot tell the best copy: the user picks it.
    duplicate = kinds["duplicate"].finding
    assert kinds["duplicate"].status == texts.PICK
    page._set_keep(duplicate["id"], 0)
    kinds = {row.finding["kind"]: row for row in page._rows}
    assert kinds["duplicate"].status == texts.READY
    assert page._fix_btn.isEnabled()

    page.fix()
    qtbot.waitUntil(lambda: page._done is not None, timeout=5000)

    movies = tmp_path / "Movies"
    assert (movies / "Arrival (2016).mkv").exists()
    assert not (movies / "Old").exists()
    (operation,) = store._history.operations()
    assert operation.kind == "library"
    assert page._history_btn.isVisibleTo(page)


@pytest.mark.parametrize(("language", "colon"), [("fr", " : "), ("en", ": ")])
def test_an_item_left_reads_in_the_language(
    qtbot, store, tmp_path, monkeypatch, language, colon
):
    """French puts a space before the colon, English does not."""
    words = json.loads(
        (RESOURCES / "i18n" / f"{language}.json").read_text(encoding="utf-8")
    )
    for module in (texts, library_page):
        monkeypatch.setattr(
            module, "tr", lambda key, default=None: words.get(key, default)
        )
    asyncio.run(store.check(lambda **v: None))
    page = LibraryPage(store)
    qtbot.addWidget(page)
    # Another file takes the name in the meantime.
    (tmp_path / "Movies" / "Arrival (2016).mkv").write_text("other")

    page.fix()
    qtbot.waitUntil(lambda: page._done is not None, timeout=5000)

    assert page._done["left"]
    reason = words["web_library_left_occupied"]
    assert f"{colon}{reason}." in page._lead.text()


def test_the_history_names_a_fix_of_the_library():
    fix = Operation(
        id="a",
        date="2026-12-03T20:00:00",
        kind="library",
        moves=[Move("/m/a.mkv", "/m/A (2001).mkv")],
    )
    assert operation_title(fix) == "1 file fixed in the library"
    folders = Operation(
        id="b",
        date="2026-12-03T20:00:00",
        kind="library",
        moves=[],
        removed_folders=["/m/Old", "/m/Older"],
    )
    assert operation_title(folders) == "2 empty folders removed"
