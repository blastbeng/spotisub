# Changelog

All notable changes to Spotisub are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Sections up to `0.3.6` were backfilled from the existing git tags and GitHub
Releases when automated releases were introduced; they are not itemised
commit-by-commit.

## [0.7.0] - 2026-12-07

### Added
- **Multi-user mode** (#78). Set `MULTI_USER_ENABLED=1` and every dashboard account created on `/register` gets its own identity inside Spotisub: connect your own Spotify authorisation and your own Subsonic server from the new **Settings** page, and Spotisub imports and rescans **only the playlists that account owns**, against **your** music server, with **your** credentials.
  - Playlists written for an account are named `Spotisub - <username> - <playlist name>` and are visible only to that account.
  - Playlists created before multi-user mode stay visible to every account, so enabling the switch never hides an existing library; the first rescan simply re-syncs them with the install credentials.
  - Each account keeps its Spotify token, Subsonic settings and MBID cache in `cache/users/<id>/` (settings file mode `0600`); nothing is shared except the database and the log.
  - The scheduled saved-tracks, playlist, artist and deleted-playlist jobs now run once per configured account inside that account's context; ListenBrainz playlists and artist top-tracks stay install-level and continue to use the environment credentials.
- A **Settings** page (multi-user mode only) to connect/reconnect Spotify and to store the Subsonic host, port, path, user, password and SSL preference for the logged-in account.
- `MULTI_USER_ENABLED` (`0` by default): turns the per-account mode on.

### Changed
- When `MULTI_USER_ENABLED=0` nothing changes: one account, one set of environment credentials, same playlist names as before.
- `/register` is available only in multi-user mode and only to signed-out visitors; in single-tenant mode the first account still owns the install.
- Opening a playlist, ignoring a track or rescanning a playlist that belongs to another account now returns 404 instead of acting on it.

### Upgrade notes
- Opt-in and additive: the default is `0`, and the only database change is a new `playlist_owner` table created automatically at boot — no migration step, existing rows are untouched.
- `cache/` now may contain a `users/` subtree in multi-user mode; back it up together with the rest of the cache directory.
- The new `MULTI_USER_ENABLED` variable is documented in `README.md`, `.env.sample` and the documentation site.

## [0.6.0] - 2026-12-07

### Added
- **ListenBrainz as a second playlist source** (#93). Set `LISTENBRAINZ_ENABLED=1` and `LISTENBRAINZ_USER=<your username>` and Spotisub imports the playlists created by that ListenBrainz account into your music server, exactly like the Spotify ones: real Subsonic playlists, the *Missing* page, ignore flags, per-playlist **Rescan**, and **Reimport All**. ListenBrainz tracks carry a MusicBrainz recording MBID, so they are matched directly against your library's `musicBrainzId` tags — no Spotify or MusicBrainz lookup per track. Tracks that have neither an MBID nor a Spotify identifier are skipped with a log line; `TEXT_COMAPRE_MATCHING_ENABLED=1` still retries the rest by title/artist.
- `LISTENBRAINZ_TOKEN`: optional ListenBrainz user token, needed for private playlists.
- `LISTENBRAINZ_GEN_SCHED` (`6` hours by default, `0` disables): how often one ListenBrainz playlist is refreshed.

### Changed
- The spotdl download button is now shown only for tracks that have a real Spotify URI, so tracks imported from ListenBrainz no longer offer a download that cannot work.
- A ListenBrainz answer that is not JSON (the API returns an HTML browser check when it rate limits a client) is logged as a clear warning instead of a JSON traceback, and one failing playlist never stops the run.

### Upgrade notes
- No database or configuration change for existing installations: the four new variables default to *off* / *empty*, and ListenBrainz playlists live in the existing playlist tables.

## [0.5.0] - 2026-12-06

### Added
- `ARTIST_PLAYLIST_ALLOWLIST`: a comma-separated list of artist names. When set, only those artists get an automatically generated "Top Tracks" playlist instead of every artist in the library. It filters the initial scan, the scheduled refresh and **Reimport All**, and skips the other artists before their Spotify lookup, so a 3000-artist library no longer means 3000 playlists and 3000 searches. Names are matched case-insensitively; an empty value keeps the previous "all artists" behaviour, and existing playlists are never deleted (#74).

## [0.4.13] - 2026-12-06

### Fixed
- Setting `CACHE_DIR` now moves every persisted file there, not just the directory `entrypoint.sh` creates: the SQLite database, `secret_key`, the Spotify token, the pickled caches and the log all follow the setting. Previously the app kept writing to `<cwd>/cache` and `<repo>/cache`, so a `CACHE_DIR` pointed at a mounted volume stayed empty and the database lived in the container filesystem, lost on recreate. The Logs page also renders empty instead of failing when the log file does not exist yet.

### Upgrade notes
- Only relevant if you set `CACHE_DIR`. The new image writes the database, token and caches into that directory; copy the old cache contents there before starting it if you want to keep the match history and the Spotify token.

## [0.4.12] - 2026-12-06

### Fixed
- Reimport All no longer stops when artist top-tracks playlists are enabled. The all-artist import called `artist_top_tracks_run()`, a function that does not exist, so with `ARTIST_PLAYLIST_ENABLED=1` the run raised `NameError` and the user-playlist import that follows never executed. It now calls `artist_top_tracks()`.

## [0.4.11] - 2026-12-06

### Fixed
- Starting the user-playlist import no longer lists every Spotify playlist first. The handler paginated the whole playlist list (one request per 50 playlists), discarded the count and only then started the background job.

## [0.4.10] - 2026-12-06

### Changed
- The release workflow now runs the version guard on the `chore(release)` commit before pushing it. Commits pushed by `GITHUB_TOKEN` do not start the push-based workflows, so the release commit was previously the only `dev` commit without a `Pylint`, `ci` or version-guard run.

## [0.4.9] - 2026-12-06

### Fixed
- The Flask-Login user loader uses SQLAlchemy 2.0's `Session.get` instead of the deprecated `User.query.get`. The legacy call ran on every authenticated request and stops working when the 1.x compatibility layer is dropped.

## [0.4.8] - 2026-12-06

### Fixed
- The artist page no longer answers 500: its row count built a join that SQLite rejected with `ambiguous column name: spotify_song_artist_relation.song_relation_uuid`. The page and its count now share one query builder.
- `/song/`, `/album/` and `/artist/` answer 404 instead of 500 when the uuid is no longer in the cache database (stale bookmark, deleted track).
- The manual spotdl download answers its documented 206 JSON error instead of 500 when Spotify cannot return the track uri.

## [0.4.7] - 2026-12-06

### Fixed
- The manual **Download** button for missing tracks works. The `/download_song/<uri>/` endpoint declared its path parameter as `uri` while its view expected `uuid` and then used the undefined `uri`, so every request failed with a `TypeError`; the playlist view also rendered only a static download icon. A missing track now offers a real download action that queues that track in the spotdl queue and reports the outcome, as the spotdl documentation already described.

### Changed
- The download endpoint answers with clearer messages (`Queued a download for ...`, `No Spotify URL found for ...`) instead of the previous concatenated text.

## [0.4.6] - 2026-12-06

### Fixed
- The Flask CLI/shell entry point works again. `main.py` imported the user model from `spotisub.models`, a module that disappeared when the model moved to `spotisub/classes.py`, so `flask --app main shell` -- the CLI path the source-install guide documents -- stopped with `ModuleNotFoundError`. A regression test now imports the entry point and checks the shell context it exposes.

### Changed
- A release whose tag push failed can be resumed instead of being re-run from scratch: the workflow detects the already-committed version bump and changelog section and finishes the remaining steps. This affects maintainers only; the published image and its tags are unchanged.

## [0.4.5] - 2026-12-06

### Fixed
- The REST API no longer answers `200` for work that cannot start: the two retired recommendation endpoints answer `410 Gone`, and the artist top-tracks / import endpoints answer `409` with the missing prerequisite when their scheduler job is not registered.
- The artist top-tracks endpoint answers `206` for an empty library instead of starting a job that fails; the guard compared `len()` to `None` and never fired.
- A scheduler job that disappears between the check and the worker thread is logged instead of raising an unhandled `JobLookupError`.

### Changed
- API reference (`docs/api/endpoints.md`): document the `409`/`410` responses and the current `500` error behaviour.

## [0.4.4] - 2026-12-03

### Changed

- The container image now runs on **Python 3.12** (`python:3.12-slim-bookworm`) instead of Python 3.10. Python 3.10 is past its end of life and no longer receives security fixes.
- Every pinned dependency is unchanged and resolves and imports on 3.12; the application boots, serves the dashboard and passes its test suite there.
- The lint gate, the release preflight and the `pytest` suite run on Python 3.12, the same interpreter the image ships.

### Upgrade notes

- Pull the new image and restart; no configuration change is required.
- Custom images or sidecars built around Python 3.10 must move to Python 3.12.

## [0.4.3] - 2026-12-02

### Fixed

- Artist top-tracks playlists keep refreshing when the deprecated artist recommendations interval is switched off. `ARTIST_TOP_GEN_SCHED` alone now controls the top-tracks job: with `ARTIST_PLAYLIST_ENABLED=1` and `ARTIST_GEN_SCHED=0` (reasonable, since Spotify disabled the recommendations job in December 2024) the job was registered at boot and then silently removed after its first run, so the '- Top Tracks' playlists stopped being updated.
- The disabled artist recommendations job now reads and reschedules `artist_recommendations` playlists instead of `artist_top_tracks` ones, so re-enabling it later cannot repoint a top-tracks playlist.

### Upgrade notes

- No configuration change is required. If you had set `ARTIST_GEN_SCHED=0` while expecting it to leave the top-tracks job running, the top-tracks playlists resume on the next `ARTIST_TOP_GEN_SCHED` interval after the container restarts on this version.

## [0.4.2] - 2026-12-02

### Changed
- The container image now installs the same dependency versions on every rebuild. `spotipy` 2.26.0, `py-sonic` 1.2.0, `spotdl` 4.4.3, `pyarr` 5.2.0, `musicbrainzngs` 0.7.1, `greenlet` 3.5.6 and `ffmpeg` 1.4 were floating, so rebuilding an existing tag could silently install an untested release: `spotdl` 4.6 already requires Python 3.11 and `pyarr` 6.9 requires Python 3.12, while the image ships Python 3.10.

### Upgrade notes
- Nothing to do. Future dependency bumps will be their own releases.

## [0.4.1] - 2026-11-30

### Changed
- A playlist import now writes the playlist on your music server **once**, after the last track of the run has been matched, instead of after every matched track. Importing 1000 tracks used to send 1000 playlist updates carrying a growing id list (up to 1000 ids each); it is now one request, so large imports stop stalling or timing out on the server.

### Upgrade notes
- The server-side playlist stays unchanged (empty on a first import) until a run reaches its end. Matches are still stored in `cache/spotisub.db` as they are found, so a run that is interrupted loses nothing: the next one fills the playlist.

## [0.4.0] - 2026-11-29

### Added
- Rebuild the dashboard on a dependency-free dark-first design system

### Upgrade notes
- The dashboard now opens in the dark theme; the top-bar sun/moon button switches to light and remembers the choice per browser

## [0.3.14] - 2026-11-27

### Fixed
- An unhandled exception now answers HTTP 500 with the error page instead of HTTP 200, so browsers, proxies and the REST clients stop treating a failed request as a success.
- The exception text is written to `cache/spotisub.log` instead of being rendered on the page, where it exposed internal paths and database URIs to logged-in users.
- Wrong methods, unknown URLs and aborted requests keep their own status code (`404`, `405`, `400`, …) instead of being swallowed into a successful page.
- Every `/api/v1` error, including an unknown endpoint, answers with the usual `{"status": "ko", "message": …}` JSON instead of an HTML page.

## [0.3.13] - 2026-11-26

### Security
- The list pages no longer run SQL taken from the URL. `/overview/`, `/playlist/`, `/playlists/`, `/song/`, `/album/` and `/artist/` read the sort column from a path segment and pasted it into a raw `ORDER BY`, so a crafted URL was a working blind SQL injection for anyone who could open the page. A column is now used only when it names a real `table.column` in the schema; anything else is logged and ignored.
- A malformed or outdated sort link now shows the list unsorted instead of the error page. All the sort columns the toolbar offers keep working unchanged.

## [0.3.12] - 2026-11-26

### Changed
- The **Check Subsonic** alert now tells an authentication failure apart from an unreachable server.

### Fixed
- Subsonic authentication failures report the server's own reason (`Wrong username or password`, error code 40), the URL and the user, instead of showing *Subsonic Server Offline* with an empty message. A rejected login is no longer retried, so Spotisub stops feeding the server's failed-login limiter (#98).
- Servers older than Subsonic API 1.13 work again: when the server rejects the salted token authentication, Spotisub falls back once to password authentication and keeps that connection for the run (#98).
- Troubleshooting docs explain the fallback and the `.env` password pitfalls (`#`, `$`, trailing spaces).

## [0.3.11] - 2026-11-26

### Added

- A **Buy me a coffee** section at the end of `README.md` and on the documentation
  site: a PayPal donate button, a GitHub Sponsors button, and the same two options in
  GitHub's built-in Sponsor entry (`.github/FUNDING.yml`). The documentation site also
  carries a PayPal icon in its footer.

### Fixed

- **Text comparison now finds tracks on libraries without a `musicBrainzId` tag.**
  The fallback only scanned the MBID cache, which by design holds just the songs that
  carry a MusicBrainz tag; a library tagged by anything other than Picard/beets had no
  candidates at all and reported every track as missing. It now searches the Subsonic
  server by title before giving up, using the title up to the first `(`, `-` or `feat`
  token, and keeps the existing metadata and excluded-word filtering (#107).
- A matched song whose album tag is empty no longer raises `UnboundLocalError` while the
  excluded-word filter runs.
- The `[X.Y.Z]` compare link that the release workflow writes now points at the previous
  release instead of `v0.3.6`. Releases are tagged on `latest`, whose merge commit `dev`
  does not contain, so `git describe` on `dev` answered with a much older tag.

### Upgrade notes

- `TEXT_COMAPRE_MATCHING_ENABLED=1` now issues one `search2` request per track that
  fails MBID matching. Leave it at the default `0` when your library is tagged with
  MusicBrainz IDs; text comparison stays opt-in because a wrong match is worse than a
  missing one.

## [0.3.10] - 2026-11-25

### Fixed

- **Spotify login works with the stock configuration again.** The compiled-in
  `SPOTIPY_REDIRECT_URI` default was `http://127.0.0.1:8080/`, a port the container never
  publishes, so an install that did not set the variable sent the browser to a page that
  does not exist (#101). The default is now `http://127.0.0.1:5183/callback`, and the
  dashboard names the exact URL to whitelist when the credentials are incomplete.
- Spotisub now warns at startup when `SPOTIPY_REDIRECT_URI` does not end in `/callback` —
  the one misconfiguration that looks like "the Spotify login does nothing".

### Changed

- The README is rewritten as a usable quickstart: the documentation site first, then
  requirements, a copy-pasteable compose file, how matching works, the settings that
  change behaviour, the cache files worth backing up, and where to get help.
- The documentation states Spotify's February 2026 developer policy: the account that
  owns the app needs **Premium**, because Spotify blocks free accounts from the Web API
  with `403` (#105). The requirements table, the FAQ, the Spotify walkthrough, a new
  troubleshooting section and `README.md` all say so.

### Upgrade notes

- If your `.env` still carries `SPOTIPY_REDIRECT_URI=http://127.0.0.1:8080/` from an old
  setup, change it to `http://127.0.0.1:5183/callback` and add that exact URL to the
  Spotify app. Leaving the variable out now also works.

## [0.3.9] - 2026-11-25

### Fixed

- The documentation site is now republished as part of every release, so
  [Release history](https://blastbeng.github.io/spotisub/release-history/) contains
  the version that was just published. Until now the release commit was pushed with
  the default `GITHUB_TOKEN`, which cannot start other workflows, and the newest
  section stayed missing until the site was rebuilt by hand.
- The release workflow can be dispatched again after a release has been made. Its
  preflight asserted that `latest` is an ancestor of `dev`, which the release itself
  turns false when it creates `latest` with a `--no-ff` merge; the second release
  would have been refused.

### Upgrade notes

- Nothing changes at runtime; this release only affects how the documentation site
  and the release pipeline behave.

## [0.3.8] - 2026-11-25

### Added
- A documentation site at <https://blastbeng.github.io/spotisub/>: a four-step
  quickstart, per-page guides for the dashboard, playlists, missing tracks and
  ignoring, the full environment-variable reference, scheduler semantics,
  reverse-proxy recipes, Navidrome / spotdl / Lidarr integrations, the REST API and a
  troubleshooting page built from the recurring issue reports. It replaces the GitHub
  wiki, which is retired. The content is versioned with the code in `docs/` and is
  published by the new `pages` workflow.
- A `release` workflow is now the only release path: it preflights the branch, bumps
  `VERSION`, appends to `VERSIONS`, writes the `CHANGELOG.md` section, merges `dev`
  into `latest`, tags, builds the multi-arch image through `docker.yml`, verifies the
  published platforms and digests, and creates the GitHub Release.
- A `version-guard` workflow fails a push when `VERSION`, the `vX.Y.Z` tag and
  `CHANGELOG.md` disagree.
- `SUBSONIC_API_PORT` may be left empty; the port is inferred from the scheme of
  `SUBSONIC_API_HOST` (443 for https, 80 for http) (#104).
- A Logout button in the sidebar; stale cookies can no longer bounce a browser between
  `/overview/` and `/login` (#104, #103).

### Changed
- The image is based on `python:3.10-slim-bookworm` instead of the end-of-life bullseye
  base (#102).
- Every container image is built by CI with an explicit tag list and a tag-to-`VERSION`
  assertion, so a build cannot publish tags the git ref does not describe.
- `VERSIONS` history repaired to the versions that were actually released (`0.3.4` was
  the last entry although `0.3.5` and `0.3.6` had been published).
- `.env.sample` rewritten from `constants.py`: the recommendation interval was
  misspelled and therefore ignored, and the artist top-tracks, text-comparison,
  playlist-prefix, spotdl and Lidarr keys were missing from it.

### Removed
- `create_tag.sh` and `docker-compose.tag.yml`, the local single-arch release scripts
  that produced the `vv0.3.6` image and the untagged `v0.3.7` image on Docker Hub.

### Fixed
- Playlist import against `GET /v1/playlists/{id}/items`, where Spotify renamed the
  `track` field to `item` and `fields=items.track.*` started returning nothing (#100,
  #106).
- One inaccessible playlist no longer aborts the whole reimport: a 403 on a single
  playlist is logged and skipped (#106).
- MusicBrainz ISRC lookups retry on transient network errors with a backoff instead of
  marking the track permanently unmatched (#99, #108).
- **Check Subsonic** reports the real error — wrong password, wrong path, TLS — instead
  of a generic failure, because the check uses `getMusicFolders()` where `ping()`
  swallowed every exception (#98, #104).
- The `/api/v1/import/*` endpoints and `/api/v1/generate/artist_top_tracks` raised
  `NameError` on every call because `routes.py` used the scheduler without importing
  it.
- The installer no longer writes a redirect URI for a port Spotisub does not publish,
  health-checks `/api/v1/utils/healthcheck`, and leaves the container running after the
  Spotify authorisation instead of stopping it.
- The spotdl and Lidarr clients are created on first use, so a boot with
  `SPOTDL_ENABLED=0` cannot fail while importing them.

### Upgrade notes
- The first automated release is `0.3.8`. The Docker Hub tags `v0.3.7` (no git tag, no
  GitHub Release) and `vv0.3.6` (a typo from the retired script) are artefacts of the
  old local release path. They are left in place but are **not** supported; do not use
  them.
- Sessions are signed with a key persisted in `cache/secret_key`. `SECRET_KEY` in the
  environment takes precedence; clearing `cache/` logs users out once.
- The two recommendation endpoints remain declared but their jobs are not registered:
  Spotify removed `/v1/recommendations` in December 2024.

## [0.3.6] - 2025-12-15

### Added
- Colour-coded output on the Logs page, and a Subsonic REST API check button that
  verifies connectivity from the UI.
- Spotify authorisation can be completed from the running application (the
  `init.py` flow is integrated in the web UI).
- `SUBSONIC_API_VERIFY_SSL` to disable TLS verification, for Navidrome instances
  using a self-signed certificate.

### Changed
- Log level defaults to `INFO`; a flushing log handler keeps `cache/spotisub.log`
  up to date so the Logs page does not lag behind.
- `SUBSONIC_API_BASE_URL` and the Spotify redirect URI are configured from
  `.env` again instead of hard-coded values.

### Fixed
- Logs page: long logging messages no longer break the layout, page width fixed,
  the broken download-logs button was removed.
- Circular import between `spotisub`, `routes` and `generator` that could
  prevent the application from starting.

## [0.3.5] - 2025-06-17

### Added
- `TEXT_COMAPRE_MATCHING_ENABLED` to gate the string-comparison fallback (OFF by
  default), and `PLAYLIST_PREFIX` / `ITEMS_PER_PLAYLIST` tuning.
- `ARTIST_PLAYLIST_ENABLED` to gate artist top-tracks playlists, default OFF.
- Subsonic library cache (`cache/subsonic_cache.pkl`), rebuilt when the library
  song count changes, and `playlist-read-private` in the requested Spotify scopes.

### Changed
- Track matching reworked around MusicBrainz ISRC lookups and the cached
  Subsonic library, with clearer logging of MusicBrainz API errors.

### Removed
- Recommendation playlist generation is disabled: Spotify deprecated the
  `/recommendations` endpoint in December 2024. Scheduled jobs are only modified
  when they are actually registered.

### Fixed
- Playlist items that are not songs (for example podcast episodes) are skipped
  instead of breaking the import of the whole playlist.
- Typo in an environment variable name, and pylint errors.

## [0.3.4] - 2024-12-06

### Added
- `APPLICATION_ROOT` support for serving the app under a sub-path, and
  `LOGIN_DISABLED` for local use without a login.
- Optional spotdl download of tracks that are missing from the Subsonic library.
- ARM images for the published container.

### Fixed
- Assorted bugfixes.

## [0.3.3] - 2024-10-08

### Added
- Tasks page and Logs page, live-updated over websockets.
- Rescan and "reimport everything" actions.
- Search, ordering and pagination on the playlist/song/album/artist lists.

### Changed
- Replaced uwsgi with gunicorn and reworked the job scheduler and the database
  layer.

## [0.3.1] - 2024-09-27

### Added
- First dashboard implementation: overview page, toolbar, song page.
- Configuration table backing the dashboard.

### Changed
- REST endpoints drive the scheduler jobs instead of running work inline.

[0.7.0]: https://github.com/blastbeng/spotisub/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/blastbeng/spotisub/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/blastbeng/spotisub/compare/v0.4.13...v0.5.0
[0.4.13]: https://github.com/blastbeng/spotisub/compare/v0.4.12...v0.4.13
[0.4.12]: https://github.com/blastbeng/spotisub/compare/v0.4.11...v0.4.12
[0.4.11]: https://github.com/blastbeng/spotisub/compare/v0.4.10...v0.4.11
[0.4.10]: https://github.com/blastbeng/spotisub/compare/v0.4.9...v0.4.10
[0.4.9]: https://github.com/blastbeng/spotisub/compare/v0.4.8...v0.4.9
[0.4.8]: https://github.com/blastbeng/spotisub/compare/v0.4.7...v0.4.8
[0.4.7]: https://github.com/blastbeng/spotisub/compare/v0.4.6...v0.4.7
[0.4.6]: https://github.com/blastbeng/spotisub/compare/v0.4.5...v0.4.6
[0.4.5]: https://github.com/blastbeng/spotisub/compare/v0.4.4...v0.4.5
[0.4.4]: https://github.com/blastbeng/spotisub/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/blastbeng/spotisub/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/blastbeng/spotisub/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/blastbeng/spotisub/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/blastbeng/spotisub/compare/v0.3.14...v0.4.0
[0.3.14]: https://github.com/blastbeng/spotisub/compare/v0.3.13...v0.3.14
[0.3.13]: https://github.com/blastbeng/spotisub/compare/v0.3.12...v0.3.13
[0.3.12]: https://github.com/blastbeng/spotisub/compare/v0.3.11...v0.3.12
[0.3.11]: https://github.com/blastbeng/spotisub/compare/v0.3.10...v0.3.11
[0.3.10]: https://github.com/blastbeng/spotisub/compare/v0.3.6...v0.3.10
[0.3.9]: https://github.com/blastbeng/spotisub/compare/v0.3.6...v0.3.9
[0.3.8]: https://github.com/blastbeng/spotisub/compare/v0.3.6...v0.3.8
[0.3.6]: https://github.com/blastbeng/spotisub/compare/v0.3.5...v0.3.6
[0.3.5]: https://github.com/blastbeng/spotisub/compare/v0.3.4...v0.3.5
[0.3.4]: https://github.com/blastbeng/spotisub/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/blastbeng/spotisub/compare/v0.3.1...v0.3.3
[0.3.1]: https://github.com/blastbeng/spotisub/compare/v0.2.5...v0.3.1
