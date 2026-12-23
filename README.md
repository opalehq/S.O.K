<div align="center">

# S.O.K - Storage Organisation Kit

<img src="src/sok/resources/assets/logo.png" alt="S.O.K logo" width="120">

**The ultimate assistant to tame your media library.**

[![CI](https://img.shields.io/github/actions/workflow/status/opalehq/S.O.K/ci.yml?branch=main&label=CI&logo=github)](https://github.com/opalehq/S.O.K/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/opalehq/S.O.K)](https://github.com/opalehq/S.O.K/releases/latest)
![Python](https://img.shields.io/badge/python-3.13+-blue?logo=python)
![License](https://img.shields.io/badge/license-MIT-green)
![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)

[Features](#-features) • [Download](#-download) •
[S.O.K Server](#-sok-server) •
[User guide](https://sok.opalehq.dev/guide) •
[Contribute](#-contribution)

</div>

---

## 👋 Why S.O.K?

Are you tired of folders named `New_Folder(2)`, files like
`breaking.bad.s01e01.720p.mkv`, or albums scattered across a dozen folders?

**S.O.K** (Storage Organisation Kit) was born from a simple need: to end
digital chaos. It identifies your movies, TV shows, music, books, comics and
video games with specialized online databases, then renames and moves them
into a clean library that Plex, Jellyfin and Kodi understand.

It doesn't just move files: it understands what they are, and shows you a
preview of every new name before anything moves. Use it as an app on your
computer, or as **S.O.K Server**, a Docker image with a web interface for a NAS
or a home server.

---

## 📸 Screenshots

<!-- markdownlint-disable MD013 -->
<table>
  <tr>
    <th width="50%">macOS</th>
    <th width="50%">Windows &amp; Linux</th>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/home-mac-dark.png"><img src="docs/assets/screenshots/home-mac-light.png" alt="Home page on macOS: a drop sorted by type, ready to sort in one go, and the library at a glance"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/home-linux-dark.png"><img src="docs/assets/screenshots/home-linux-light.png" alt="Home page on Windows and Linux: a drop sorted by type, ready to sort in one go, and the library at a glance"></picture></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><sub>Home page: drop anything, S.O.K sorts it by type, then sort all of it in one go</sub></td>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/tv-shows-mac-dark.png"><img src="docs/assets/screenshots/tv-shows-mac-light.png" alt="TV shows: the preview of the new names on macOS"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/tv-shows-linux-dark.png"><img src="docs/assets/screenshots/tv-shows-linux-light.png" alt="TV shows: the preview of the new names on Windows and Linux"></picture></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><sub>TV shows: several series at once, each episode with its new name</sub></td>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/movies-mac-dark.png"><img src="docs/assets/screenshots/movies-mac-light.png" alt="Movies: one match per file on macOS"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/movies-linux-dark.png"><img src="docs/assets/screenshots/movies-linux-light.png" alt="Movies: one match per file on Windows and Linux"></picture></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><sub>Movies: one match per file, and where it will be stored</sub></td>
  </tr>
  <tr>
    <th colspan="2">S.O.K Server, in the browser</th>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/server-movies-dark.png"><img src="docs/assets/screenshots/server-movies-light.png" alt="S.O.K Server: the Movies screen, each movie with its poster and the one selected on the scene"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/server-tv-dark.png"><img src="docs/assets/screenshots/server-tv-light.png" alt="S.O.K Server: the TV Shows screen, with the episodes of a series and their new names"></picture></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><sub>S.O.K Server: what each file is, and a series with its episodes</sub></td>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/server-library-dark.png"><img src="docs/assets/screenshots/server-library-light.png" alt="S.O.K Server: the Library, with every movie as a poster"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/server-rename-dark.png"><img src="docs/assets/screenshots/server-rename-light.png" alt="S.O.K Server: renaming the episodes of a series by hand, with the old and the new names"></picture></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><sub>S.O.K Server: your library as posters, and files renamed by hand</sub></td>
  </tr>
</table>
<!-- markdownlint-enable MD013 -->

---

## ✨ Features

### 🎬 TV Shows

Transform a messy folder of episodes into a media-server-ready series.

- **Smart detection**: groups the episodes by series, several series at
  once, and reads the season and episode numbers (`S01E02`, `1x02`).
- **Clean structure**: `breaking.bad.s01e01.720p.mkv` ➔
  `Breaking Bad/Season 1/Breaking Bad S01E01 Pilot.mkv`.
- **Sources**: TMDB and TVDB.

### 🍿 Movies

Rename a whole folder of movies in one go.

- **One movie per file**: each file gets its own match, and you can correct any
  of them before renaming.
- **Your format**: `Dune (2021).mkv` by default, or add the quality with
  `{quality}` to get `Inception (2010) [1080p].mkv`.
- **Editions and parts kept**: `Heat (1995) - Director's Cut.mkv`, and
  `Dune (2021) - cd1.avi` for a movie in several files.
- **Source**: TMDB.

### 🎵 Music

Rediscover your audio library.

- **Albums and loose tracks**: a whole album at once, or a batch of single
  tracks, renamed with your music format:
  `Daft Punk - Discovery/01 - One More Time.mp3` by default.
- **All the usual formats**: MP3, FLAC, M4A, OGG, Opus, WAV, AIFF, DSD…
- **Tags and cover** (optional): the artist, album, title, numbers, year,
  genre and cover of the album found are written into MP3, FLAC, M4A, OGG
  and Opus tracks; the empty fields only, unless you ask for all of them.
- **Suspect FLAC**: S.O.K reads the sound of each FLAC and flags the ones
  likely made from an MP3, so they never replace a real one. The History
  marks them too.
- **Sources**: Deezer, MusicBrainz, Spotify and Last.fm.

### 📚 Books & Comics

Your digital library, finally sorted.

- **E-books, comics and manga**: EPUB, MOBI, AZW3, PDF, FB2, CBZ, CBR, CB7
  and more.
- **Series, volume by volume**: the series and the number are read from the
  file name or from the file itself, never guessed:
  `Frank Herbert/Dune/02 - Dune Messiah.epub`, and for comics
  `One Piece/One Piece - T05 - For Whom the Bell Tolls.cbz`. Comics can have
  a folder of their own.
- **Series written into the files** (optional): in the CBZ comics and the
  EPUB books, for reading apps such as Komga and Kavita.
- **Sources**: Google Books, Open Library, AniList and Comic Vine.

### 🎮 Video Games

For ROM and ISO collectors.

- **Retrogaming ready**: disc images and cartridge ROMs, from NES to PS3.
- **Details kept**: sorted by platform, with the tags of the dump that ROM
  collections rely on: `Super Nintendo/Super Mario World (USA) (Rev 1).sfc`. A
  game of several files (a `.cue` and its `.bin`, several discs) gets its own
  folder.
- **Sources**: RAWG and IGDB.

### 🎨 And everywhere

- **Drop anything on the home page**: S.O.K sorts the files by type and opens
  the right page. The home page counts what is ready, and sorts all of it in
  one go (⇧⌘R / Ctrl+Shift+R).
- **A library check**: missing episodes, tracks and volumes, duplicates,
  files that do not follow your names, empty folders. An episode without a
  number gets its name from TMDB. Nothing moves before you say, and a removed
  file waits in a S.O.K trash on the same disk.
- **A better version**: when your library already has a movie or an episode,
  S.O.K compares the resolution, the codec and the source, and replaces it
  only when the new file is surely better. For music, when you turn it on, a
  FLAC replaces an MP3, or a FLAC of a lower real resolution.
- **Only sure matches are Ready**: the title and the year (or the author, the
  artist) must match. The others wait for you to pick.
- **Undo**: every rename can be undone from the History page, all at once or
  file by file.
- **Move, hard link or copy**: a hard link leaves the original in place, so
  torrents keep seeding, without using more space.
- **Subtitles follow their video**: `Movie.fr.srt` becomes
  `Dune (2021).fr.srt` next to its movie. A subtitle without a language
  gets the one of its text, and those of a `Subs` folder follow too.
- **Your naming rules**: change the name of every type in the settings, and
  describe how your own files are named so S.O.K reads them right.
- **Posters and covers** (optional): saved where Plex, Jellyfin and Kodi look
  for them.
- **8 languages**: English, French, German, Spanish, Italian, Portuguese,
  Russian and Polish, down to the folder names (`Season`, `Saison`,
  `Staffel`…).
- **Feels at home**: native window on macOS, its own title bar on Windows and
  Linux, light and dark themes.

> [!IMPORTANT]
> By default the app **moves** your files: they leave the source folder. Pick
> *Hard link* or *Copy* in the settings to keep them where they are. Check the
> preview before you confirm. A rename can be undone from the History page, as
> long as the files were not moved since.

---

## 📥 Download

| System | Package | Requirements |
| --- | --- | --- |
| 🪟 Windows | Installer (`.exe`) | Windows 10 or 11, 64-bit |
| 🍎 macOS | Disk image (`.dmg`) | Apple Silicon (M1 or later) |
| 🐧 Linux | AppImage (Intel/AMD, ARM) | Ubuntu 22.04, Debian 12, Fedora 35+ |

Grab the latest version from the
[download page](https://sok.opalehq.dev/download) or the
[GitHub releases](https://github.com/opalehq/S.O.K/releases/latest). The ARM
AppImage needs Ubuntu 24.04, Debian 13, Fedora 40 or newer.

No account or API key is needed for TV shows and movies: S.O.K works out of
the box, and tells you when a new version is available. New to it? The
[user guide](https://sok.opalehq.dev/guide) walks you through your
first organization.

---

## 🐳 S.O.K Server

The same engine, in a Docker image with a web interface, for a NAS or a home
server: point it at your download folders, review the proposed names in a
table, and rename everything at once or row by row. It uses **hard links** by
default, so torrents keep seeding. The interface looks like the app, with its
light and dark themes, and works on phones too.

A new season goes into the folder the series already has in your library,
even when it is named differently. In copy or move mode, it can also convert
the videos to MKV without losing quality, AVI included, fill in the languages
of their audio and subtitle tracks, and write their title, year and poster into
them. Before anything moves, it checks that the disks keep enough free room.

The **Library** page shows everything you have as posters, with its quality and
what is missing. From there, **rename files by hand**, one by one or many at
once, or **add subtitles** to a movie or an episode. S.O.K Server can also
**download the missing subtitles** after each sort, from OpenSubtitles, next to
the video or inside the MKV.

Turn on the **automatic sorting** and it does it alone: every few minutes it
looks at your download folders, waits for each download to finish, and
renames what is Ready; the rest waits for you in the tables. Your torrent
client can also tell it that a download is finished, to sort it at once. It can
**fetch your downloads from a seedbox** over SFTP, FTPS or FTP, check the
library each week, and replace a movie or an episode with a surely better
version.

It tells you what happened through **Discord**, **ntfy**, **Gotify**,
**Telegram**, **e-mail**, the services of **Apprise**, a **webhook** or a
**script**, and refreshes **Jellyfin** or **Plex**. Each target picks its
events, short or detailed messages, an hourly or daily summary, and quiet
hours.

Try it first in the [live demo](https://sok.opalehq.dev/demo): the
real interface with an example library, in your browser, nothing to install.

```yaml
services:
  sok-server:
    image: ghcr.io/opalehq/sok-server:latest
    environment:
      - PUID=1000
      - PGID=1000
      - TZ=Europe/Paris
    volumes:
      - /srv/sok/config:/config
      - /mnt/storage:/data # one parent folder: hard links work inside it
    ports:
      - 8080:8080
    restart: unless-stopped
```

Open `http://<your-server>:8080`, create your account, then add your folders
and API keys in the settings. The image runs on Intel/AMD and ARM (`amd64`,
`arm64`).

> [!TIP]
> A hard link only works inside one mount: mount the common parent of your
> downloads and your library once (`/mnt/storage:/data`), not each folder on
> its own.

The [user guide](https://sok.opalehq.dev/guide/server) explains the
installation, the folders, the keys, the renaming, the subtitles, the automatic
sorting, the seedbox and the notifications.

---

## 🚀 Run from source

We use [uv](https://docs.astral.sh/uv/) for an ultra-fast setup. You need
Python 3.13.

```bash
# 1. Clone the project
git clone https://github.com/opalehq/S.O.K.git
cd S.O.K

# 2. Install the dependencies (creates the virtual environment)
uv sync --extra dev

# 3. Add your API keys (Deezer, MusicBrainz and Open Library need none)
cp .env.example .env

# 4. Launch the application
uv run sok
```

---

## 💻 For Developers

S.O.K is built in layers you can reuse in your own scripts:

- `src/sok/apis`: one connector per database (TMDB, Deezer, IGDB…).
- `src/sok/core`: the media manager that picks the right API for each search.
- `src/sok/file_operations`: name parsing, renaming and moving.
- `src/sok/ui`: the PySide6 interface.
- `src/sok/server` and `web/`: S.O.K Server, a FastAPI application and its
  Svelte interface.

```python
import asyncio

from sok.apis.music.deezer_api import DeezerApi
from sok.core.interfaces import ContentType


async def main():
    async with DeezerApi() as api:
        response = await api.search("Discovery", ContentType.ALBUM)
        for album in response["results"][:3]:
            print(album["title"], "-", album["artist"])


asyncio.run(main())
```

The [developer documentation](https://opalehq.github.io/S.O.K/) covers the architecture, adding a
database, translations and building the Windows, macOS and Linux packages.

---

## 🛠️ Roadmap

**✅ Available**

- Movies, TV shows, music, books and games, recognized automatically
- Apps for Windows, macOS (Apple Silicon) and Linux, with built-in updates
- A reliable "Ready" status and a history with undo; move, hard link or copy,
  and subtitles follow their video
- **S.O.K Server**: a Docker image with a web interface that sorts new files
  on its own and tells Discord, Jellyfin, Plex, a webhook or a script
- A live demo of S.O.K Server on the website
- Subtitles: their language read from their text, and those of a `Subs`
  folder renamed with their video
- S.O.K Server: new seasons join the series already in your library; videos,
  AVI included, converted to MKV, with their track languages and their
  information written in
- A library check: missing episodes, tracks and volumes, duplicates, files
  that do not follow your names, empty folders, suspect FLAC; nothing moves
  before you say
- Comics and manga (CBZ, CBR, CB7) with books, and book series read from the
  files: one folder per series, volume by volume
- Sort everything ready in one go from the home screen (⇧⌘R / Ctrl+Shift+R),
  and your library at a glance
- Music: tags and cover written into the files
- A movie or an episode replaced with a better version
- S.O.K Server: fetch downloads from a seedbox over SFTP, FTPS or FTP
- S.O.K Server: notifications to ntfy, Gotify, Telegram, e-mail and the
  services of Apprise, with summaries and quiet hours
- S.O.K Server: missing subtitles downloaded, or added from the library, next
  to the video or inside the MKV
- S.O.K Server: your whole library as posters, and files renamed by hand
- S.O.K Server: a download sorted as soon as your torrent client says it is
  finished
- A FLAC replaced by one of a higher real resolution, and a suspect FLAC
  marked on the History page
- Movies: the editions and the parts of a movie kept in its name

**➡️ Next**

- A mobile app for S.O.K Server
- Videos converted to 10-bit or AV1
- Music: an MP3 replaced by the same track at a higher bit rate
- S.O.K Server: a [Fret](https://github.com/opalehq/fret) delivery sorted as
  soon as it arrives

**🔭 Later**

- S.O.K Server: several seedboxes
- Several destination folders for each type in the app, and for comics in
  S.O.K Server
- Emby and Kodi refreshed after a sort
- Audiobooks (M4B, MP3 by chapter), sorted for Audiobookshelf
- The extras of movies and TV shows (behind the scenes, deleted scenes,
  trailers) put in the folders Plex and Jellyfin read
- Lyrics of the tracks, synced (`.lrc`)
- A command line: `sok sort ~/Downloads`

---

## 🤝 Contribution

Open Source is at the heart of this project. Have an idea? Found a bug?

1. Take a look at the [Issues](https://github.com/opalehq/S.O.K/issues).
2. Fork the project.
3. Create your branch from `develop` (`git checkout -b feat/super-feature`).
4. Submit your Pull Request!

Check out our [Contribution Guide](CONTRIBUTING.md) for the commit
conventions and the checks to run.

---

<div align="center">

**Made with ❤️ by Opale**

MIT License © 2026

</div>
