# ListenBrainz

[ListenBrainz](https://listenbrainz.org/) is an open, community-run listening history
service. Its *Weekly Jams* and *Weekly Exploration* playlists are rebuilt every week
from what you actually listen to, and every track in them carries a MusicBrainz
recording MBID.

Spotisub can import those playlists into your music server, exactly like the Spotify
ones: one Subsonic playlist per ListenBrainz playlist, refreshed on a schedule, with
the usual *Missing* page and ignore flags.

## Why match through ListenBrainz at all

The Spotify import path has to guess: an ISRC is resolved to MusicBrainz MBIDs, then
looked up in your library. A ListenBrainz playlist already **is** a list of recording
MBIDs, so the match is a dictionary lookup — no Spotify call per track, no MusicBrainz
rate limit, and no false positives from fuzzy titles.

The trade-off is the same one the rest of Spotisub has: your files need
`musicBrainzId` tags (Picard writes the recording MBID there) for the MBID lookup to
find them. Tracks without a matching tag are listed as missing; with
`TEXT_COMAPRE_MATCHING_ENABLED=1` they are retried with the title/artist comparison.

## Configuration

```ini
LISTENBRAINZ_ENABLED=1
LISTENBRAINZ_USER=your-listenbrainz-username
LISTENBRAINZ_TOKEN=            # only for private playlists
LISTENBRAINZ_GEN_SCHED=6       # hours between refreshes, 0 disables the job
```

`LISTENBRAINZ_USER` is the name in your ListenBrainz profile URL
(`https://listenbrainz.org/user/<name>/`). A token is only required when the playlists
you want are private: create one at
<https://listenbrainz.org/settings/> and paste it into `LISTENBRAINZ_TOKEN`. Without a
token Spotisub reads the public playlists only.

Spotify credentials are still required: the dashboard, the matching pipeline and the
database schema are Spotify-shaped, and ListenBrainz tracks are stored in the same
tables.

## What gets imported

Spotisub asks ListenBrainz for the playlists **created by** the configured user
(`/1/user/<name>/playlists`), then fetches each playlist to read its tracks. Every
playlist becomes a row in the dashboard and a Subsonic playlist named
`<PLAYLIST_PREFIX><playlist title>`; the playlist MBID is stored as the row's import
argument, so renaming a playlist on ListenBrainz renames it here instead of creating a
duplicate.

Tracks that have neither a MusicBrainz recording MBID nor a Spotify identifier cannot
be identified and are skipped with a log line. Tracks that do carry a Spotify
identifier are additionally enriched through Spotify, which gives them an ISRC and
makes the normal Spotify matching path available as a fallback.

## Scheduling

The job id is `listenbrainz_playlists`. Like the Spotify jobs, each interval imports
**one** playlist, picked at random, to stay polite with the APIs:

- `init_jobs` (every hour, and at container start) discovers new ListenBrainz
  playlists and creates their empty rows.
- `scan_library` (every 24 hours, and at container start) does the same for the
  library scan.
- **Rescan** on a single playlist re-imports just that one.
- **Reimport All** refreshes every ListenBrainz playlist.

`LISTENBRAINZ_GEN_SCHED=0` unregisters the job; the playlists stay in the dashboard and
can still be rescanned manually.

## Removing a playlist

Delete the Subsonic playlist from your server and ignore it from the dashboard, or
disable the integration. Spotisub never deletes a ListenBrainz playlist on the server
unless it resolves to zero matched tracks (the same rule as for Spotify playlists).
