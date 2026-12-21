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

from sok.core.editions import edition_key, edition_of, split_edition, with_edition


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
