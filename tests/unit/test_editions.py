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
import pytest

from sok.core.editions import (
    edition_key,
    edition_of,
    part_of,
    split_edition,
    split_part,
    with_edition,
    with_part,
)


@pytest.mark.parametrize(
    "stem, edition",
    [
        ("Star Trek II The Wrath of Khan (1982) Directors Cut", "Director's Cut"),
        ("Blade.Runner.1982.The.Final.Cut.1080p", "Final Cut"),
        ("Aliens.1986.Special.Edition.BluRay", "Special Edition"),
        ("The Godfather Part III (1990) Coda Cut", "Coda Cut"),
        ("Dune (2021) IMAX", "IMAX"),
        ("Heat.1995.EXTENDED.1080p", "Extended"),
        ("Alien (1979) Theatrical Cut", "Theatrical"),
        ("LOTR.2001.Extended.Edition.2160p", "Extended"),
        ("Heat (1995)", None),
        # "DC" is also a release group: no edition.
        ("Movie.2010.1080p.BluRay.x264-DC", None),
        ("The Final Cut (2004)", None),
        ("Extended Stay", None),
        ("Blade Runner 2049 (2017) 2160p", None),
    ],
)
def test_edition_of(stem, edition):
    assert edition_of(stem) == edition


def test_edition_key_ignores_spelling():
    assert edition_key("Director's Cut") == edition_key("Directors Cut")
    assert edition_key(None) == ""


def test_with_edition():
    assert with_edition("Heat (1995).mkv", "Director's Cut") == (
        "Heat (1995) - Director's Cut.mkv"
    )
    assert with_edition("Heat (1995) - IMAX.mkv", "IMAX") == "Heat (1995) - IMAX.mkv"
    assert with_edition("Heat (1995).mkv", None) == "Heat (1995).mkv"
    assert with_edition("", "IMAX") == ""


def test_split_edition():
    assert split_edition("Heat (1995) - Director's Cut") == (
        "Heat (1995)",
        "Director's Cut",
    )
    # Not written by S.O.K: the stem stays whole.
    assert split_edition("Heat (1995) Directors Cut") == (
        "Heat (1995) Directors Cut",
        None,
    )
    assert split_edition("Mission - Impossible (1996)") == (
        "Mission - Impossible (1996)",
        None,
    )


@pytest.mark.parametrize(
    "stem, part",
    [
        ("Dune.2021.DVDRip.XviD.CD1", "cd1"),
        ("Dune (2021) - cd2", "cd2"),
        ("Dune (2021) Disc 02", "disc2"),
        ("Dune.2021.disk3", "disc3"),
        ("Dune (2021) - Part 2", "part2"),
        ("Dune.2021.pt1.DVDRip", "part1"),
        ("Dune DVDRip XviD-CD1", "cd1"),
        ("Dune.CD2.2021", "cd2"),
        # A title, a language, sound channels: no part.
        ("Dune Part 2 (2024)", None),
        ("The Godfather Part III (1990)", None),
        ("Dune Part 2", None),
        ("Dune.2021.PT.10bit.1080p", None),
        ("Dune.2021.Part.10bit", None),
        ("Dune.2021.CD0", None),
        ("Dune (2021)", None),
    ],
)
def test_part_of(stem, part):
    assert part_of(stem) == part


def test_with_part_and_split_part():
    assert with_part("Heat (1995).avi", "cd1") == "Heat (1995) - cd1.avi"
    assert with_part("Heat (1995) - cd1.avi", "cd1") == "Heat (1995) - cd1.avi"
    assert with_part("Heat (1995).avi", None) == "Heat (1995).avi"
    assert with_part("", "cd1") == ""
    assert split_part("Heat (1995) - IMAX - cd1") == ("Heat (1995) - IMAX", "cd1")
    assert split_part("Heat (1995) CD1") == ("Heat (1995) CD1", None)
