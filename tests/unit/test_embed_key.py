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
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packaging" / "docker"))

from embed_key import embed  # noqa: E402


@pytest.fixture
def constants(tmp_path):
    copy = tmp_path / "constants.py"
    shutil.copy(ROOT / "src/sok/core/constants.py", copy)
    return copy


def read(constants):
    space = {}
    exec(constants.read_text(encoding="utf-8"), space)
    return space["Constants"]


def test_the_key_is_encrypted_and_alone(tmp_path, constants):
    secret = tmp_path / "secret"
    secret.write_text("the-key\n", encoding="utf-8")

    assert embed(secret, constants)

    assert "the-key" not in constants.read_text(encoding="utf-8")
    assert read(constants).get("OPENSUBTITLES_API_KEY") == "the-key"
    assert read(constants).get("API_KEY_TMDB_V4") is None


def test_without_a_key_nothing_changes(tmp_path, constants):
    before = constants.read_bytes()
    (tmp_path / "empty").write_text("\n", encoding="utf-8")

    assert not embed(tmp_path / "missing", constants)
    assert not embed(tmp_path / "empty", constants)

    assert constants.read_bytes() == before


def test_a_class_that_changed_stops_the_build(tmp_path, constants):
    secret = tmp_path / "secret"
    secret.write_text("the-key", encoding="utf-8")
    constants.write_text("class Constants:\n    pass\n", encoding="utf-8")

    with pytest.raises(ValueError):
        embed(secret, constants)
