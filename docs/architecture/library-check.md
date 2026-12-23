---
title: The check of the library
description:
  How S.O.K looks over the destination folders for duplicates, badly named
  files, episodes in the wrong season, empty folders, and what series,
  albums and book series lack.
---

The check of the library looks over the destination folders, where S.O.K
puts what it renames, and lists what to look at. It is the core of the
"Check the library" screens of the desktop app and of S.O.K Server.

`sok.library` has no Qt dependency: both use it as it is.

| Module                          | Contents                                                                             |
| ------------------------------- | ------------------------------------------------------------------------------------ |
| `sok/library/choices.py`        | `LibraryChoices`: the series and albums the user identified                          |
| `sok/library/actions.py`        | `fix_findings()`, `purge_trash()`, `remember_choice()`: what the user validates      |
| `sok/library/better_version.py` | `find_existing()`, `judge()`, `retire()`: a new copy against the one the library has |
| `sok/library/by_hand.py`        | `rename_by_hand()`: the names the user writes                                        |
| `sok/library/checks.py`         | `check_library()`: the inventory of each folder, then the checks                     |
| `sok/library/contents.py`       | `list_contents()`: every movie, series, album and book held, with its quality        |
| `sok/library/copies.py`         | The rules of a copy the library already has: its state, what a sort takes            |
| `sok/library/counts.py`         | `count_library()`: what the library holds, for the home pages                        |
| `sok/library/episodes.py`       | Which episode a file without `S02E05` in its name is                                 |
| `sok/library/flac_check.py`     | `check_files()`, `FlacChecks`: the fake FLAC check with trueflac, and its cache      |
| `sok/library/inventory.py`      | `take_inventory()`: the files and folders of one destination folder                  |
| `sok/library/names.py`          | `follows_format()`: whether a name follows the name format of the settings           |
| `sok/library/quality.py`        | `best_copy()`: the copy of a duplicate kept by default                               |
| `sok/library/online.py`         | `check_online()`: the episodes and tracks a series or an album lacks                 |
| `sok/library/report.py`         | `LibraryReport` and its `Finding`s, `Counts`, `RootStatus`; `to_dict()` for JSON     |
| `sok/library/store.py`          | `LibraryStore`: the last check of the desktop app, its fixes and choices             |

## What it never does

`check_library()` **reads names, sizes and dates only** (`os.scandir` and `stat`):
it never opens a file and never writes, moves or deletes anything. It
returns a report, and the user decides what to do with each finding.

- Links (symbolic links, junctions) are not followed, so the check never
  leaves the library.
- Hidden folders are left out, the S.O.K trash folder (`.sok-trash`, see
  `TRASH_FOLDER`) among them.
- A destination folder that is gone (a disk unplugged) is `available: false`
  in the report: nothing of it is counted or reported, so an unplugged disk
  never looks like a library where everything is missing.
- A folder that cannot be read is listed in `unreadable` of its destination
  folder, and the report is then not `complete`.

## Calling it

```python
from sok.library import check_library, check_online

report = check_library(
    {"movies": ["/media/Movies"], "tv": ["/media/TV"], "music": [...]},
    settings,  # the name formats: movie_format, video_format…
    progress=on_folder,  # called with each folder; may raise to stop
    flac=checker(data_folder, on_track),  # optional: the fake FLAC check
    held=on_files,  # optional: given the files by media type, to list them
)
await check_online(report, progress=on_item)  # (media type, done, total)
```

`check_library()` asks no online service. `check_online()` then looks up the
series and albums it listed (`report.series`, `report.albums`, not sent to
the screens) and adds what they lack to the same report.

The media types are the folder roles of S.O.K Server: `movies`, `tv`,
`music`, `books`, `games`. One folder can be the destination of several
(the desktop app uses the movies folder for the series until a series folder
is set): a video there is an episode when its name has an episode number
(`S01E02`, `1x02`) or when it lies in a season folder. A destination folder
inside another one is checked on its own, once.

## What the library holds

`list_contents()` turns the files of the inventory (`held` above) into one
`Content` per movie, series, album and book; the volumes of a series of
books make one. It also reads names only. Each content has its files
(`HeldFile`: size, season, numbers, title) and a stable id, so its poster and
the findings about it (`Shelves.items_of()` of the server) follow it from
one check to the next. A file S.O.K renamed takes what its name does not
tell any more from the name it had before (`names_before()`).

The quality comes from the names first (`quality_from_name()`). What they do
not tell is only in the file: `needs_reading()` says which ones, and
`read_details()` **opens the file**, a video with MKVToolNix (`identify()`) and
a track with its tags. This is a step of its own, after the check; without
MKVToolNix a video keeps what its name says and is asked again at the next
check.

`add_posters()` (`online.py`) looks up the posters of contents, through the same
cache as the online part.

Only S.O.K Server lists the contents; the desktop app shows the findings.

## The inventory

`take_inventory()` sorts each file of a folder by its extension, for the
media types of that folder (`media_extensions()`, from the file operations;
comics `.cbz`, `.cbr`, `.cb7` are books):

| A file        | Is                                                                            |
| ------------- | ----------------------------------------------------------------------------- |
| A media file  | A `LibraryFile`: path, media type, size, time, `(device, inode)`              |
| An extra      | A media file with `extra` set: not counted, not compared (see below)          |
| A side file   | A poster or picture, a `.nfo`, subtitles, `.sfv`, `.md5`, `.nzb`, `.url`      |
| A junk file   | `.DS_Store`, `Thumbs.db`, `desktop.ini`                                       |
| Anything else | A file of another kind, a link, a hidden folder, a folder that cannot be read |

The extras of a movie or a series are the videos in a folder such as
`Extras`, `Featurettes`, `Trailers` or `Behind The Scenes`, or named with the
suffix Plex, Jellyfin and Kodi read (`-trailer`, `-featurette`…), and the
samples.

## The findings

Each `Finding` has a `kind`, a `media_type`, a `title` for the screens, the
`files` concerned with their size and time (to notice later that they
changed), and for some a `folder`, a `target` and `details`. Its `id` is
the same in the next check while the same files are concerned.

| Kind                  | When                                                                                                                                                 |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `duplicate`           | Several files are one item; `details.items` lists them, `details.same_data` says when some are hard links of one file (removing one frees no space)  |
| `formats`             | One book in several formats (EPUB and PDF): shown, no choice asked                                                                                   |
| `name_format`         | A name does not follow the name format of the settings; `details.format` is the format                                                               |
| `wrong_season_folder` | An episode in the folder of another season; `target` is where it belongs                                                                             |
| `empty_folder`        | A folder with nothing in it, or only junk files                                                                                                      |
| `no_media_folder`     | A folder with side files (a poster, a `.nfo`) but no media file                                                                                      |
| `missing_volumes`     | Volumes missing between the first and the last of a book series in one folder; `details.owned`, `details.missing`                                    |
| `missing_episodes`    | Aired episodes a series lacks (online); `details.missing`, and `details.seasons` with what aired and what the library holds                          |
| `missing_tracks`      | Tracks an album lacks (online); `details.missing`, `details.total`, `details.source` (`deezer` or `musicbrainz`)                                     |
| `unidentified`        | A series or album the online check is not sure of; `details.reason`, `details.query`, `details.candidates` for the user to pick, `details.searched`  |
| `not_compared`        | Seasons no service numbers as the library does; `details.not_compared` (also set on a `missing_episodes` finding)                                    |
| `suspect_flac`        | An album with lossless tracks likely made from a lossy file, one finding per album folder, for info: see [The fake FLAC check](#the-fake-flac-check) |

**Duplicates.** The items are compared by what their names say, with
`normalize_title`:

| Media type | Same item when                                                                                                                    | Kept apart                                                                |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| Movies     | Same title, year and edition                                                                                                      | Parts: `CD1`, `Part 2`; editions: `Director's Cut`, `Theatrical`, `IMAX`… |
| TV shows   | Same series (the folder under the destination, without its year) and same season and episode                                      | Two series of one title: `Doctor Who (1963)` and `Doctor Who (2005)`      |
| Music      | Same album folder (above a `CD1` folder), disc, number and title: `01 - Song.mp3` and `.flac`                                     | The same song on another album                                            |
| Books      | Same author, title and volume; all in different formats gives `formats` instead                                                   |                                                                           |
| Games      | Same platform folder, title, region, revision, languages and tags; the `.cue` and `.bin` of one game, and its discs, are one item | Another region or revision                                                |

**The copy kept.** `details.keep` is the copy a duplicate keeps by default,
the best one by what its name says (`best_copy()`): definition first
(`2160p`, `1080p`…), then HDR and codec (`AV1`, `HEVC`, `x264`), then source
(`REMUX`, `BluRay`, `WEB-DL`…); for music, a lossless format (FLAC, ALAC,
WAV) before a lossy one. It is `None` when a name says nothing of its
quality or the best copies tie: the user picks. It is `None` too when that
best copy is a suspect FLAC, listed in `details.suspect` (path: clue): a
suspect FLAC never replaces an MP3 on its own.

**Names.** `follows_format()` checks that a name has the shape of the format,
not that its title is right: the check asks no online service. A value S.O.K
leaves out when it does not know it may be missing (the year of a movie, the
title of an episode: `FORMATS` in `names.py`). A name with release tags
(`1080p`, `x264`, `WEB-DL`) that the format does not ask for, or with dots
or underscores in place of spaces (`The.Office.S01E01`), does not follow it.
Movies, episodes, books and games compare their file name; tracks their
file name and album folder, without the `CD1` folders. Comics are not
compared yet. Two comics are the same work when their series (from the file
name, `parse_comic_name`), title and volume number match.

A `name_format` finding proposes the name the format gives as `target`
(`propose_name()`), from what the name tells: the title and year of a
movie (`dune.2021.multi.1080p.web` is `Dune (2021)`), the series folder,
season, episode and the words after the episode number (`Half Loop`) of an
episode, the number and title of a track, the author and title of a book
named `Author - Title`. A title all in small letters gets capitals. No
name is proposed when a value the format needs is unknown, when the name
of a book does not tell which part is the author, or when another file
already has the name (the other copy of a duplicate). Games get none yet.

The edition of a movie (`sok/core/editions.py`) is read after the year of
its name only, so a title word stays a title word ("The Final Cut (2004)"):
Director's Cut and its spellings, Theatrical, Extended, Unrated, Uncut,
IMAX, Remastered, and any "<word> Cut" or "<word> Edition" ("Coda Cut",
"Special Edition"). Two editions are two movies, not a duplicate; the same
edition spelled two ways is one (`edition_key()`). A proposed name keeps the
edition after the format, `Heat (1995) - Director's Cut.mkv`, and a name
written so follows the format (`split_edition()`).
The part of a movie in several files is kept the same way, after the edition:
`Heat (1995) - Director's Cut - cd1.avi` (`part_of()`, `split_part()`).

The words after the episode number lose the release words: those never in
a title (`RELEASE_WORD`: MULTi, VOSTFR, PROPER, REPACK…) end the title where
they are; those that can be title words (`TRAILING_RELEASE_WORD`: FINAL,
FRENCH, EXTENDED…) are dropped only at the end of the title and when not
written like a title word ("FiNAL" goes, "The Final Problem" stays). The
series title of an episode in a series folder is the one most episodes of
the folder use (`_series_titles()`: "Beautés désespérées" in a "Desperate
Housewives" folder), the folder name on a tie or when no episode tells one,
so a rename never gives a series two titles.

**Episodes without a code.** `Season 2/05 - The Title.mkv` has no `S02E05`:
the offline check reports its name without a `target`, and keeps it in
`SeriesItem.unnumbered`. The online check then asks TMDB for the season
(one request per season, the same one as for the missing episodes, cached
per language) and `sok/library/episodes.py` says which episode each file is:
the season of the folder, the number of the name (`05`, `Episode 5`, `E05`,
`2x05`, `Series - 05`), the title of TMDB, or the one of the file when TMDB
has none ("Episode 5"). A number that counts over the whole series is
converted with the episode counts of the seasons before. Such a finding has
`details.named_by` = `tmdb`, and its episode counts as held.

A wrong name is worse than none, so nothing is proposed for a whole folder
when:

- the series is not identified without a doubt;
- a number is not in the season of the folder, or appears twice;
- the numbers can be read both ways (in the season, over the series) and
  the titles do not settle it;
- a file has the title of another episode, or fewer than one title in three
  is the one of TMDB. File titles in another language than the app fall in
  this case.

A folder that is not a season and nothing else (`Season 4 Part 2`,
`Season 1 - Extras`) is left as it is. A file with no number, two numbers, a
year, two episodes (`01-02`, `E05E06`) or a word such as OVA, Special or
Trailer before its number is left out, as is an episode another file already
is. When a file stays unknown, a season without any coded episode is not
compared: the file may be the episode that seems to be missing.

**Season folders.** An episode whose season (`S02E01`) is not the one of its
folder (`Season 1`) gets the folder of its season next to it as `target`, or
a new one in the same style (`Season 02` next to `Season 01`).

**Book series.** A volume is a number after `T`, `Tome`, `Vol.`, `v`, `Book`,
`Livre`, `#`… (`Astérix T04`, `One Piece Vol. 12`, `one-piece-v05`), read by
`find_volume` of `sok.file_operations.book_series`, the rule that also reads
comic file names; a name with only the number (`Tome 03`) takes the series from
its folder, and a special issue (`T1,5`) is not counted. Only the numbers
between the first and the last volume of a folder are missing: services know too
little about which book belongs to which series to say more.

**Folders.** Only the highest such folder is reported (a series folder whose
seasons are all empty is one finding), never the destination folder itself,
and never a folder that holds anything else: a game save next to an old ROM
keeps its folder.

## Counts

`report.counts` is what the library holds, for the "Your library" block of
the home pages: `movies`, `series` and `episodes`, `tracks`, `books` and
among them `comics`, `games` (the files of one game count once). Extras are
not counted, nor the folders that are not available.

The home pages do not wait for a check: `sok/library/counts.py` counts the
folders the same way, names and sizes only, without asking any service
(`count_library()`). Its answer holds `counts`, `unavailable` (the media types
whose folder is not there: the home says "unavailable", never zero), `gone`
(those folders), `date` and `mark`. The mark (`history_mark()`) sums up the
history: operations, the newest, the files undone or purged. The app and the
server count at start when the mark changed since the last count, so after
each rename, undo or fix; the last count shows meanwhile. A check counts too
(`counts_of()` of its report).

## The online part

`check_online()` reports only what it is sure of, and asks the user about
the rest (`unidentified`, below).

**Series** (TMDB). A series is looked up only when TMDB knows one series of
its title (and its year, when the folder gives one: `The Office (2005)`), or
when its folder holds its TMDB id (`Lost {tmdb-4607}`, `[tmdbid-4607]`).
Only the seasons the library holds an episode of are compared, without
season 0 (specials), and only the episodes aired by today. A file can hold
several episodes (`S01E01E02`, `S01E03-E04`). A season the library holds
whole asks no episode list.

A season whose numbers TMDB does not have (`S01E150`: anime are often
numbered otherwise) is looked up on TVDB when its key is set, through the
TVDB id TMDB gives: its aired order, then its absolute order (one run of
numbers over the whole series), the latter only when the library holds one
season of the series. `details.seasons[].source` says which numbering was
used (`tmdb`, `tvdb-default`, `tvdb-absolute`). A season no service
numbers so is `not_compared`.

**Albums** (Deezer, then MusicBrainz when Deezer does not know the album).
An album folder is `Artist - Album` or `Album` in an artist folder, without
its year. It is compared only when the service knows that artist and title,
when every edition it knows (`Album (Deluxe)`, `Album [Remastered]`) has the
same number of tracks, and when each track of the folder is on the album.
Titles are compared without what an edition adds: `Digital Love` is
`Digital Love (Remastered)`. Deezer's search by artist and album misses some
releases it knows, singles mostly, even with their exact title: when it finds
nothing, `ServiceLookup` reads the list of the artist of that very name
(`artist/{id}/albums`, 500 releases at most), keeps the releases whose title
holds the album, and asks their number of tracks (`album/{id}`).

**What it is not sure of.** A series or album it cannot identify is an
`unidentified` finding, for the user to pick, once:

| `details.reason` | When                                            | `details.candidates`            |
| ---------------- | ----------------------------------------------- | ------------------------------- |
| `several`        | Several series of that title (and year)         | Those series                    |
| `unknown`        | No series or album of that title                | What the search found, if any   |
| `editions`       | The editions of the album have different tracks | The editions, with their source |
| `other_tracks`   | The folder holds a track the album lacks        | The editions                    |

The choice is kept in `library-choices.json` in the data folder
(`LibraryChoices`), by folder name (`The Office (2005)`, artist and album),
so it holds when the library moves to another disk, and it never expires.
"None of these" is kept too (`choose_series(name, None)`): the question is
not asked again. `check_online()` only reads the choices; the screens write
them. A folder name with a TMDB id (`{tmdb-2316}`) needs no choice.

**Search by hand.** When the right series or edition is not among the
candidates, `search_candidates()` searches with the user's words: the title
of a series (TMDB), or the artist and the album (Deezer and MusicBrainz, their
results taken in turn so that both show, each with its `source`). The results
go to `details.searched`, with the shape of `details.candidates`, at most 8;
a search refused by a service (`no_key`, `quota`, `offline`, `error`) keeps
the results before it. `candidate_of(finding, index, searched)` gives the
candidate picked from either list.

**Cache.** The answers are kept in `library-cache.json` in the data folder
(`LookupCache`): a series still airing is asked again after a day, an ended
series or an album after 90 days, a search that found nothing after 7.
The next check of the same library asks almost nothing.

**When a service refuses.** `report.online` says, for `tv` and `music`, what
became of the online part:

| State     | Means                                                             |
| --------- | ----------------------------------------------------------------- |
| `done`    | Every series or album was looked up                               |
| `quota`   | The service refused more requests: the check of that type stopped |
| `offline` | The service could not be reached                                  |
| `no_key`  | No key for the service, or a wrong one: nothing was looked up     |
| `error`   | The service answered something else than expected                 |

What was found before a refusal is kept, and the answers are cached, so
the next check goes on from there. `quota`, `offline` and `error` make the
report not `complete`. A series or album the service does not know (404)
is only left out.

**Posters.** Each finding but `unidentified` gets `details.poster`, for the
screens: a TMDB path (`/x.jpg`) or a full URL. A series and an album take
the one of their lookup (TMDB `poster_path`, the Deezer cover; a chosen
album edition keeps its own). A movie is looked up on TMDB by the title and
year of its target, its name or its folder, and keeps the poster only when
TMDB has one movie of that title and year; a book (`Author - Title`, or the
title in an author folder) asks Google Books then Open Library, the next
one when a source fails (Google Books has a small daily quota), and keeps
the cover of a result with the same title. These answers are cached 90
days (`tmdb:poster:<title>:<year>`, `book:cover:<author>:<title>`), 7 when
nothing was found. A poster is a bonus: its lookup failing changes nothing
in `report.online`. Games and folders have none: the screens draw them.

## Fixing

`fix_findings()` fixes the findings the user validated, as one operation of
the history (kind `library`): undoing it puts everything back. `is_ready()`
says whether a finding has what it needs (a copy kept, a proposed name).

| Kind                  | What "Fix" does                                                                               |
| --------------------- | --------------------------------------------------------------------------------------------- |
| `duplicate`           | The copies not kept go to the trash, with their subtitles (not those of the kept copy's name) |
| `name_format`         | The file takes its proposed name, with the files of the same name (`.srt`, `.nfo`)            |
| `wrong_season_folder` | The episode goes to the folder of its season, made if needed                                  |
| `no_media_folder`     | The folder goes to the trash, whole                                                           |
| `empty_folder`        | Its junk files are deleted and the folder removed; undoing makes it again (`removed_folders`) |

The other kinds are only shown (`not_fixable`). A finding is left, with
why (`FixReport.left`), when a file changed or is gone since the check
(size and time), when the place it goes to is taken (nothing is ever
overwritten), or when a folder to remove now holds something else.
Files are always moved, never copied or deleted, even when S.O.K hard
links: a file of the library that is also the file of a torrent stays the
torrent's, and a linked copy in the trash frees no space until it is
emptied.

## Names by hand

`rename_by_hand()` gives files the names the user wrote (S.O.K Server), as one
operation of the history (kind `by_hand`). A file keeps its folder and its
extension; the files of the same name (`.srt`, `.nfo`) follow it, but never
another video, nor when two videos share the name.

- Every name is checked first, the ones of the files that follow too. With one
  problem, nothing is renamed. The signs Windows refuses are refused on every
  system, and two names that differ only by their capitals are one name: the
  library may move to another disk.
- Files can exchange their names, or shift their numbers by one: a file waits
  until its place is free. In a circle, one file steps aside under another name,
  which its move keeps (`Move.via`): undoing the operation steps aside the same
  way. One file of an exchange cannot be undone alone, its place is taken.
- Nothing is overwritten. When the system refuses a file, it stays, and so does
  the one that waited for its place; the others are renamed.

## The trash and the choices

**The trash.** `.sok-trash/<date>/` in the destination folder of the file
(or, for a new copy the user sent there, in its source folder), on the same
disk: going there is a rename, and the file keeps its place
inside it (`.sok-trash/2026-12-02/Old/heat.1995.mkv`). The check leaves it
out (hidden folder). `purge_trash()` deletes the days older than the retention
period of the settings (`library_trash_days`, 30 days by default); the
history marks the files deleted (`Move.purged`), which undoing can no longer
put back.

**Choices.** `remember_choice()` keeps what the user picked for an
`unidentified` finding (a candidate, or a result of a search by hand) at once, with no "Fix": it moves no file. The next
check uses it, and `check_item()` looks that one series or album up at once:
the finding becomes what it lacks (or goes), without a whole new check. It
needs the series and albums of the report: `to_dict(items=True)` keeps them,
and `LibraryReport.from_dict()` reads the report back.

**Left as is.** `LibraryChoices.leave()` keeps the id of a finding the user
leaves as it is (`left:<id>` in the choices file); the screens hide it from
the next checks until `show_again()`. The id of a finding stays the same from
one check to the next (`Finding.id`).

S.O.K Server runs the check, its fixes and the purge of the trash in its
background slot, each night when due: see
[Library check](/server/overview/#library-check).

## A better version

`sok.library.better_version` compares a movie, an episode or a track being
renamed with the copy the library already has. The Movies and TV shows pages
of the desktop app use it: see
[A copy the library already has](/architecture/organizing/#a-copy-the-library-already-has).

`find_existing(target, source)` finds that copy, in this order: the file at
the target; for an episode (`S01E02` in the target name), a video of the same
season and episode in the target folder; for a movie, a video of the same
title, year, part and edition in the target folder (another edition is no
copy). A hard link of the source is no copy.

`read_quality(path, history)` reads what is known of a video (`Quality`:
resolution, HDR, codec and source ranks of `quality.py`, 0 or `None` when
unknown, and `read_from`). The first of these that gives the resolution wins:

1. the name of the file (`name`);
2. its earlier names in the history (`history`), following up to five
   renames back: S.O.K renamed `Dune.2021.1080p.BluRay.x264.mkv` to
   `Dune (2021).mkv`;
3. the file itself, read by `mkvmerge --identify` (`file`): the resolution
   (by the width first, a cropped 1920x800 is 1080p) and the codec, never
   HDR or the source.

A name that gives the resolution is SDR unless it says HDR or DV.

`compare(new, old)` gives the verdict and the criterion that decided:
`better` or `not_better` on `resolution`, then `image`, `codec`, `source`;
`not_better` and `same` on a tie. The size is never compared. A criterion
unknown on one side is left out, but a tie with such a gap is `unsure`
(`missing_info`), and so is an unknown resolution on either side
(`unknown_resolution`): the user picks. `judge(new_file, old_file, history)`
reads both and adds their sizes, for the screens. Two files of the same size
whose bytes match at the start, the middle and the end (1 MB each,
`same_content()`, the whole file when smaller) are the same file:
`not_better` with the reason `identical`, before any quality is compared.

`discard(file, roots, journal)` sends a new copy the user does not keep to
the trash of the source folder that holds it (`<source>/.sok-trash/<date>/`,
same disk), with its side files; S.O.K Server uses it for a left row (see
[A copy the library has](/server/overview/#a-copy-the-library-has)).

`retire(old, new_target, roots, journal, new_languages)` makes room for the
new copy, inside the journal of the rename, before the new copy is put in
place: the old copy goes to the trash of its destination folder (the same
`.sok-trash/<date>/` as the fixes) with its side files, so undoing the
rename puts the new copy back, then the old one. Its subtitles in a language
the new copy lacks (`subtitle_languages()`: its subtitle files and tracks)
stay, renamed for the new copy, and follow it in the history.

**A track.** With `music_better_version` on, a track (`is_audio()`: an
extension of `LOSSLESS` or `LOSSY` in `quality.py`) is compared too.
`find_existing()` looks in the album folder for a track of the same name in
any audio format, else for the only track of the same number (`01 - …`,
`1-01 …` with the disc). `quality_of_audio(path)` gives its `format`
(`flac`), its family (`lossless`) and, from its header read by mutagen (quick,
done whatever `read_file` says), its `bitrate` (kbit/s), `bits` and
`sample_rate` for the screens. The family decides first: lossless over lossy is
`better` on `format`, the reverse `not_better` on `format`, the same family
`not_better` and `same`. An album is judged per track, as a season pack.

**A FLAC over a FLAC.** With the fake FLAC check on (`find_suspect_flac`), two
lossless tracks it reads (FLAC, WAV, AIFF) are compared by the resolution
their sound really has, never by the one their header says: a CD blown up to
24 bits or 96 kHz is no better than the CD. `flac_rule()`
(`sok/library/copies.py`) decides, from the verdicts of trueflac for both
files. Until both are read, the track waits (`unsure`, `checking`);
`to_read()` lists what is left to read, the copy of the library included.

| The new track              | The copy of the library | Verdict, reason             |
| -------------------------- | ----------------------- | --------------------------- |
| higher real resolution     | lower                   | `better`, `real`            |
| the same, or a CD blown up | the same                | `not_better`, `same`        |
| lower real resolution      | higher                  | `not_better`, `real`        |
| higher on one side only    | higher on the other     | `unsure`, `mixed`           |
| suspect                    | nothing suspect         | `not_better`, `suspect`     |
| nothing suspect            | suspect                 | `unsure`, `old_suspect`     |
| suspect or not readable    | the same                | `not_better`, `same`        |

`compare_real()` (`better_version.py`) compares the bits and the sample rate.
What trueflac cannot prove never helps the new track:

- 48 kHz is no gain over 44.1 kHz, nor 192 kHz over 96 kHz: trueflac cannot
  tell that one was made from the other;
- a file blown up to 96 kHz that still says 24 bits counts as 16
  (`real_resolution()` gives 0, unknown).

While a track is `checking`, "Replace" is not offered. An answer given before
is dropped (`outdated()`) when the sound is still to be read, or when the
copies turn out as good: it would mean "Replace anyway", which nobody asked.

With the check off, or against a format trueflac does not read (ALAC, APE),
the copy is left (`same`).

`organize_items_batch(..., replacing=)` (`file_operations/organize.py`) sends
the old track to the trash through `retire()` before the new one takes its
place, even with `skip_duplicates`.

**MKVToolNix.** `mkvmerge_path()` (`sok/file_operations/remux.py`) gives the
program every reader uses: `SOK_MKVMERGE` first (the Docker image), then the
settings: none when `use_mkvtoolnix` is off, the program the user chose
(`mkvtoolnix_path`, none if it is gone), else `find_mkvmerge()`: the `PATH`,
then the macOS app (the newest version first), Homebrew, `Program Files` on
Windows, `/usr/bin` on Linux. `mkvmerge_version()` reads its version.

## The fake FLAC check

`sok/library/flac_check.py` tells whether a lossless track was made from a
lossy one, with [trueflac](https://opalehq.github.io/trueflac/) (numpy and
soundfile). trueflac answers `ok`, `suspect` (with its clue: the highs `cut`
at `cutoff_hz`, or the block `grid` of an encoder named by `codec`) or
`unreadable`. S.O.K never says "fake": an old recording or a filtered master
can look the same, so a suspect track is only flagged.

- **What is read.** `is_checked()`: FLAC, WAV and AIFF (`CHECKED_EXTENSIONS`).
  ALAC, APE, WavPack and DSD stay unchecked: trueflac does not read them.
- **The cache.** An analysis takes about a second for a genuine track, so
  `FlacChecks` keeps the verdicts in `flac-checks.json` in the data folder,
  by path, with the size and `st_mtime_ns` of the file: a file that did not
  change is not read again. The file holds the trueflac version
  (`major.minor`); another version starts an empty cache, since its detector
  changed. An unreadable verdict is not kept (the file may be read once it
  is copied in full), and `save()` drops the files that no longer exist.
  `forget()` drops one file.
- **Checking.** `check_files(paths, checks, cancel, progress, workers)` skips
  other formats, takes the known verdicts first, then analyzes the rest on
  `MAX_WORKERS` (4) threads. `cancel` is passed to trueflac, which asks it
  between steps of well under a second: a stopped check returns the
  verdicts found so far. It stores the verdicts in `checks` but does not
  save: the caller saves once, at the end. An error trueflac does not catch
  itself gives an `unreadable` verdict, never an exception. A `progress`
  that raises (the stop of a check) stops the analyses running, then the
  exception goes on.
- **In the library check.** `checker(folder, progress)` gives the step
  `check_library(flac=)` calls with the music files: it reads the cache,
  checks the tracks, and saves, a stopped check included. The app and the
  server pass it when `find_suspect_flac` is on (the default), with the
  `flac` phase of the progress between `read` and `online`. The suspect
  tracks of one album folder (its `CD1` folders included) make one
  `suspect_flac` finding: `files` are the suspect tracks, `folder` the
  album, `details.tracks` the lossless tracks checked, `details.suspect`
  each suspect track with its clue (`clue`, `codec`, `cutoff_hz` in Hz),
  and `details.clue`, `codec`, `cutoff_hz` the clue they share, if any.
  It is never ready: "Fix" leaves it, the user can leave it as it is or
  open its folder. Nothing moves.
- **One cache.** `shared(folder)` gives the one `FlacChecks` of a data
  folder, read once per process: the library check and the analysis of new
  files use it, so neither overwrites what the other found. An unreadable
  verdict stays in memory, so a broken file is not read in a loop; it is
  not saved. `summary(paths, checks)` gives what the screens say of the
  lossless tracks of an item (`tracks`, `pending` not read yet, `suspect`
  with their clue), `clue(verdict)` the clue of one.
- **New tracks.** With `find_suspect_flac` on, `compare_pairs(…, flac=)`
  (`sok.library.copies`) applies `flac_rule()` to each lossless track
  compared with a copy the library has: not read yet, its verdict is
  `unsure` with the reason `checking` (it waits, never replaced on its own);
  `ok`, it stays `better`, with `flac` `{"status": "ok"}`; `suspect`, it is
  `unsure` with the reason `suspect` and `flac` its clue: a suspect FLAC
  never counts as a better version, the user picks; unreadable, `unsure`
  with `missing_info`. A FLAC with no copy in the library is sorted without
  waiting: the library check flags it later. The tracks are read in the
  background, then the items are compared again: `FlacReader` on the server
  (see [S.O.K Server](../server/overview.md#a-copy-the-library-has)),
  `FlacWorker` on the Music page of the app (`_read_flac()`, after each
  comparison, for the Ready items with tracks not read).
- **Sorted tracks.** The history keeps the verdict of each track sorted
  (`Move.flac`): `hear()` takes it before the file moves and gets its tags. A
  track sorted before it was read is `pending`; the same readers read it at
  its new place, then `learn()` tells the history. The History page (app and
  server) points out the suspect ones.

## In the desktop app

`LibraryStore` (`sok/library/store.py`) does for the desktop app what
`server/library.py` does for the server, without Qt: the roots come from the
`default_*_path` settings (the series from the movies folder while theirs is
empty), and the last check is kept whole in `library-report.json`, beside the
history, with `library-choices.json` and `library-cache.json`. `check()` empties
the old days of the trash (`library_trash_days`), reads the folders, then asks
the services; a check stopped (`Stopped`, raised by its progress callback) or
that failed keeps the report before it. `fix()`, `leave()`, `search()` and
`choose()` work on that report.

The screen is `ui/pages/library_page.py` (the Library icon of the navigation),
its words `ui/pages/library_texts.py` (the `web_library_*` keys of the server
screen), and `ui/workers/library_worker.py` runs the check and the changes off
the GUI thread. "Fix" has ⌘↩ (Ctrl+Enter); "Show in Finder" (Explorer,
Files) shows the file or folder of a finding, except for what is missing and
the series to identify.

The app is not always open, so it has no weekly check: it checks on demand,
once when the destination folders are first set (never checked before), and
at launch when `library_check_at_launch` is on and the last check is over a
week old. Settings → Library holds both settings.

"Your library" on the home page (`HomeScene`, above the disks) reads
`LibraryStore.counts()` (`library-counts.json`) and the last report: the counts,
then a line (points to look at, nothing to report, not checked yet, or a
folder that is not there) and a key; a click opens the Library screen. Each
time the home page shows, it counts again in the background when
`counts_due()`.
