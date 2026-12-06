# REST API reference

Base path: `/api/v1`. Interactive documentation with request/response schemas:
`http://<host>:5183/api/v1/docs/`.

![Swagger UI](../assets/img/swagger.png)

## Import

| Method | Path | Parameters | Response |
|---|---|---|---|
| `GET` | `/import/user_playlist` | none | `{"status":"ok","message":"Importing a random playlist"}` |
| `GET` | `/import/saved_tracks` | none | `{"status":"ok","message":"Importing your saved tracks"}` |

Both start the corresponding scheduler job in a background thread and return immediately.
"Random" is literal: the job imports one playlist, the same one the scheduler would pick.

Both jobs only exist after a library scan has created the matching playlist, so a
`409` with `{"status":"ko","message":"The '…' job is not scheduled. …"}` means the scan
has not finished yet. Nothing was started in that case.

## Generate

| Method | Path | Parameters | Response |
|---|---|---|---|
| `GET` | `/generate/artist_top_tracks` | none | `{"status":"ok","message":"Generating a random artist top tracks playlist"}` |
| `GET` | `/generate/artist_recommendations` | none | `410` `{"status":"ko","message":"…"}` |
| `GET` | `/generate/recommendations` | none | `410` `{"status":"ko","message":"…"}` |

`artist_top_tracks` requires at least one artist playlist to exist, i.e.
`ARTIST_PLAYLIST_ENABLED=1` and a completed `scan_library`. Otherwise it answers `409`
and starts nothing.

!!! warning "Recommendations are gone upstream"

    Spotify removed `/v1/recommendations` in December 2024. The two recommendation
    endpoints are kept as explicit tombstones: they answer `410 Gone` with the reason,
    and never start a job. Do not build automation on them.

## Utils

| Method | Path | Parameters | Response |
|---|---|---|---|
| `GET` | `/utils/healthcheck` | none | `Ok!` (plain text) |

The healthcheck is also what the container `HEALTHCHECK` uses. It does **not** verify
Spotify or Subsonic connectivity — use **Check Subsonic** in the UI for that.

## Errors

Every API error answers JSON `{"status":"ko","message":"…"}` with a real HTTP status:

- `200` — accepted, job started.
- `206` — "no artists found in your library" for the artist endpoints (the request was
  valid but there is nothing to do).
- `409` — the scheduler job this endpoint starts is not registered (run a library scan,
  or set `ARTIST_PLAYLIST_ENABLED=1` for artist top tracks). Nothing was started.
- `410` — the endpoint is retired upstream (the recommendation endpoints).
- `500` — an unhandled error. The traceback goes to **System → Logs**; the response does
  not contain it.

## curl recipes

```bash
# healthcheck
curl -fsS http://127.0.0.1:5183/api/v1/utils/healthcheck

# start a Liked Songs import
curl -fsS http://127.0.0.1:5183/api/v1/import/saved_tracks

# start one artist top-tracks playlist
curl -fsS http://127.0.0.1:5183/api/v1/generate/artist_top_tracks
```

There is no endpoint to rescan a **specific** playlist by UUID; use the web interface for
that, or call `import/user_playlist` repeatedly.
