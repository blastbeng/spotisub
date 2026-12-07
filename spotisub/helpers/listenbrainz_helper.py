"""Spotisub ListenBrainz helper"""
import logging
import os
import re
import threading

import requests

from spotisub import constants
from spotisub.exceptions import ListenBrainzException


API_URL = "https://api.listenbrainz.org/1"
USER_AGENT = "spotisub (https://github.com/blastbeng/spotisub)"
REQUEST_TIMEOUT_SECONDS = 30
PLAYLIST_PAGE_SIZE = 100
JSPF_TRACK_EXTENSION = "https://musicbrainz.org/doc/jspf#track"

UUID_PATTERN = r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'
PLAYLIST_MBID_RE = re.compile(r'/playlist/(' + UUID_PATTERN + ')')
RECORDING_MBID_RE = re.compile(r'/recording/(' + UUID_PATTERN + ')')
SPOTIFY_TRACK_RE = re.compile(r'open\.spotify\.com/track/([A-Za-z0-9]+)')

# Prefix used for the synthetic Spotify-like identifiers of ListenBrainz
# tracks/artists/albums. They are stored in the spotify_uri columns (they are
# only used as stable, unique keys) and are never sent to the Spotify API.
LBZ_URI_PREFIX = "lbz:"


def get_username():
    """Return the configured ListenBrainz username (empty when unset)."""
    return (os.environ.get(
        constants.LISTENBRAINZ_USER,
        constants.LISTENBRAINZ_USER_DEFAULT_VALUE) or "").strip()


def get_token():
    """Return the optional ListenBrainz user token (empty when unset)."""
    return (os.environ.get(
        constants.LISTENBRAINZ_TOKEN,
        constants.LISTENBRAINZ_TOKEN_DEFAULT_VALUE) or "").strip()


def is_enabled():
    """Whether ListenBrainz playlist import is enabled and configured."""
    if os.environ.get(
            constants.LISTENBRAINZ_ENABLED,
            constants.LISTENBRAINZ_ENABLED_DEFAULT_VALUE) != "1":
        return False
    return get_username() != ""


def _headers() -> dict:
    headers = {"User-Agent": USER_AGENT}
    token = get_token()
    if token != "":
        headers["Authorization"] = "Token " + token
    return headers


def _get(path: str, params: dict | None = None) -> dict:
    """Perform a GET against the ListenBrainz API and return the JSON payload.

    The API answers a non-JSON page (HTML) when a client is rate-limited or
    challenged by its bot protection. That is reported as a domain exception
    instead of a JSON decoding error, so the job log says what happened.
    """
    response = requests.get(
        API_URL + path,
        params=params,
        headers=_headers(),
        timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    if "json" not in response.headers.get("Content-Type", "").lower():
        raise ListenBrainzException(
            "ListenBrainz answered with a non-JSON page (HTTP " +
            str(response.status_code) +
            "). The API rate limited this client or asked for a browser "
            "check: retry later, or set LISTENBRAINZ_TOKEN.")
    return response.json()


def extract_playlist_mbid(identifier: str) -> str | None:
    """Extract the playlist MBID from a JSPF playlist identifier URL."""
    if not identifier:
        return None
    match = PLAYLIST_MBID_RE.search(str(identifier))
    if match is None:
        return None
    return match.group(1).lower()


def extract_recording_mbid(track: dict) -> str | None:
    """Extract the recording MBID from a JSPF track identifier list."""
    identifiers = track.get("identifier") or []
    if isinstance(identifiers, str):
        identifiers = [identifiers]
    for identifier in identifiers:
        match = RECORDING_MBID_RE.search(str(identifier))
        if match is not None:
            return match.group(1).lower()
    return None


def extract_spotify_track_id(track: dict) -> str | None:
    """Extract the Spotify track id from a JSPF track, when present."""
    identifiers = track.get("identifier") or []
    if isinstance(identifiers, str):
        identifiers = [identifiers]
    for identifier in identifiers:
        match = SPOTIFY_TRACK_RE.search(str(identifier))
        if match is not None:
            return match.group(1)
    metadata = _track_metadata(track)
    spotify_id = metadata.get("spotify_id")
    if spotify_id:
        return str(spotify_id).strip()
    return None


def _track_metadata(track: dict) -> dict:
    extension = track.get("extension") or {}
    track_extension = extension.get(JSPF_TRACK_EXTENSION) or {}
    return track_extension.get("additional_metadata") or {}


def get_artist_names(track: dict) -> list:
    """Return the credited artist names of a JSPF track."""
    names = []
    for artist in _track_metadata(track).get("artists") or []:
        name = (artist.get("artist_credit_name") or "").strip()
        if name != "":
            names.append(name)
    if not names:
        creator = (track.get("creator") or "").strip()
        if creator != "":
            names.append(creator)
    return names


def get_artist_mbids(track: dict) -> list:
    """Return the artist MBIDs of a JSPF track."""
    mbids = []
    for artist in _track_metadata(track).get("artists") or []:
        mbid = (artist.get("artist_mbid") or "").strip()
        if mbid != "":
            mbids.append(mbid.lower())
    return mbids


def get_release_mbid(track: dict) -> str | None:
    """Return the release MBID of a JSPF track, when present."""
    metadata = _track_metadata(track)
    for key in ("release_mbid", "caa_release_mbid"):
        mbid = (metadata.get(key) or "").strip()
        if mbid != "":
            return mbid.lower()
    return None


def convert_track(track: dict) -> dict | None:
    """Convert a JSPF track into the Spotify-like dict used by the matcher.

    The matcher (and the database layer that persists matches) expects the
    Spotify track shape: `name`, `artists`, `album`, `external_ids`, `uri`.
    ListenBrainz tracks carry a MusicBrainz recording MBID and often no
    Spotify identifier, so the MBID is kept in `listenbrainz_mbid` and used
    to look the recording up in the Subsonic cache directly.
    Returns None when the track cannot be identified well enough to import.
    """
    if not isinstance(track, dict):
        return None
    title = (track.get("title") or "").strip()
    artist_names = get_artist_names(track)
    if title == "" or not artist_names:
        return None
    recording_mbid = extract_recording_mbid(track)
    spotify_id = extract_spotify_track_id(track)
    if recording_mbid is None and spotify_id is None:
        return None

    converted = {
        "name": title,
        "artists": [{"name": artist_names[0]}],
        "album": {"name": (track.get("album") or "").strip()},
        "external_ids": {"isrc": None},
        "type": "track",
    }
    artist_mbids = get_artist_mbids(track)
    if artist_mbids:
        converted["artists"][0]["uri"] = LBZ_URI_PREFIX + "artist:" + artist_mbids[0]
    else:
        converted["artists"][0]["uri"] = LBZ_URI_PREFIX + "artist:" + artist_names[0]
    release_mbid = get_release_mbid(track)
    if release_mbid is not None:
        converted["album"]["uri"] = LBZ_URI_PREFIX + "release:" + release_mbid
    else:
        converted["album"]["uri"] = LBZ_URI_PREFIX + "release:" + converted["album"]["name"]

    if recording_mbid is not None:
        converted["listenbrainz_mbid"] = recording_mbid
    if spotify_id is not None:
        converted["id"] = spotify_id
        converted["uri"] = "spotify:track:" + spotify_id
        converted["external_urls"] = {
            "spotify": "https://open.spotify.com/track/" + spotify_id}
    else:
        converted["uri"] = LBZ_URI_PREFIX + "recording:" + recording_mbid
    return converted


def playlist_tracks(playlist: dict) -> list:
    """Convert every importable track of a JSPF playlist."""
    tracks = []
    for track in playlist.get("track") or []:
        converted = convert_track(track)
        if converted is None:
            logging.debug(
                '(%s) Skipping ListenBrainz track without a MusicBrainz recording or Spotify id',
                str(threading.current_thread().ident))
            continue
        tracks.append(converted)
    return tracks


def get_user_playlists() -> list:
    """Return the playlists created by the configured user as dicts.

    Each entry is `{"mbid": <playlist mbid>, "title": <playlist title>}`.
    The playlist list endpoint returns the tracks stripped, so playlists have
    to be fetched one by one with `get_playlist`.
    """
    username = get_username()
    playlists = []
    offset = 0
    while True:
        payload = _get(
            "/user/" + username + "/playlists",
            params={"count": PLAYLIST_PAGE_SIZE, "offset": offset})
        chunk = payload.get("playlists") or []
        for entry in chunk:
            playlist = entry.get("playlist") or {}
            mbid = extract_playlist_mbid(playlist.get("identifier"))
            title = (playlist.get("title") or "").strip()
            if mbid is None or title == "":
                continue
            playlists.append({"mbid": mbid, "title": title})
        offset += len(chunk)
        if len(chunk) == 0 or offset >= int(payload.get("playlist_count") or 0):
            break
    return playlists


def get_playlist(playlist_mbid: str) -> dict:
    """Fetch a single JSPF playlist (with its tracks) from ListenBrainz."""
    payload = _get("/playlist/" + playlist_mbid)
    return payload.get("playlist") or {}
