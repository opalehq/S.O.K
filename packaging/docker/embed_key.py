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
"""Put the OpenSubtitles key into the S.O.K Server image, while it is built.

    python embed_key.py /run/secrets/opensubtitles_key src/sok/core/constants.py

The other services take the key of each user; OpenSubtitles wants one per
application, never asked of the users. It is encrypted like the keys of the
desktop builds (scripts/build_sok.py): out of a plain reading of the image, not
secret from someone who takes it apart. Without the file, nothing changes.
"""

import sys
from pathlib import Path

from cryptography.fernet import Fernet

NAME = "OPENSUBTITLES_API_KEY"


def embed(secret: Path, constants: Path) -> bool:
    """Write the key into the Constants class; False without a key.

    Raises:
        ValueError: The class no longer has the lines this replaces.
    """
    key = secret.read_text(encoding="utf-8").strip() if secret.is_file() else ""
    if not key:
        return False
    master = Fernet.generate_key()
    source = constants.read_text(encoding="utf-8")
    for old, new in (
        ('_K: bytes = b""', f"_K: bytes = {master!r}"),
        (f'{NAME} = ""', f"{NAME} = {Fernet(master).encrypt(key.encode()).decode()!r}"),
    ):
        if source.count(old) != 1:
            raise ValueError(f"{constants}: expected one {old}")
        source = source.replace(old, new)
    constants.write_text(source, encoding="utf-8")
    return True


if __name__ == "__main__":
    done = embed(Path(sys.argv[1]), Path(sys.argv[2]))
    print("OpenSubtitles key:", "in the image" if done else "none, feature off")
