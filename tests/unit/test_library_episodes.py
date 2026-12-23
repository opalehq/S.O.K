"""Which episode a file without "S02E05" is, and when S.O.K must not say."""

import pytest

from sok.library.episodes import place, read_number

KNOWN = {1: "Pallet Party Panic", 2: "A Scare in the Air", 3: "Poké Ball Peril"}


def placed(names, known=KNOWN, before=0, taken=(), season=2, titles=("Pokémon",)):
    found = place({n: n for n in names}, titles, season, known, before, set(taken))
    return {name: (one.episode, one.title) for name, one in found.items()}


@pytest.mark.parametrize(
    "stem, number",
    [
        ("05 - The Title", 5),
        ("05. The Title", 5),
        ("05", 5),
        ("Episode 12", 12),
        ("E05 - The Title", 5),
        ("Pokémon - 062", 62),
        ("Pokemon 05 VOSTFR", 5),
        ("[Over-Time]_Go-Busters_-_01_[A1B2C3D4]", 1),
        ("2x05 The Title", 5),
        # Another season than the folder, a recap, two episodes in one file.
        ("1x05 The Title", None),
        ("12.5 - Recap", None),
        ("01-02 - The Title", None),
        # A year, no number, two numbers.
        ("1997 - The Title", None),
        ("The Title", None),
        ("05 - Episode 12", None),
        # Two episodes in one file.
        ("E05E06", None),
        ("05 et 06", None),
        # Not an episode of the season.
        ("Pokémon - OVA - 02", None),
        ("Pokémon - NCOP - 1", None),
        ("Trailer - 2", None),
        ("Part 2 - 01", None),
        ("05 (OVA)", None),
        ("Pokémon - 05 [OVA]", None),
        ("[OVA] Pokémon - 05", None),
        ("Featurette - 2", None),
        ("Pokémon - 3rd Season - 05", None),
        ("Pokémon - 2nd Season - 05", 5),
        ("05.06", None),
        ("05 - The Finale (Part 2)", 5),
        ("Pokémon S3 - 05", None),
        ("Pokémon S2 - 05", 5),
        ("05 - The Finale Part 2", 5),
        ("05 - A Special Day", 5),
        ("2x05 - The Finale Part 2", 5),
        ("2x05-06", None),
    ],
)
def test_the_number_of_a_name(stem, number):
    assert read_number(stem, ["Pokémon", "Go-Busters"], 2) == number


def test_a_number_of_the_title_is_no_episode():
    assert read_number("24 - 05", ["24"], 2) == 5
    assert read_number("24", ["24"], 2) != 5


def test_the_titles_come_from_the_service():
    assert placed(["01. Pallet Party Panic", "02"]) == {
        "01. Pallet Party Panic": (1, "Pallet Party Panic"),
        "02": (2, "A Scare in the Air"),
    }


def test_numbers_over_the_whole_series_are_converted():
    assert placed(["Pokémon - 083", "Pokémon - 084"], before=82) == {
        "Pokémon - 083": (1, "Pallet Party Panic"),
        "Pokémon - 084": (2, "A Scare in the Air"),
    }


def test_nothing_when_the_folder_leaves_a_doubt():
    # A number the season does not have, even next to a good one.
    assert placed(["01", "09"]) == {}
    # Twice the same number.
    assert placed(["01", "Pokémon - 01"]) == {}
    # 3 is the third episode of the season, or its first over the series.
    assert placed(["03"], before=2) == {}
    # The title is the one of another episode: another order.
    assert placed(["01 - A Scare in the Air"]) == {}
    # None of the titles is known: another series, or another order.
    assert placed(["01 - Red", "02 - Green", "03 - Blue"]) == {}


def test_the_titles_settle_two_ways_to_read():
    assert placed(["03 - Pallet Party Panic"], before=2) == {
        "03 - Pallet Party Panic": (1, "Pallet Party Panic")
    }


def test_an_episode_already_there_is_not_named_twice():
    assert placed(["01", "02"], taken=[1]) == {"02": (2, "A Scare in the Air")}


def test_a_title_the_service_lacks_comes_from_the_file():
    known = {1: "Episode 1", 2: ""}
    assert placed(["01 - My Title", "02"], known=known) == {
        "01 - My Title": (1, "My Title"),
        "02": (2, ""),
    }


def test_a_part_of_a_title_is_not_another_part():
    parts = {1: "Finale Part 1", 2: "Finale Part 2", 3: "Night (1)", 4: "Night (2)"}
    assert placed(["01 - Finale Part 2"], known=parts) == {}
    assert placed(["01 - Finale II"], known={1: "Finale I", 2: "Finale II"}) == {}
    assert placed(["03 - Night (2)"], known=parts) == {}
    assert placed(["04 - Night (2)"], known=parts) == {
        "04 - Night (2)": (4, "Night (2)")
    }


def test_a_title_that_starts_with_a_number():
    known = {n: f"Title {n}" for n in range(1, 25)} | {3: "24 Hours"}
    assert placed(["24 Hours"], known=known) == {}


def test_a_lone_title_the_service_does_not_know():
    assert placed(["01 - Something Else"]) == {}
    assert placed(["01 VOSTFR"]) == {"01 VOSTFR": (1, "Pallet Party Panic")}
