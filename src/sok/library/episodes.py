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
"""Episodes whose name has no "S02E05": which episode each file is.

"Season 2/05 - The Title.mkv" says its season by its folder and its episode
by a number. The library check cannot name it alone: the number may count the
episodes over the whole series, or follow another order. The online check
gives the episodes of the season (TMDB), and place() says which one each file
is, or nothing.

A wrong name is worse than none, so a whole season folder is left as it is
when something does not add up: a number the season does not have, twice the
same number, two ways to read the numbers, or titles that are those of other
episodes. No network and no Qt here.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sok.core.batch import normalize_title
from sok.library.checks import RELEASE_WORD
from sok.library.names import RELEASE_TAG

# "The Long Night (2)": the part belongs to the title.
_PART = re.compile(r"\((\d{1,2})\)")
# "[Group]", "(1080p)", "{id}": never the number of an episode.
_ASIDE = re.compile(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}")
# "Episode 12", "Ep.12", "E12".
_EXPLICIT = re.compile(
    r"(?<![^\W_])(?:episode|épisode|episodio|episódio|folge|odcinek|серия|эпизод|ep|e)"
    r"[\s.\-]*(\d{1,4})(?!\d)",
    re.IGNORECASE,
)
# "2x05": its season must be the one of the folder.
_CROSS = re.compile(r"(?<!\w)(\d{1,2})x(\d{1,3})(?!\w)", re.IGNORECASE)
# "05 - Title", "05. Title", "05 Title", "05".
_LEADING = re.compile(r"^(\d{1,4})(?:v\d)?(?=$|[\s.\-–:])")
# "Series - 05 - Title", "Series - 05".
_DASHED = re.compile(r"(?:^|\s)[-–]\s*(\d{1,4})(?:v\d)?(?=$|\s|[.:])")
# What follows the number of "12.5" (a recap), "01-02", "E05E06" or "05 et 06"
# (two episodes).
_NOT_WHOLE = re.compile(
    r"^\s*(?:[.,+&~/\-–]|et|and|und|y|e|i|и|à|to|bis|ep)?\s*(?:e|ep)?\s*\d",
    re.IGNORECASE,
)
# Not an episode of the season, before its number or in brackets: "OVA - 02",
# "05 [OVA]".
_EXTRA = (
    r"ovas?|oads?|onas?|ncop|nced|specials?|sp[ée]cia(?:l|le|les|ux)|extras?|bonus|"
    r"trailers?|teasers?|previews?|promos?|making|featurettes?|interviews?|samples?|"
    r"deleted|scenes?|recaps?"
)
_ASIDE_EXTRA = re.compile(
    rf"[\[({{][^\])}}]*(?<!\w)(?:{_EXTRA})(?![^\W\d_])", re.IGNORECASE
)
# Before a number only, as a title may say them too: "Part 2 - 01".
_OTHER = re.compile(
    rf"(?<!\w)(?:{_EXTRA}|op|ed|openings?|endings?|sp|movies?|films?|"
    r"part|partie|teil|parte|cour|arc|vol|volume|dis[ck]|cd|dvd)(?![^\W\d_])",
    re.IGNORECASE,
)
# "Show S3 - 05", "Show 2nd Season - 05": the season before the number.
_SEASON = re.compile(
    r"(?<!\w)(?:(?:season|saison|staffel|temporada|stagione|sezon|s)[\s.]*(\d{1,2})"
    r"|(\d{1,2})(?:st|nd|rd|th|e|[èe]me|re)?\s+(?:season|saison|staffel))(?!\w)",
    re.IGNORECASE,
)
_YEAR = re.compile(r"(?:19|20)\d{2}")
# "Episode 5", "Épisode 5", "第5話": TMDB has no title.
_GENERIC = re.compile(
    r"^(?:(?:episode|épisode|episodio|episódio|folge|odcinek|серия|эпизод)\s*\d+"
    r"|\d+\.?\s*(?:episode|épisode|folge|серия|эпизод)?|第?\d+[話话集])$",
    re.IGNORECASE,
)

# How close two titles are to be the same ("Le Départ", "Le depart !").
SAME_TITLE = 0.85
_ROMAN = {"ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9}


@dataclass(frozen=True)
class Placed:
    """The episode a file is, and its title (its own when TMDB has none)."""

    season: int
    episode: int
    title: str


def read_number(stem: str, titles: Sequence[str], season: int) -> Optional[int]:
    """The number a name tells, None without one or with a doubt.

    Args:
        stem: The name of the file, without its extension.
        titles: The titles of the series: "24" is no episode of "24".
        season: The season of its folder, for "2x05".
    """
    found = _read(stem, titles, season)
    return found[0] if found else None


def _plain(text: str) -> str:
    """A text without its accents, letter for letter: the length is kept."""
    return "".join(unicodedata.normalize("NFD", letter)[0] for letter in text)


def _clean(stem: str, titles: Sequence[str]) -> str:
    """A name without its asides, its release part and its series title."""
    text = _PART.sub(r" \1 ", unicodedata.normalize("NFC", stem))
    text = _ASIDE.sub(" ", text).replace("_", " ")
    if " " not in text.strip():
        text = text.replace(".", " ")
    release = RELEASE_TAG.search(text)
    if release:
        text = text[: release.start()]
    text = re.sub(r"\s+", " ", text).strip()
    for title in sorted(titles, key=lambda one: len(one), reverse=True):
        words = re.findall(r"\w+", _plain(unicodedata.normalize("NFC", title)))
        if not words:
            continue
        prefix = re.match(
            r"\W*".join(map(re.escape, words)) + r"(?!\w)", _plain(text), re.I
        )
        if prefix and text[prefix.end() :].strip(" -–."):
            # A dash, so that "Series 05" reads like "Series - 05".
            rest = text[prefix.end() :].strip()
            return rest if rest[:1] in "-–" else f"- {rest}"
    return text


def _read(stem: str, titles: Sequence[str], season: int) -> Optional[Tuple[int, str]]:
    """The number of a name and the words after it."""
    if _ASIDE_EXTRA.search(stem.replace("_", " ")):
        return None
    text = _clean(stem, titles)
    cross = _CROSS.search(text)
    if cross:
        if int(cross.group(1)) != season or _NOT_WHOLE.match(text[cross.end() :]):
            return None
        found = {int(cross.group(2)): cross}
    else:
        found = {}
        for pattern in (_EXPLICIT, _LEADING, _DASHED):
            for match in pattern.finditer(text):
                if _NOT_WHOLE.match(text[match.end(1) :]):
                    return None
                found.setdefault(int(match.group(1)), match)
    if len(found) != 1:
        return None
    ((number, match),) = found.items()
    before = text[: match.start(match.lastindex or 1)]
    if _OTHER.search(before):
        return None
    if any(
        int(other.group(1) or other.group(2)) != season
        for other in _SEASON.finditer(before)
    ):
        return None
    if number == 0 or _YEAR.fullmatch(str(number)):
        return None
    return number, text[match.end() :]


def _without_release(text: str) -> str:
    """The words of a title before "VOSTFR", "MULTi"..."""
    found = RELEASE_WORD.search(text)
    return text[: found.start()] if found else text


def _own_titles(rests: Mapping[str, str]) -> Dict[str, str]:
    """The title each file tells after its number. Words that several files
    share ("VOSTFR") are no title."""
    rests = {path: _without_release(rest) for path, rest in rests.items()}
    words = {
        path: re.sub(r"^[\s.\-–:]+|[\s.\-–:]+$", "", rest)
        for path, rest in rests.items()
    }
    times = Counter(normalize_title(text) for text in words.values())
    return {
        path: text
        for path, text in words.items()
        if normalize_title(text)
        and not normalize_title(text).isdigit()
        and times[normalize_title(text)] == 1
    }


def _numbers(text: str) -> List[int]:
    """The numbers of a title: [2] for "Finale Part 2" and "Finale II"."""
    return [
        int(word) if word.isdecimal() else _ROMAN[word]
        for word in re.findall(r"\d+|[^\W\d_]+", text.lower())
        if word.isdecimal() or word in _ROMAN
    ]


def _exact(one: str, other: str) -> bool:
    first = normalize_title(one)
    return bool(first) and first == normalize_title(other)


def _same(one: str, other: str) -> bool:
    first, second = normalize_title(one), normalize_title(other)
    if not first or not second:
        return False
    if first == second:
        return True
    if _numbers(one) != _numbers(other):
        return False
    return SequenceMatcher(None, first, second).ratio() >= SAME_TITLE


def _told(title: str) -> bool:
    """Whether a title of the service says something: not "Episode 5"."""
    return bool(title.strip()) and not _GENERIC.match(title.strip())


def _agrees(
    numbers: Mapping[str, int], own: Mapping[str, str], known: Mapping[int, str]
) -> Tuple[bool, int]:
    """(whether the titles allow this reading, how many are the right ones).

    One title that is the one of another episode is enough to refuse it, and
    one title in three at least must be the right one."""
    right = judged = 0
    for path, title in own.items():
        expected = known.get(numbers[path], "")
        others = [t for n, t in known.items() if n != numbers[path] and _told(t)]
        if not _exact(title, expected) and any(_exact(title, t) for t in others):
            return False, right
        if not _told(expected):
            continue
        judged += 1
        if _same(title, expected):
            right += 1
        elif any(_same(title, other) for other in others):
            return False, right
    return right * 3 >= judged, right


def place(
    files: Mapping[str, str],
    titles: Sequence[str],
    season: int,
    known: Mapping[int, str],
    before: int,
    taken: Set[int],
) -> Dict[str, Placed]:
    """The episode of each file of a season folder.

    Args:
        files: The name without extension of each file, by path.
        titles: The titles of the series, as names may begin with them.
        season: The season of the folder.
        known: The title of each episode of this season, by number.
        before: How many episodes the seasons before have, for the numbers
            that count over the whole series; 0 for none.
        taken: The episodes of this season other files already are.

    Returns:
        The files placed; none at all when the folder leaves a doubt. A
        file without a number is left out.
    """
    read = {path: _read(stem, titles, season) for path, stem in files.items()}
    numbers = {path: found[0] for path, found in read.items() if found}
    if not numbers or len(set(numbers.values())) != len(numbers):
        return {}
    # "24 Hours" is the title of an episode, not the 24th.
    for path in numbers:
        name = _clean(files[path], titles).strip(" -–")
        if any(_told(title) and _same(name, title) for title in known.values()):
            return {}
    own = _own_titles({path: found[1] for path, found in read.items() if found})
    readings: List[Tuple[int, Dict[str, int]]] = []
    for shift in sorted({0, before}):
        shifted = {path: number - shift for path, number in numbers.items()}
        if not set(shifted.values()) <= set(known):
            continue
        allowed, right = _agrees(shifted, own, known)
        if allowed:
            readings.append((right, shifted))
    if not readings:
        return {}
    readings.sort(key=lambda reading: reading[0], reverse=True)
    if len(readings) > 1 and readings[0][0] == readings[1][0]:
        return {}
    placed = {}
    for path, episode in readings[0][1].items():
        if episode in taken:
            continue
        title = known[episode].strip()
        if not _told(title):
            title = own.get(path, "")
        placed[path] = Placed(season, episode, title)
    return placed
