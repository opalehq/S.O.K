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
"""The edition of a movie: "Director's Cut", "Theatrical", "Extended"... and
its parts: "CD1", "Part 2".

Two editions of one movie are two movies to keep, not a duplicate, and a
sorted movie keeps its edition after the name of its format:
"Star Trek II The Wrath of Khan (1982) - Director's Cut.mkv". Jellyfin, Plex
and Kodi read " - <edition>" as a version of the same movie.

An edition is read only after the year of the name: before it, the words
belong to the title ("The Final Cut (2004)" is a movie, not an edition).

A movie split into several files keeps the part of each file at the very end
of its name, "Dune (2021) - Director's Cut - cd1.mkv": Jellyfin and Plex then
play the parts as one movie.
"""

import re
from typing import Optional, Tuple

# The year that ends the title: "(1982)", ".1982.", " 1982 ".
_YEAR = re.compile(r"(?<![0-9])(?:19|20)\d{2}(?![0-9])")

_SEP = r"[\s._\-]+"
# "<word> Cut" or "<word> Edition": "Director's Cut", "Coda Cut", "Ultimate
# Edition"; then the words that are an edition alone.
_EDITION = re.compile(
    r"(?<![a-z0-9])(?:"
    r"(?P<named>(?:director'?s|directors|producer'?s|producers|final|coda|ultimate|"
    r"rogue|special|collector'?s|collectors|anniversary|international|"
    r"theatrical|extended)" + _SEP + r"(?:cut|edition|version))"
    r"|(?P<alone>theatrical|extended|unrated|uncut|imax|remastered)"
    r")(?![a-z0-9])",
    re.IGNORECASE,
)

# "CD1", "Disc 2": a part of a movie wherever it is. "Part 2" is one only after
# the year ("Dune Part 2 (2024)" is a title), and "pt" only with its number
# ("PT.10bit" is a language and a quality).
_DISC = re.compile(
    r"(?<![a-z0-9])(?P<word>cd|dis[ck])[\s._\-]*(?P<number>\d{1,2})(?![0-9])",
    re.IGNORECASE,
)
_PART = re.compile(
    r"(?<![a-z0-9])(?P<word>part[\s._\-]*|pt)(?P<number>\d{1,2})(?![a-z0-9])",
    re.IGNORECASE,
)
_WRITTEN_PART = re.compile(r" - (?P<part>(?:cd|disc|part)[1-9]\d?)$")

# How a word is written in an edition: the apostrophe of "Director's".
_WORDS = {
    "directors": "Director's",
    "director's": "Director's",
    "producers": "Producer's",
    "producer's": "Producer's",
    "collectors": "Collector's",
    "collector's": "Collector's",
    "imax": "IMAX",
}


def _label(text: str) -> str:
    """ "directors.cut" is "Director's Cut", "imax" is "IMAX"; "Theatrical
    Cut" and "Extended Edition" are "Theatrical" and "Extended", one edition
    whatever word follows."""
    words = re.split(_SEP, text.strip())
    if words[0].lower() in ("theatrical", "extended"):
        words = words[:1]
    return " ".join(_WORDS.get(word.lower(), word.capitalize()) for word in words)


def edition_of(stem: str) -> Optional[str]:
    """The edition a movie name tells after its year, as it is written in a
    name ("Director's Cut"), or None.
    """
    year = None
    for year in _YEAR.finditer(stem):
        pass
    if year is None:
        return None
    found = _EDITION.search(stem, year.end())
    return _label(found.group(0)) if found else None


def edition_key(edition: Optional[str]) -> str:
    """What two editions compare by: "Director's Cut" and "Directors Cut"
    are one edition."""
    return re.sub(r"[^a-z0-9]", "", (edition or "").lower())


def with_edition(name: str, edition: Optional[str]) -> str:
    """ "Heat (1995).mkv" with "Director's Cut" is "Heat (1995) - Director's
    Cut.mkv". A name that already ends with it is left as it is."""
    if not edition or not name:
        return name
    stem, dot, extension = name.rpartition(".")
    if not dot:
        stem, extension = name, ""
    if stem.endswith(f" - {edition}"):
        return name
    return f"{stem} - {edition}" + (f".{extension}" if dot else "")


def split_edition(stem: str) -> Tuple[str, Optional[str]]:
    """A stem written by S.O.K with its edition, "Heat (1995) - Director's
    Cut", is "Heat (1995)" and the edition; any other stem is left whole."""
    head, dash, tail = stem.rpartition(" - ")
    if dash and _YEAR.search(head):
        edition = edition_of(f"{head} {tail}")
        if edition and _label(tail) == edition:
            return head, edition
    return stem, None


def part_of(stem: str) -> Optional[str]:
    """The part a movie name tells, as it is written in a name ("cd1",
    "disc2", "part3"), or None."""
    found = _DISC.search(stem)
    if found is None:
        years = list(_YEAR.finditer(stem))
        found = _PART.search(stem, years[-1].end()) if years else None
    if found is None or not int(found.group("number")):
        return None
    word = found.group("word").lower()
    kind = "cd" if word == "cd" else "disc" if word.startswith("dis") else "part"
    return f"{kind}{int(found.group('number'))}"


def with_part(name: str, part: Optional[str]) -> str:
    """ "Heat (1995).mkv" with "cd1" is "Heat (1995) - cd1.mkv". A name that
    already ends with it is left as it is."""
    if not part or not name:
        return name
    stem, dot, extension = name.rpartition(".")
    if not dot:
        stem, extension = name, ""
    if stem.endswith(f" - {part}"):
        return name
    return f"{stem} - {part}" + (f".{extension}" if dot else "")


def split_part(stem: str) -> Tuple[str, Optional[str]]:
    """A stem written by S.O.K with its part, "Heat (1995) - cd1", is "Heat
    (1995)" and the part; any other stem is left whole."""
    found = _WRITTEN_PART.search(stem)
    return (stem[: found.start()], found.group("part")) if found else (stem, None)
