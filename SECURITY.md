# Security

## Reporting a vulnerability

Do not disclose a vulnerability in an issue. Use **GitHub private reporting**: the repository's
*Security* tab › *Report a vulnerability*. Describe the problem, its impact and, if possible, how to
reproduce it. You will get an answer within a week.

## Supported versions

Only the latest released version receives security fixes.

## What S.O.K protects

- **API keys** of the services are encrypted (Fernet) in `config.json` with a key made for each
  installation, `.local.key`; the seedbox, notification and OpenSubtitles secrets of S.O.K Server are
  encrypted the same way. The server never sends a saved secret back: its API only says whether one
  is set.
- **OpenSubtitles key of the project**: the service wants one key per application, so the Docker image
  ships it. It is encrypted there against a plain reading only, names S.O.K to the service and opens
  no account. S.O.K sends it to OpenSubtitles alone.
- **S.O.K Server account**: one account, its password hashed with Argon2. A session is a random
  token in an `HttpOnly`, `SameSite=Strict` cookie (`Secure` over HTTPS); the database only keeps
  its SHA-256, so a copy of `sok.db` opens no session. After 5 failed logins, the next attempts wait
  30 seconds.
- **Sort key**: the key a download client uses only opens `POST /api/sort-now`. It is shown once, and
  the database only keeps its SHA-256.
- **Phones**: each phone linked to S.O.K Server has its own token, removed on its own in the settings.
  It only opens what the app shows: no settings, no keys, no other phone. The code that links a phone
  works once, for 5 minutes. The database only keeps the SHA-256 of the token.
- **Your files**: by default, a file whose new name is already taken stays where it is. If you
  choose to replace such files, the replaced one is kept next to it as `<name>.backup`, also by
  default. Every rename can be undone from the History, and an undo never overwrites a file. S.O.K
  Server leaves the partial files of download clients alone and keeps a free space margin on each
  disk.

With `SOK_AUTH=none`, S.O.K Server no longer protects its interface: it must then stay behind a
reverse proxy that authenticates.
