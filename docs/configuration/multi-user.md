# Multi-user

Spotisub is single-tenant by default: one dashboard account, and the
`SUBSONIC_*` and Spotify credentials from the environment are used for every
import. With `MULTI_USER_ENABLED=1` each dashboard account brings its own
credentials and manages its own playlists.

## What changes when it is enabled

| Area | Single-tenant (default) | Multi-user (`MULTI_USER_ENABLED=1`) |
|---|---|---|
| Dashboard accounts | The first account only; `/register` closes afterwards | `/register` stays open |
| Subsonic server | `SUBSONIC_API_*` for the whole install | Each account fills its own server, user and password in **Settings**; the environment values remain the fallback for empty fields |
| Spotify | One token in `cache/spotipy_cache` | Each account authorises its own Spotify account (**Settings → Connect Spotify**); tokens live in `cache/users/<id>/spotipy_cache` |
| MBID cache | `cache/subsonic_cache.pkl` | One cache per account under `cache/users/<id>/`, rebuilt when that library changes |
| Playlists | `Spotisub - <name>` | `Spotisub - <username> - <name>`, owned by that account |
| Scheduled imports | One run | One run per configured account, each in its own context |

## Enabling it

1. Set `MULTI_USER_ENABLED=1` and restart the container.
2. Log in as the existing account, open **Settings** and save your Subsonic
   server. Connect Spotify if the token cache is empty.
3. Create the other accounts on `/register`; each one saves its own Subsonic
   credentials and connects its own Spotify account.
4. Use **Check Subsonic** to validate an account's credentials, then
   **Library → Rescan** to create its empty playlists.

## Behaviour worth knowing

- Playlists created **before** enabling multi-user have no owner and stay
  visible to every account. They keep working against the environment
  credentials. New imports are scoped to the importing account.
- Renaming a Spotify playlist does not rename a Spotisub playlist: the stored
  name (with its owner prefix) is authoritative, so imports keep updating the
  same Subsonic playlist instead of creating a second one.
- The **ListenBrainz** integration and the artist top-tracks playlists are
  still install-level: they use the environment credentials and run once for
  the whole installation.
- Credentials are stored in the account's cache directory, in a `0600` file
  readable only by the Spotisub process — the same model as the Spotify token
  cache. Back up `cache/` and you have backed up the accounts too.
- Removing an account's playlist from the Subsonic server is still detected by
  the 8-hour cleanup, per account.
