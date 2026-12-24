---
title: Phones
description:
  How a phone is linked to S.O.K Server, and the API the mobile app can count
  on.
---

A phone uses S.O.K Server through an app, with an access of its own. The owner
adds it in Settings, Phones, and can remove it there at any time. This page is
the contract between the server and the app: change what it describes only with
the [compatibility number](#compatibility-number) in mind.

## The access

- **One token per phone**, `sokp_` and 43 characters, given once when the phone
  is linked. The `phones` table only keeps its SHA-256. It has no end date: it
  works until the phone is removed, in the settings or by the app.
- **Sent in a header**, on every request, the live events included:
  `Authorization: Bearer sokp_…`. Another `Bearer` is not a phone (some reverse
  proxies add theirs): the server ignores it.
- **Limited to the routes [below](#what-a-phone-can-call).** Every other one
  answers `403` `not_for_phones`: a route is closed to phones until its function
  has `@for_phones` (`server/api/auth.py`), and `test_phones.py` holds the list.
  A phone cannot see, add, rename or remove phones; it can remove itself.
- **Removed**, a phone gets `401` `unknown_phone` everywhere, and its live
  events end at once.
- **`SOK_RESET_PASSWORD=1`** removes every phone, as it closes every session.
- **`SOK_AUTH=none`**: phones are linked in the same way, and a removed phone is
  still refused. A reverse proxy that asks for its own login also asks it to
  the app, which cannot answer: let `/api/` through for requests with a
  `Bearer sokp_` header, `/api/health` and `/api/phone/link`.
- **Over plain HTTP**, the token can be read on the network, as the session of
  the browser can. Use HTTPS outside a home network.

## Linking a phone

1. In Settings, Phones, "Add a phone" asks for a code
   (`POST /api/phones/code`): 8 characters among
   `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (no `I`, `L`, `O`, `0` or `1`).
2. The page shows it as a QR code and as text (`ABCD-EFGH`), with the address.
3. The app reads `GET /api/health` to check that it can talk to this server.
4. The app sends the code with the name of the phone (`POST /api/phone/link`)
   and keeps the token in the secure storage of the phone.

A code links one phone, within 5 minutes. A new code replaces the one before,
and closing the panel forgets it. It is kept in memory only (its hash): a
restart of the server forgets it too. After 5 wrong codes in a row, every
attempt is refused until 30 seconds after the last one; this count is not the
one of the login.

### QR code

The QR code holds this text:

```
sok://link?address=http%3A%2F%2F192.168.1.20%3A8080&code=ABCDEFGH
```

- `address`: the address of the server, percent-encoded, without a final slash.
  It can have a path, when a reverse proxy serves S.O.K under one: add
  `/api/…` after it.
- `code`: the code, without its dash.

Ignore a parameter you do not know. The address is the one of the settings
(`public_url`), else the one the page is open at. When that one is `localhost`,
the page asks for an address the phone can open.

### `GET /api/health`

Without a token.

```json
{ "status": "ok", "version": "1.9.0", "db": 21, "app_api": 1 }
```

`app_api` is missing before the phones existed (1.8.0 and older): the server is
to update.

### `POST /api/phone/link`

Without a token. The code is accepted in lower case, with spaces or dashes. The
name has 1 to 60 characters.

```json
{ "code": "ABCD-EFGH", "name": "iPhone" }
```

`201`:

```json
{
  "token": "sokp_…",
  "name": "iPhone",
  "linked": "2026-12-23T21:18:55+00:00",
  "version": "1.9.0",
  "app_api": 1,
  "language": "fr",
  "file_mode": "link",
  "push": true
}
```

`language` is the one of the server's interface; `file_mode` is `move`, `copy`
or `link` (a hard link), to say what a sort does to the original. `push` says
whether the server can send [notifications](#notifications): it is `true`
unless the owner emptied the address of the relay, and missing on an older
server.

| Error                   | When                                                                        |
| ----------------------- | --------------------------------------------------------------------------- |
| `401` `wrong_code`      | Wrong, expired, already used or replaced code                               |
| `422` `invalid_name`    | Empty or too long name; the code still works                                |
| `429` `too_many_attempts` | Too many wrong codes: wait for `Retry-After` seconds                      |

### `GET /api/phone`

The same answer without `token`: call it when the app opens. The name can have
changed, since the owner can rename the phone in the settings.

### `DELETE /api/phone`

"Forget this server": the phone removes its own access, and its push address
with it. `204`, without a body.

## Notifications

The phone is told of what happened without its user, even with the app closed.
Apple and Google only take what the publisher of the app signs, so the server
goes through a relay, which holds the keys:

```text
app  --(its push address)-->  S.O.K Server  --(event, numbers)-->  relay  -->  Apple or Google  -->  phone
```

The relay gets the push address of the phone and its platform, its language, an
event, numbers and sometimes a media type (`movies`), and writes the sentence
itself. No title, file name, folder or server name goes through it. Like any
site, it sees the IP address of the server while it answers.

- **Its address** is `push_relay_url`, in Settings, Phones. The default is the
  relay of Opale, `https://push.opalehq.dev`: there is nothing to set.
- **To turn the notifications off**, empty the field: it stays empty, after a
  restart too, and nothing is sent to any phone. The field then shows the
  default in grey, to type it again.
- **Nothing is sent to the relay** until a linked phone turns its notifications
  on in the app, which gives the server its push address.

### `PUT /api/phone/push`

Keeps the push address of the phone, or replaces it. `204`. Send it each time
the app opens, and when Apple or Google changes it.

```json
{
  "platform": "apple",
  "token": "00fc13adff78...",
  "language": "fr",
  "topics": ["sorted", "to_check", "problems", "library"]
}
```

- `platform`: `apple`, `apple_sandbox` (an app built for development) or
  `google`.
- `token`: what Apple or Google gave the app, 2048 characters at most, without
  a space.
- `language`: the one of the sentences, 35 characters at most. The relay reads
  one it does not know as English.
- `topics`: what the user wants to be told of. One that the server does not know
  is ignored; an empty list sends nothing but the test.

A wrong field answers `422`. The address is accepted without a relay too, and
used once there is one.

| Topic      | Events                                                                          |
| ---------- | ------------------------------------------------------------------------------- |
| `sorted`   | `sorted`: files sorted automatically, those of a minute together                |
| `to_check` | `to_check`: new items need an answer; `better_version`: better copies wait for a choice |
| `problems` | `no_space`, `low_disk`, `seedbox_problem`, `seedbox_back`, `seedbox_no_room`    |
| `library`  | `library_checked`: the weekly check ended                                       |

### `DELETE /api/phone/push`

Forgets the address. `204`, also when there was none.

### `POST /api/phone/push/test`

Sends the `test` event now, whatever the topics. `204` when Apple or Google
accepted it, which does not mean that the phone showed it.

| Error                      | When                                                               |
| -------------------------- | ------------------------------------------------------------------ |
| `403` `https_only`         | The address of the relay starts with `http://`: it only takes `https://` |
| `409` `push_off`           | The owner emptied the address of the relay                         |
| `409` `no_push_address`    | The phone gave no address, or it was forgotten: send it again      |
| `410` `phone_gone`         | Apple or Google no longer knows this address; it is forgotten      |
| `413` `too_large`, `422` `invalid` | The relay refused the message                              |
| `429` `too_many`           | Too many notifications: wait for `Retry-After` seconds             |
| `501` `platform_off`       | The relay does not serve this platform                             |
| `503` `unavailable`        | The relay, Apple or Google does not answer; `Retry-After` in seconds |

### What is sent, and when

- **Only what happened without the user.** A sort, an analysis or a check of the
  library started from the app or the web is not told. What waits for an answer
  is looked at before and after each pass of the automatic sorting: only what is
  new after it is told, so nothing goes with the automatic sorting off.
- **`sorted`** counts the files. It has a `media` when they are all of one type.
  New items to check in the same minute go with it, as `waiting`, to a phone
  that follows both topics.
- **`to_check`** counts all that waits, as the page To sort does, better copies
  included. An item that only waits for its better copy does not send it.
- **`better_version`** counts the files of the new better copies, a music track
  once its sound is read. A copy replaced automatically is only part of
  `sorted`.
- **No summary and no quiet hours**: the settings of the other
  [notifications](/server/overview/#notifications) do not apply to phones. iOS
  and Android have their own.

### The address

- It is kept in `phones.push`, encrypted like the password of the seedbox. No
  route gives it back, and the logs never hold it.
- It is forgotten when the phone is removed or unlinked, and when the relay
  answers `phone_gone`, unless the app replaced it meanwhile. A phone linked a
  second time takes its address from the first one, not to be told twice.

### When the relay refuses

A notification is sent in the background, with 30 seconds to answer: it never
stops a sort. After `429`, the phone waits for `Retry-After` seconds; meanwhile a
newer state replaces the older one, files sorted are added up, and what waits
for an answer is counted again before it goes. After `503`, or without a
connection, it is tried once more. Any other refusal, and a relay that takes
more than 30 seconds, loses the notification. An answer that is not one of the
relay counts as `unavailable`, and a redirection is not followed. What waits is
in memory only: a restart loses it.

## What a phone can call

The answers are the ones of the interface: [API](/server/overview/#api) and the
sections it links to describe them.

| Route                                     | For                                                    |
| ----------------------------------------- | ------------------------------------------------------ |
| `GET /api/events`                         | [Live events](#live-events)                            |
| `POST /api/scans`                         | Start an analysis                                      |
| `GET /api/scans/current`                  | The last analysis, the counts and the files to check   |
| `POST /api/to-check`                      | Say what a file to check is                            |
| `GET /api/rows?type=movies`               | The rows of a type                                     |
| `GET /api/rows/{id}`                      | One row                                                |
| `PATCH /api/rows/{id}`                    | Correct a row                                          |
| `POST /api/rows/{id}/search`              | Search a row again                                     |
| `POST /api/renames`                       | Sort                                                   |
| `GET /api/renames/current`                | The progress of the sort, then its result              |
| `GET /api/history`                        | The history                                            |
| `POST /api/history/{id}/undo`             | Undo                                                   |
| `GET /api/watch`                          | The state of the automatic sorting                     |
| `GET /api/library`                        | The counts of the library and its last check           |
| `GET /api/library/items?media_type=movies` | What the library holds of a type                      |
| `GET /api/library/items/{id}`             | One item with its files                                |

The types are `movies`, `tv`, `music`, `books` and `games` (no `games` in the
library).

### A sort, from start to end

`POST /api/scans` with `{}` answers `202` and `{"id": 1}`. The analysis runs in the
background: follow the `scan` and `progress` events, or read
`GET /api/scans/current`, until `scan.status` is no longer `running`:

```json
{
  "scan": {
    "id": 1,
    "status": "done",
    "started": "2026-12-23T21:21:48+00:00",
    "finished": "2026-12-23T21:21:48+00:00",
    "error": null,
    "missing_sources": [],
    "processed": 0,
    "auto": false,
    "progress": null
  },
  "counts": {
    "movies": { "pending": 0, "ok": 1, "ambiguous": 0, "missing": 0, "left": 0, "total": 1 }
  },
  "to_check": [],
  "covers": { "movies": ["/8Gxv8gSFCU0XGDykEGv7zR1n2ua.jpg"] },
  "sources": [{ "path": "/downloads", "files": 1, "missing": false, "seedbox": false }]
}
```

`counts` and `covers` have the five types. `GET /api/rows?type=movies` (shortened
here):

```json
{
  "rows": [
    {
      "id": 1,
      "media_type": "movies",
      "kind": "movie",
      "query": "Oppenheimer",
      "year": 2023,
      "status": "ok",
      "selected": 0,
      "destination": 0,
      "candidates": [
        {
          "id": 872585,
          "title": "Oppenheimer",
          "original_title": "Oppenheimer",
          "year": 2023,
          "poster": "/8Gxv8gSFCU0XGDykEGv7zR1n2ua.jpg",
          "overview": "The story of J. Robert Oppenheimer's role…"
        }
      ],
      "files": [
        {
          "path": "/downloads/Oppenheimer.2023.2160p.UHD.BluRay.x265.mkv",
          "name": "Oppenheimer.2023.2160p.UHD.BluRay.x265.mkv",
          "new_name": "Oppenheimer (2023).mkv",
          "error": null
        }
      ]
    }
  ]
}
```

A `poster` or a cover that starts with `/` is a path of TMDB: put
`https://image.tmdb.org/t/p/w500` before it (or `w154`, smaller). Any other is a
full address. The phone downloads them from these sites, not from the server.

Correct a row with `PATCH /api/rows/1`, which answers the row: `{"selected": 1}`
picks another candidate. With `POST /api/rows/1/search`, `{"query": "Heat"}`
searches another title.

`POST /api/renames` with `{"type": "movies"}` sorts the Ready rows of a type,
`{"type": "movies", "rows": [1]}` only these. It answers `202` and `{"id": 1}`;
follow the `rename` and `progress` events, or `GET /api/renames/current`:

```json
{
  "rename": {
    "id": 1,
    "media_type": "movies",
    "status": "done",
    "started": "2026-12-23T21:21:59+00:00",
    "finished": "2026-12-23T21:21:59+00:00",
    "auto": false,
    "error": null,
    "result": {
      "renamed": 1,
      "subtitles": 0,
      "skipped": [],
      "errors": [],
      "warnings": [],
      "operation": "772eb41032bf453f87a31820084c0e9e",
      "covers": ["/8Gxv8gSFCU0XGDykEGv7zR1n2ua.jpg"]
    },
    "progress": null
  }
}
```

`POST /api/history/{operation}/undo` puts everything back with `{}` (the body is
required), one file with `{"index": 0}`. It answers `restored`, `skipped` and the
`operation`.

The dates have their time zone (UTC), except `date` in the history, which is the
local time of the server without a zone.

### Live events

`GET /api/events` is a stream of server-sent events, with the header of the
phone. It starts with a `scan` event (the answer of `GET /api/scans/current`),
so an app that comes back is up to date, then sends `scan`, `progress`,
`rename`, `watch`, `library` and `flac` events as they happen, and a comment
every 15 seconds. The events of what a phone cannot open (seedbox, subtitles,
phones) are not sent. When the stream ends, connect again; a `401` then says
that the phone was removed.

```
event: progress
data: {"type": "progress", "phase": "search", "done": 1, "total": 1}
```

### Errors

An error is a status with a code in `detail`, as text or as an object with a
`code` (a service that stops a search, folders that refuse a hard link):

```json
{ "detail": "already_running" }
```

| Error                                  | Meaning                                                              |
| -------------------------------------- | -------------------------------------------------------------------- |
| `401` `unknown_phone`                  | The phone was removed: forget the token and show the link screen     |
| `401` `not_logged_in`                  | The header is missing                                                |
| `403` `not_for_phones`                 | The route is not in the table above                                  |
| `404` `unknown_row`, `unknown_file`, `unknown_operation`, `unknown_item` | It is no longer there: load the list again |
| `409` `already_running`, `scan_running`, `rename_running`, `library_running` | The server is busy: wait for its end   |
| `409` `no_sources`, `no_destination`, `nothing_to_rename` | Nothing to do, or a folder to set in the settings |
| `409` with `{"code", "service"}`       | A service stopped the search: missing or refused key, quota          |
| `409` with `{"code", "source", "destination"}` | A hard link cannot be made between these folders             |
| `409` `not_enough_space`               | Not enough room, with the numbers in the object                      |
| `422`                                  | The request is wrong: a code, or the list of FastAPI                 |

Show a general message for a code you do not know: new ones can come without a
new compatibility number.

## Compatibility number

`app_api` (`APP_API` in `server/phones.py`) says which contract the server
follows. It is a whole number, apart from the version of S.O.K.

- **It goes up only when a change breaks an app already installed**: a route of
  this page removed or closed, a field removed, renamed or of another type, a
  value with another meaning, a new required field in a request, another QR code.
- **It does not change** for a new route, a new field, a new event, a new error
  code or a new optional parameter. The app ignores what it does not know.

The app holds the lowest and the highest number it can talk to:

| `app_api`              | The app says                          |
| ---------------------- | ------------------------------------- |
| Missing, or too low    | Update S.O.K Server                   |
| Between the two        | Nothing                               |
| Too high               | Update the app                        |

Read it before linking, and again when the app opens: the server can be updated
in between.

## Code

| File                                          | Contents                                                              |
| --------------------------------------------- | --------------------------------------------------------------------- |
| `server/phones.py`                            | `Phones`: the code, the tokens, the names; `APP_API`                  |
| `server/api/phones.py`                        | The routes of the settings (`/api/phones`) and of the app (`/api/phone`) |
| `server/push.py`                              | `PhonePush`: the push addresses, what each phone is told, the sending to the relay |
| `server/api/auth.py`                          | `for_phones`, `require_phone`, and the refusal in `require_login`     |
| `web/src/components/settings/Phones.svelte`   | Settings, Phones                                                      |
| `web/src/lib/phones.svelte.ts`                | The list, kept live by the `phones` event, and the text of the QR code (drawn by [uqr](https://github.com/unjs/uqr)) |
