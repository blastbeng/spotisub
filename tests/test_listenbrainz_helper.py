"""Tests for the ListenBrainz playlist import (issue #93).

ListenBrainz playlists are JSPF documents whose tracks carry a MusicBrainz
recording MBID and usually no Spotify identifier. The import path therefore
has to do two things the Spotify path never did:

1. turn a JSPF track into the Spotify-shaped dict the matcher and the
   database layer expect, keeping the recording MBID so no Spotify or
   MusicBrainz call is needed;
2. resolve that MBID straight from the Subsonic cache instead of resolving
   an ISRC first.

The Spotify-shaped helpers are exercised for real against a throwaway
SQLite database (see conftest); only HTTP and the Subsonic connection are
faked.
"""
import pytest

from spotisub import constants, database, generator
from spotisub.classes import ComparisonHelper
from spotisub.helpers import listenbrainz_helper, musicbrainz_helper
from spotisub.helpers import subsonic_helper


RECORDING_MBID = "8f3471b5-7e6a-48da-86a9-c1c07a0f47ae"
RELEASE_MBID = "bf9e91ea-8029-4a04-a26a-224e00a83266"
ARTIST_MBID = "db92a151-1ac2-438b-bc43-b82e149ddd50"
PLAYLIST_MBID = "bf088eb5-b0fb-4536-b9e6-32ff8604278d"


def _jspf_track(**overrides):
    """A JSPF track, shaped like the real ListenBrainz payload."""
    track = {
        "title": "Never Gonna Give You Up",
        "creator": "Rick Astley",
        "album": "Whenever You Need Somebody",
        "identifier": ["https://musicbrainz.org/recording/" + RECORDING_MBID],
        "extension": {
            listenbrainz_helper.JSPF_TRACK_EXTENSION: {
                "additional_metadata": {
                    "artists": [
                        {"artist_credit_name": "Rick Astley",
                         "artist_mbid": ARTIST_MBID,
                         "join_phrase": ""},
                    ],
                    "caa_release_mbid": RELEASE_MBID,
                },
            },
        },
    }
    track.update(overrides)
    return track


def _jspf_playlist(tracks):
    return {
        "title": "Top Discoveries of 2023 for listenbrainz",
        "identifier": "https://listenbrainz.org/playlist/" + PLAYLIST_MBID,
        "track": tracks,
    }


@pytest.fixture
def listenbrainz_enabled(monkeypatch):
    """Enable the integration for a ListenBrainz user."""
    monkeypatch.setenv(constants.LISTENBRAINZ_ENABLED, "1")
    monkeypatch.setenv(constants.LISTENBRAINZ_USER, "listenbrainz")
    monkeypatch.delenv(constants.LISTENBRAINZ_TOKEN, raising=False)


class RecordingScheduler:
    """Stand-in scheduler that records the calls a job makes on itself."""

    def __init__(self, has_job=True):
        self._has_job = has_job
        self.removed = []
        self.modified = []
        self.added = []

    def get_job(self, id=None):  # pylint: disable=redefined-builtin
        """Report the job as registered (or not) without a real scheduler."""
        return object() if self._has_job else None

    def remove_job(self, id=None):  # pylint: disable=redefined-builtin
        """Record a removal."""
        self.removed.append(id)

    def modify_job(self, id=None, args=None):  # pylint: disable=redefined-builtin
        """Record a reschedule."""
        self.modified.append((id, args))

    def add_job(self, **kwargs):
        """Record a registration."""
        self.added.append(kwargs)


def test_playlist_mbid_is_extracted_from_the_identifier_url():
    """The JSPF playlist identifier is a listenbrainz.org URL."""
    assert listenbrainz_helper.extract_playlist_mbid(
        "https://listenbrainz.org/playlist/" + PLAYLIST_MBID) == PLAYLIST_MBID
    assert listenbrainz_helper.extract_playlist_mbid("") is None
    assert listenbrainz_helper.extract_playlist_mbid(
        "https://listenbrainz.org/playlist/not-a-uuid") is None


def test_enabled_requires_both_the_switch_and_a_username(monkeypatch):
    """LISTENBRAINZ_ENABLED=1 alone is not enough: a user is needed."""
    monkeypatch.setenv(constants.LISTENBRAINZ_ENABLED, "1")
    monkeypatch.delenv(constants.LISTENBRAINZ_USER, raising=False)
    assert listenbrainz_helper.is_enabled() is False

    monkeypatch.setenv(constants.LISTENBRAINZ_USER, "someone")
    assert listenbrainz_helper.is_enabled() is True

    monkeypatch.setenv(constants.LISTENBRAINZ_ENABLED, "0")
    assert listenbrainz_helper.is_enabled() is False


def test_jspf_track_is_converted_to_the_spotify_track_shape():
    """A track without a Spotify id keeps its recording MBID and gets lbz: keys."""
    converted = listenbrainz_helper.convert_track(_jspf_track())

    assert converted["name"] == "Never Gonna Give You Up"
    assert converted["artists"][0]["name"] == "Rick Astley"
    assert converted["artists"][0]["uri"] == "lbz:artist:" + ARTIST_MBID
    assert converted["album"]["name"] == "Whenever You Need Somebody"
    assert converted["album"]["uri"] == "lbz:release:" + RELEASE_MBID
    assert converted["uri"] == "lbz:recording:" + RECORDING_MBID
    assert converted["listenbrainz_mbid"] == RECORDING_MBID
    assert "id" not in converted
    assert converted["external_ids"]["isrc"] is None


def test_jspf_track_with_a_spotify_identifier_is_enrichable():
    """A Spotify URL in the identifiers keeps the normal Spotify path alive."""
    track = _jspf_track(
        identifier=["https://musicbrainz.org/recording/" + RECORDING_MBID,
                    "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"])
    converted = listenbrainz_helper.convert_track(track)

    assert converted["id"] == "4cOdK2wGLETKBW3PvgPWqT"
    assert converted["uri"] == "spotify:track:4cOdK2wGLETKBW3PvgPWqT"
    assert converted["external_urls"]["spotify"].endswith("4cOdK2wGLETKBW3PvgPWqT")
    assert converted["listenbrainz_mbid"] == RECORDING_MBID


def test_tracks_that_cannot_be_identified_are_skipped():
    """No title, no artist, or no MBID/Spotify id means the track is dropped."""
    assert listenbrainz_helper.convert_track(_jspf_track(title="")) is None
    assert listenbrainz_helper.convert_track(
        _jspf_track(identifier=[], creator="")
    ) is None
    assert listenbrainz_helper.convert_track(
        _jspf_track(identifier=["https://example.com/nothing"])
    ) is None
    assert listenbrainz_helper.convert_track("not a dict") is None


def test_playlist_tracks_uses_the_first_credited_artist():
    """A feat. track uses the first credited artist, like Spotify's artist[0]."""
    track = _jspf_track(creator="aespa feat. nævis")
    track["extension"][listenbrainz_helper.JSPF_TRACK_EXTENSION][
        "additional_metadata"]["artists"] = [
            {"artist_credit_name": "aespa", "artist_mbid": ARTIST_MBID,
             "join_phrase": " feat. "},
            {"artist_credit_name": "nævis", "artist_mbid": "278d7420-2413-4fa5-ae63-5ad67412a470",
             "join_phrase": ""},
        ]
    converted = listenbrainz_helper.playlist_tracks(_jspf_playlist([track]))
    assert [item["artists"][0]["name"] for item in converted] == ["aespa"]


def test_get_user_playlists_follows_the_pagination_and_skips_junk(
        monkeypatch, listenbrainz_enabled):
    """The list endpoint strips the tracks but pages over the playlists."""
    pages = {
        0: {
            "playlist_count": 2,
            "playlists": [
                {"playlist": {
                    "title": "Weekly Jams",
                    "identifier": "https://listenbrainz.org/playlist/" + PLAYLIST_MBID}},
                {"playlist": {"title": "Broken", "identifier": "nope"}},
            ],
        },
        2: {"playlist_count": 2, "playlists": []},
    }

    def fake_get(path, params=None):
        assert path == "/user/listenbrainz/playlists"
        return pages[params["offset"]]

    monkeypatch.setattr(listenbrainz_helper, "_get", fake_get)

    playlists = listenbrainz_helper.get_user_playlists()

    assert playlists == [{"mbid": PLAYLIST_MBID, "title": "Weekly Jams"}]


def test_a_non_json_answer_is_reported_as_a_domain_error(monkeypatch):
    """ListenBrainz answers an HTML browser check instead of JSON sometimes."""
    class _FakeResponse:
        status_code = 200
        headers = {"Content-Type": "text/html; charset=utf-8"}

        def raise_for_status(self):
            """A 200 has nothing to raise."""

    monkeypatch.setattr(
        listenbrainz_helper.requests, "get", lambda *a, **k: _FakeResponse())

    with pytest.raises(listenbrainz_helper.ListenBrainzException):
        listenbrainz_helper._get("/user/listenbrainz/playlists")  # pylint: disable=protected-access


def test_get_playlist_unwraps_the_playlist_object(monkeypatch):
    """The single-playlist endpoint wraps the JSPF document."""
    monkeypatch.setattr(
        listenbrainz_helper, "_get",
        lambda path, params=None: {"playlist": _jspf_playlist([])})
    assert listenbrainz_helper.get_playlist(PLAYLIST_MBID)["track"] == []


def test_listenbrainz_mbid_is_used_without_asking_musicbrainz(monkeypatch):
    """The recording MBID is already known: no ISRC resolution at all."""
    def fail(*_args, **_kwargs):
        raise AssertionError("MusicBrainz must not be queried for ListenBrainz tracks")

    monkeypatch.setattr(musicbrainz_helper, "get_mbids_from_isrc", fail)
    converted = listenbrainz_helper.convert_track(_jspf_track())

    assert subsonic_helper.get_track_mbids(converted) == [RECORDING_MBID]


def test_spotify_tracks_still_resolve_their_isrc(monkeypatch):
    """The ISRC path is untouched for normal Spotify tracks."""
    calls = []

    def fake_isrc(isrc):
        calls.append(isrc)
        return ["mbid-from-isrc"]

    monkeypatch.setattr(musicbrainz_helper, "get_mbids_from_isrc", fake_isrc)
    track = {
        "name": "Song",
        "artists": [{"name": "Artist"}],
        "album": {"name": "Album"},
        "external_ids": {"isrc": "GBUM71029604"},
        "uri": "spotify:track:abc",
    }
    assert subsonic_helper.get_track_mbids(track) == ["mbid-from-isrc"]
    assert calls == ["GBUM71029604"]


def test_listenbrainz_track_matches_the_library_by_mbid():
    """A converted ListenBrainz track matches through the Subsonic MBID map."""
    converted = listenbrainz_helper.convert_track(_jspf_track())
    playlist_info = {
        "name": "Top Discoveries",
        "prefix": "Spotisub - ",
        "type": constants.JOB_LB_ID,
        "import_arg": PLAYLIST_MBID,
        "spotify_uri": None,
    }
    playlist_info["uuid"] = database.create_playlist(playlist_info).uuid

    helper = ComparisonHelper(
        track=converted,
        artist_spotify=converted["artists"][0],
        found=False,
        excluded=False,
        song_ids=[],
        track_helper=[])
    subsonic_song = {
        "id": "42",
        "title": "Never Gonna Give You Up",
        "artist": "Rick Astley",
        "album": "Whenever You Need Somebody",
    }

    helper = subsonic_helper.match_with_subsonic_track(
        helper, playlist_info, [], {RECORDING_MBID: subsonic_song})

    assert helper.song_ids == ["42"]
    assert helper.found is True


class _FakeSubsonicConnection:
    """Stand-in for libsonic.Connection that records playlist writes."""

    def __init__(self):
        self.playlist_writes = []
        self.created_playlists = []

    def getPlaylists(self):
        """Answer the playlist listing like libsonic does."""
        return {"playlists": {"playlist": [
            {"id": "pl-1", "name": "Spotisub - Weekly Jams"}]}}

    def getPlaylist(self, playlist_id):
        """Answer an existing playlist, empty for now."""
        return {"playlist": {"id": playlist_id,
                             "name": "Spotisub - Weekly Jams", "entry": []}}

    def createPlaylist(self, name=None, songIds=None, playlistId=None):
        """Record the write instead of calling the server."""
        if playlistId is None:
            self.created_playlists.append(list(songIds or []))
        else:
            self.playlist_writes.append((playlistId, list(songIds or [])))


def test_write_playlist_persists_a_listenbrainz_track(monkeypatch):
    """The synthetic lbz: identifiers satisfy the existing database layer."""
    from spotisub.classes import SubsonicCache  # pylint: disable=import-outside-toplevel

    connection = _FakeSubsonicConnection()
    subsonic_song = {
        "id": "42",
        "title": "Never Gonna Give You Up",
        "artist": "Rick Astley",
        "album": "Whenever You Need Somebody",
    }
    monkeypatch.setattr(
        subsonic_helper, "check_pysonic_connection", lambda: connection)
    monkeypatch.setattr(
        subsonic_helper, "check_and_get_subsonic_cache",
        lambda: SubsonicCache(1, {RECORDING_MBID: subsonic_song}))
    playlist_info = {
        "name": "Weekly Jams",
        "prefix": "Spotisub - ",
        "type": constants.JOB_LB_ID,
        "import_arg": PLAYLIST_MBID,
        "spotify_uri": None,
    }
    playlist_info["uuid"] = database.create_playlist(playlist_info).uuid

    subsonic_helper.write_playlist(
        None, playlist_info,
        {"tracks": [listenbrainz_helper.convert_track(_jspf_track())]})

    assert connection.playlist_writes == [("pl-1", ["42"])]
    songs, count = database.select_all_songs(playlist_uuid=playlist_info["uuid"])
    assert count == 1
    assert songs[0].spotify_song_uri == "lbz:recording:" + RECORDING_MBID


def test_scan_creates_one_row_per_playlist(monkeypatch, listenbrainz_enabled):
    """Discovery is idempotent and stores the playlist MBID as import_arg."""
    monkeypatch.setattr(
        listenbrainz_helper, "get_user_playlists",
        lambda: [{"mbid": PLAYLIST_MBID, "title": "Weekly Jams"}])

    generator.scan_listenbrainz_playlists()
    generator.scan_listenbrainz_playlists()

    rows = database.select_playlist_info_by_type(constants.JOB_LB_ID)
    assert len(rows) == 1
    assert rows[0].subsonic_playlist_name == "Weekly Jams"
    assert rows[0].import_arg == PLAYLIST_MBID


def test_scan_does_nothing_when_the_integration_is_off(monkeypatch):
    """A disabled integration never calls ListenBrainz."""
    monkeypatch.setenv(constants.LISTENBRAINZ_ENABLED, "0")
    monkeypatch.setattr(
        listenbrainz_helper, "get_user_playlists",
        lambda: pytest.fail("ListenBrainz must not be queried when disabled"))

    generator.scan_listenbrainz_playlists()

    assert database.select_playlist_info_by_type(constants.JOB_LB_ID) == []


def test_import_writes_every_playlist_and_reschedules_itself(
        monkeypatch, listenbrainz_enabled):
    """One run imports the rows and hands the job a new random uuid."""
    recorder = RecordingScheduler()
    monkeypatch.setattr(generator, "scheduler", recorder)
    written = []

    def fake_get_playlist(playlist_mbid):
        assert playlist_mbid == PLAYLIST_MBID
        return _jspf_playlist([_jspf_track()])

    monkeypatch.setattr(listenbrainz_helper, "get_playlist", fake_get_playlist)
    monkeypatch.setattr(
        generator.spotipy_helper, "get_spotipy_client", lambda: None)
    monkeypatch.setattr(
        generator.subsonic_helper, "write_playlist",
        lambda sp, playlist_info, results: written.append(
            (playlist_info, results)))
    playlist_info = {
        "name": "Weekly Jams",
        "prefix": "Spotisub - ",
        "type": constants.JOB_LB_ID,
        "import_arg": PLAYLIST_MBID,
        "spotify_uri": None,
    }
    playlist_uuid = database.create_playlist(playlist_info).uuid

    generator.listenbrainz_playlists_run()

    assert len(written) == 1
    assert written[0][0]["uuid"] == playlist_uuid
    assert len(written[0][1]["tracks"]) == 1
    assert recorder.modified == [
        (constants.JOB_LB_ID, [playlist_uuid])]


def test_disabled_schedule_removes_the_job(monkeypatch, listenbrainz_enabled):
    """LISTENBRAINZ_GEN_SCHED=0 unregisters the job after a run."""
    recorder = RecordingScheduler()
    monkeypatch.setattr(generator, "scheduler", recorder)
    monkeypatch.setenv(constants.LISTENBRAINZ_GEN_SCHED, "0")
    monkeypatch.setattr(
        generator.database, "select_playlist_info_by_type", lambda _type: [])

    generator.listenbrainz_playlists_run()

    assert recorder.removed == [constants.JOB_LB_ID]


def test_init_registers_the_job_only_when_configured(monkeypatch,
                                                     listenbrainz_enabled):
    """init_listenbrainz_playlists creates the interval job for a known row."""
    recorder = RecordingScheduler(has_job=False)
    monkeypatch.setattr(generator, "scheduler", recorder)
    playlist_info = {
        "name": "Weekly Jams",
        "prefix": "Spotisub - ",
        "type": constants.JOB_LB_ID,
        "import_arg": PLAYLIST_MBID,
        "spotify_uri": None,
    }
    database.create_playlist(playlist_info)

    generator.init_listenbrainz_playlists()

    assert len(recorder.added) == 1
    assert recorder.added[0]["id"] == constants.JOB_LB_ID
    assert recorder.added[0]["args"] == [
        database.select_playlist_info_by_type(constants.JOB_LB_ID)[0].uuid]


def test_rescan_dispatches_the_listenbrainz_job(monkeypatch, listenbrainz_enabled):
    """Rescan on a ListenBrainz playlist runs its own job."""
    dispatched = []
    monkeypatch.setattr(
        generator, "run_job_now",
        lambda *args: dispatched.append(args))
    playlist_info = {
        "name": "Weekly Jams",
        "prefix": "Spotisub - ",
        "type": constants.JOB_LB_ID,
        "import_arg": PLAYLIST_MBID,
        "spotify_uri": None,
    }
    playlist_uuid = database.create_playlist(playlist_info).uuid

    generator.reimport(playlist_uuid)

    assert len(dispatched) == 1
    assert dispatched[0][1] is generator.listenbrainz_playlists
    assert dispatched[0][3] == [playlist_uuid]
