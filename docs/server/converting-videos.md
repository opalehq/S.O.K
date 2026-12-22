---
title: Converting videos
description:
  Hand the videos S.O.K Server has sorted to Unmanic or Tdarr, which convert
  them to HEVC, AV1 or 10-bit.
---

S.O.K does not convert videos to another codec: it takes hours, a graphics
card and settings of its own, which [Unmanic](https://github.com/Unmanic/unmanic)
and [Tdarr](https://home.tdarr.io) already have. S.O.K Server can give them
each movie and episode as soon as it is sorted, with the script of
`SOK_AFTER_RENAME` (see [Notifications](/server/overview/#notifications)).

The webhook of S.O.K does not fit here: it sends its own JSON, which neither
tool reads.

## Before you start

- **Both see the same files.** The converter must have your library, with
  write access. When its path differs from the one S.O.K sees
  (`/media/films` here, `/library/films` there), fill `PATHS` in the script.
- **The library exists in the converter**, with what to convert and how: S.O.K
  only says which file is new.
- **Hard links.** A conversion writes a new file. A video sorted as a hard link
  no longer shares its space with the download: until the download is
  deleted, the disk holds both.
- **Undo.** The History finds files by their name: a converted video whose
  extension changed (`.avi` to `.mkv`) is not found any more, and one that kept
  it may be refused, or go back converted. In move mode the original is gone:
  try with one file first.

## The script

Save it as `convert.py` in a folder S.O.K Server sees (in Docker, a mounted
volume), readable by the user of `PUID`. It only needs Python, which the
image has.

```python title="convert.py"
"""Give the videos S.O.K Server has just sorted to Unmanic or Tdarr."""

import json
import os
import sys
import urllib.error
import urllib.request

TOOL = os.environ.get("CONVERT_TOOL", "unmanic")  # or "tdarr"
URL = os.environ.get("CONVERT_URL", "http://unmanic:8888").rstrip("/")
# Unmanic: the number of the library. Tdarr: its id.
LIBRARY = os.environ.get("CONVERT_LIBRARY", "1")
API_KEY = os.environ.get("CONVERT_API_KEY", "")  # Tdarr
# The start of a path for S.O.K, and the same folder for the converter.
PATHS = {
    # "/media/films": "/library/films",
}
VIDEOS = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".webm")


def post(path, body):
    """Send a request; the error of the converter, or None."""
    request = urllib.request.Request(
        URL + path,
        json.dumps(body).encode(),
        {"Content-Type": "application/json", "x-api-key": API_KEY},
    )
    try:
        with urllib.request.urlopen(request, timeout=30):
            pass
    except urllib.error.HTTPError as error:
        answer = error.read().decode(errors="replace")
        # Unmanic already has this file in its queue.
        if "already exists" not in answer:
            return f"{TOOL}: {error.code} {answer[:200]}"
    except OSError as error:
        raise SystemExit(f"{TOOL}: {error}") from None
    return None


def seen_by_converter(path):
    for ours, theirs in PATHS.items():
        if path.startswith(ours.rstrip("/") + "/"):
            return theirs.rstrip("/") + path[len(ours.rstrip("/")) :]
    return path


event = json.load(sys.stdin)
# After the quiet hours, several events come as one summary.
files = [
    seen_by_converter(file["to"])
    for one in event.get("events", [event])
    if one["event"] == "renamed" and one.get("media_type") in ("movies", "tv")
    for file in one["files"]
    if file["to"].lower().endswith(VIDEOS)
]
errors = []
if files and TOOL == "tdarr":
    scan = {"dbID": LIBRARY, "arrayOrPath": files, "mode": "scanFolderWatcher"}
    errors.append(post("/api/v2/scan-files", {"data": {"scanConfig": scan}}))
elif files:
    for path in files:
        task = {"path": path, "library_id": int(LIBRARY), "type": "local"}
        errors.append(post("/unmanic/api/v2/pending/create", task))
if any(errors):
    raise SystemExit(" ".join(error for error in errors if error))
```

Then give S.O.K Server the command and the address of the converter:

```yaml title="docker-compose.yml"
environment:
  SOK_AFTER_RENAME: python3 /config/convert.py
  CONVERT_TOOL: unmanic
  CONVERT_URL: http://unmanic:8888
  CONVERT_LIBRARY: "1"
```

For Tdarr:

```yaml title="docker-compose.yml"
environment:
  SOK_AFTER_RENAME: python3 /config/convert.py
  CONVERT_TOOL: tdarr
  CONVERT_URL: http://tdarr:8266
  CONVERT_LIBRARY: the id of the library
  CONVERT_API_KEY: tapi_...
```

- **Unmanic**: `GET /unmanic/api/v2/settings/libraries` lists the libraries and
  their numbers. A path Unmanic does not see is refused, and the log of S.O.K
  Server says so.
- **Tdarr**: the address is the one of the server (port 8266), not of its web
  page (8265). Recent versions ask for an API key. Tdarr answers `OK` even when
  the library id is wrong: check that the file shows up in the library.

## Try it

The test of the script in the settings sends an event without any file: it only
proves that the script runs. Sort one video, then look at the queue of the
converter.

Tried with Unmanic 0.4.1 and Tdarr 3.14.00 for the hand-off, up to the file being
in Unmanic's queue and in Tdarr's library. The conversion itself is theirs.
