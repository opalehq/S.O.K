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
"""The subtitles put into the MKV of their video (embed_subtitles.py)."""

import json
import os
import subprocess
from collections import namedtuple
from contextlib import contextmanager
from pathlib import Path

import pytest

from sok.file_operations import embed_subtitles as module
from sok.file_operations.embed_subtitles import (
    EmbedError,
    Subtitle,
    embed_subtitles,
    remove_track,
)

SRT = "1\n00:00:01,000 --> 00:00:03,000\nÉté à la forêt, il fait très beau\n"
MINUTE = 60_000_000_000
VIDEO = {
    "tracks": [
        {"id": 0, "type": "video", "codec": "AVC"},
        {"id": 1, "type": "audio", "codec": "AAC"},
        {"id": 2, "type": "subtitles", "codec": "SubRip/SRT"},
    ],
    "attachments": [{"id": 1}],
    "chapters": [{"num_entries": 12}],
    "duration": 90 * MINUTE,
}


class FakeMkvmerge:
    """An mkvmerge whose MKV files are JSON: what --identify says of them."""

    def __init__(self):
        self.merges = []
        self.uid = 100
        self.returncode = 0
        # Changes the new MKV before it is written, or the disk meanwhile.
        self.spoil = lambda info: None

    def run(self, args, **_kwargs):
        if "--identify" in args:
            path = Path(args[-1])
            if path.suffix in (".srt", ".ass", ".vtt"):
                info = {"tracks": [{"id": 0, "type": "subtitles", "codec": "S"}]}
            elif path.suffix == ".idx":
                info = {
                    "tracks": [
                        {"id": 0, "type": "subtitles", "codec": "VobSub"},
                        {"id": 1, "type": "subtitles", "codec": "VobSub"},
                    ]
                }
            elif path.suffix == ".sub":
                info = None
            else:
                info = json.loads(path.read_text())
            answer = {
                **(info or {}),
                "container": {
                    "recognized": info is not None,
                    "supported": info is not None,
                    "type": "Matroska" if info and "duration" in info else "Other",
                    "properties": {"duration": (info or {}).get("duration")},
                },
            }
            return subprocess.CompletedProcess(args, 0, json.dumps(answer), "")
        self.merges.append(args)
        output = Path(args[3])
        removed = None
        if args[4] == "--subtitle-tracks":
            removed = int(args[5].lstrip("!"))
            args = args[:4] + args[6:]
        info = json.loads(Path(args[4]).read_text())
        info["tracks"] = [t for t in info["tracks"] if t["id"] != removed]
        for _ in range(args.count("--default-track-flag")):
            self.uid += 1
            info["tracks"].append(
                {
                    "id": len(info["tracks"]),
                    "type": "subtitles",
                    "codec": "S",
                    "properties": {"uid": self.uid},
                }
            )
        self.spoil(info)
        output.write_text(json.dumps(info))
        message = "Error: no\n" if self.returncode > 1 else ""
        return subprocess.CompletedProcess(args, self.returncode, message, "")


@pytest.fixture
def mkvmerge(monkeypatch):
    fake = FakeMkvmerge()
    monkeypatch.setattr(module, "mkvmerge_path", lambda: "mkvmerge")
    monkeypatch.setattr(subprocess, "run", fake.run)
    return fake


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "Dune (2021).mkv"
    path.write_text(json.dumps(VIDEO))
    return path


def subtitle(video, ending=".fr.srt", data=SRT.encode(), **about):
    path = video.with_name(video.stem + ending)
    path.write_bytes(data)
    return Subtitle(path, **about)


def kinds(video):
    return [track["type"] for track in json.loads(video.read_text())["tracks"]]


def options(args):
    """The options given for the subtitle, without the output and the video."""
    return dict(zip(args[5:-1:2], args[6:-1:2]))


def refused(video, subtitles, message, **more):
    """The subtitles are refused, and nothing changed on the disk."""
    before = {p.name: p.read_bytes() for p in video.parent.iterdir()}
    with pytest.raises(EmbedError, match=message):
        embed_subtitles(video, subtitles, **more)
    assert {p.name: p.read_bytes() for p in video.parent.iterdir()} == before


def test_a_subtitle_becomes_a_track(mkvmerge, video):
    french = subtitle(video, language="fr")

    embed_subtitles(video, [french])

    assert kinds(video) == ["video", "audio", "subtitles", "subtitles"]
    assert options(mkvmerge.merges[0]) == {
        "--sub-charset": "0:UTF-8",
        "--language": "0:fr",
        "--default-track-flag": "0:no",
        "--forced-display-flag": "0:no",
    }
    # Its file is left to the caller, and no temporary file stays.
    assert sorted(p.name for p in video.parent.iterdir()) == [
        "Dune (2021).fr.srt",
        "Dune (2021).mkv",
    ]


def test_several_subtitles_are_written_at_once(mkvmerge, video):
    embed_subtitles(
        video,
        [
            subtitle(video, language="fr", forced=True),
            subtitle(video, ".en.sdh.ass", language="en", hearing_impaired=True),
        ],
    )

    assert len(mkvmerge.merges) == 1
    assert kinds(video).count("subtitles") == 3
    args = mkvmerge.merges[0]
    assert args[args.index("--forced-display-flag") + 1] == "0:yes"
    assert args.count("--hearing-impaired-flag") == 1


def test_a_vobsub_keeps_its_own_languages(mkvmerge, video):
    embed_subtitles(video, [subtitle(video, ".idx", b"")])

    assert kinds(video).count("subtitles") == 3
    args = mkvmerge.merges[0]
    assert "--language" not in args and "--sub-charset" not in args
    assert "1:no" in args


@pytest.mark.parametrize(
    "data, charset",
    [
        (SRT.encode("utf-8-sig"), "UTF-8"),
        (SRT.encode("utf-16"), "UTF-8"),
        (("Plain text of a line. " * 9 + SRT).encode("cp1252"), "WINDOWS-1252"),
    ],
)
def test_the_encoding_is_given_to_mkvmerge(mkvmerge, video, data, charset):
    embed_subtitles(video, [subtitle(video, data=data)])

    assert options(mkvmerge.merges[0])["--sub-charset"] == f"0:{charset}"


@pytest.mark.parametrize(
    "data",
    [
        "1\n00:00:01,000 --> 00:00:03,000\nПривет, как дела\n".encode("cp1251"),
        # UTF-8 with a damaged letter: as Windows-1252, "Ã©" everywhere.
        ("Plain text of a line. " * 9 + SRT).encode() + b"\xe9 end",
    ],
)
def test_an_unsure_encoding_is_refused(mkvmerge, video, data):
    refused(video, [subtitle(video, data=data)], "encoding")
    assert mkvmerge.merges == []


def test_a_format_mkvmerge_does_not_read_is_refused(mkvmerge, video):
    good = subtitle(video, language="fr")
    refused(video, [good, subtitle(video, ".en.sub", b"{1}{2}Hi")], "cannot read")
    assert mkvmerge.merges == []


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda info: info["tracks"].pop(), "right tracks"),
        (lambda info: info["tracks"][1].update(codec="MP3"), "right tracks"),
        (lambda info: info.update(chapters=[]), "chapters"),
        (lambda info: info.update(attachments=[]), "attachments"),
        (lambda info: info.update(duration=80 * MINUTE), "duration"),
        # A last line long after the end of the video.
        (lambda info: info.update(duration=100 * MINUTE), "duration"),
    ],
)
def test_a_new_file_not_right_never_replaces_the_video(
    mkvmerge, video, change, message
):
    mkvmerge.spoil = change
    refused(video, [subtitle(video)], message)


def test_a_failure_of_mkvmerge_leaves_the_video(mkvmerge, video):
    mkvmerge.returncode = 2
    refused(video, [subtitle(video)], "Error: no")


def test_a_video_moved_meanwhile_does_not_come_back(mkvmerge, video, tmp_path):
    moved = tmp_path / "elsewhere.mkv"
    mkvmerge.spoil = lambda info: video.rename(moved)

    with pytest.raises(EmbedError):
        embed_subtitles(video, [subtitle(video)])

    assert not video.exists() and kinds(moved).count("subtitles") == 1
    assert not list(tmp_path.glob("*.sok-*"))


def test_a_video_written_into_meanwhile_is_kept(mkvmerge, video):
    mkvmerge.spoil = lambda info: video.write_text(json.dumps(VIDEO) + " ")

    with pytest.raises(EmbedError, match="changed"):
        embed_subtitles(video, [subtitle(video)])

    assert video.read_text() == json.dumps(VIDEO) + " "


def test_a_hard_link_is_never_written_again(mkvmerge, video, tmp_path):
    os.link(video, tmp_path / "torrent.mkv")
    refused(video, [subtitle(video)], "link")


def test_the_room_is_checked_first(mkvmerge, video, monkeypatch):
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(module.shutil, "disk_usage", lambda _: Usage(10_000, 0, 5_000))
    refused(video, [subtitle(video)], "room", margin=4_900)
    assert mkvmerge.merges == []
    embed_subtitles(video, [subtitle(video)])


def test_only_an_mkv_with_mkvmerge(mkvmerge, video, monkeypatch, tmp_path):
    other = tmp_path / "a.mp4"
    other.write_text("{}")
    refused(other, [subtitle(video)], "not an MKV")
    monkeypatch.setattr(module, "mkvmerge_path", lambda: None)
    refused(video, [subtitle(video)], "not installed")


def test_what_cannot_go_in_is_known_before_writing(mkvmerge, video):
    late = SRT.replace("00:00:03,000", "01:45:00,000").encode()
    good = subtitle(video, language="fr")
    files = [
        good,
        subtitle(video, ".en.srt", late),
        subtitle(video, ".de.srt", late.decode().encode("utf-16")),
        subtitle(video, ".es.vtt", b"WEBVTT\n\n00:01.000 --> 99:59.000\nHola\n"),
        subtitle(video, ".it.ass", b"Dialogue: 0,0:00:01.00,1:45:00.00,A,,0,0,0,,Ciao"),
        subtitle(video, ".pl.sub", b"{1}{2}Hej"),
    ]

    found, refused = module.embeddable(video, files)

    assert found == [good]
    assert len(refused) == 5 and mkvmerge.merges == []


def test_what_a_stopped_server_left_is_deleted(mkvmerge, video):
    left = video.with_name(f"{video.name}.sok-subs-12345678")
    left.write_text("half a video")

    embed_subtitles(video, [subtitle(video)])

    assert not left.exists()


def test_an_error_of_the_guard_keeps_the_video(mkvmerge, video):
    @contextmanager
    def undone():
        raise EmbedError("undone meanwhile")
        yield

    refused(video, [subtitle(video)], "undone", guard=undone())


@pytest.mark.parametrize(
    "change, there",
    [
        ({}, True),
        ({"language_ietf": "en"}, False),
        ({"tag_number_of_frames": "812"}, False),
        ({"forced_track": True}, False),
        ({"flag_hearing_impaired": True}, False),
        ({"text_subtitles": False}, False),
    ],
)
def test_a_subtitle_already_in_the_video_is_known(mkvmerge, video, change, there):
    about = {
        "language_ietf": "fr",
        "tag_number_of_frames": "1",
        "text_subtitles": True,
        **change,
    }
    info = json.loads(video.read_text())
    info["tracks"][2]["properties"] = about
    video.write_text(json.dumps(info))

    for data in (SRT.encode(), SRT.encode("utf-16")):
        file = subtitle(video, data=data, language="fr")
        assert module.already_in(video, file) is there


@pytest.mark.parametrize(
    "ids, language, there",
    [("id: es, index: 0", None, True), ("id: es, index: 0", "fr", False)]
    + [("id: es, index: 0\nid: fr, index: 1", None, False)],
)
def test_a_vobsub_already_in_the_video_is_known(mkvmerge, video, ids, language, there):
    info = json.loads(video.read_text())
    info["tracks"][2]["properties"] = {
        "language_ietf": "es",
        "tag_number_of_frames": "2",
    }
    video.write_text(json.dumps(info))
    index = f"# VobSub\n{ids}\ntimestamp: 00:00:05:000\ntimestamp: 00:01:05:000\n"

    file = subtitle(video, ".idx", index.encode(), language=language)
    assert module.already_in(video, file) is there


def test_a_track_put_in_is_taken_out_by_its_uid(mkvmerge, video):
    first, second = [], []
    embed_subtitles(video, [subtitle(video)], uids=first)
    after_first = json.loads(video.read_text())
    embed_subtitles(video, [subtitle(video, ".en.srt")], uids=second)
    assert (first, second) == ([101], [102])

    # The first one: the numbers of the others may change, not the UIDs.
    remove_track(video, first[0])

    left = json.loads(video.read_text())["tracks"]
    assert [t.get("properties", {}).get("uid") for t in left[2:]] == [None, 102]
    remove_track(video, second[0])
    assert json.loads(video.read_text())["tracks"] == after_first["tracks"][:3]
    assert not list(video.parent.glob("*.sok-subs-*"))


def test_a_track_no_longer_there_is_as_good_as_out(mkvmerge, video):
    entered = []

    @contextmanager
    def guard():
        entered.append(True)
        yield

    before = video.read_text()
    remove_track(video, 5, guard=guard())
    assert entered and not mkvmerge.merges and video.read_text() == before


@pytest.mark.parametrize("why", ["link", "room", "tracks", "gone"])
def test_a_video_that_cannot_lose_its_track_stays(
    mkvmerge, video, monkeypatch, tmp_path, why
):
    uids = []
    embed_subtitles(video, [subtitle(video)], uids=uids)
    if why == "link":
        os.link(video, tmp_path / "torrent.mkv")
    elif why == "room":
        usage = namedtuple("usage", "total used free")
        monkeypatch.setattr(module.shutil, "disk_usage", lambda _: usage(9, 9, 1))
    elif why == "tracks":
        mkvmerge.spoil = lambda info: info["tracks"].pop(1)
    else:
        video = tmp_path / "gone.mkv"
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(EmbedError):
        remove_track(video, uids[0])
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
