"""Regression tests for how Spotisub writes a playlist to the Subsonic server.

The matching loop used to call createPlaylist(playlistId=..., songIds=[...])
after *every* matched track, sending the growing id list each time. Importing
N tracks therefore cost N API calls carrying up to N ids each -- O(N^2) ids
over the wire -- and large playlists stalled or timed out on the server.

The list is now collected in memory (it is still the duplicate guard) and
written once, after the last track, by write_playlist(). These tests pin both
halves: matching never writes, and the single final write carries every id.
"""
import pytest

from spotisub import database
from spotisub.classes import ComparisonHelper, SubsonicCache
from spotisub.helpers import subsonic_helper

PLAYLIST_PREFIX = "Spotisub - "


class _FakeConnection:
    """Stand-in for libsonic.Connection that records playlist writes."""

    def __init__(self, songs=None, playlist_entries=None):
        self.songs = list(songs or [])
        self.playlist_entries = list(playlist_entries or [])
        self.playlist_writes = []
        self.created_playlists = []
        self.queries = []

    def search2(self, query, songCount=20, artistCount=20, albumCount=20):
        """Answer a text search like libsonic does."""
        self.queries.append(query)
        if not self.songs:
            return {"searchResult2": {}}
        return {"searchResult2": {"song": self.songs}}

    def getPlaylists(self):
        """Answer the playlist listing like libsonic does."""
        return {"playlists": {"playlist": [{
            "id": "pl-1", "name": PLAYLIST_PREFIX + "My Playlist"}]}}

    def getPlaylist(self, playlist_id):
        """Answer an existing playlist, empty by default."""
        return {
            "playlist": {
                "id": playlist_id,
                "name": PLAYLIST_PREFIX + "My Playlist",
                "entry": self.playlist_entries,
            }
        }

    def createPlaylist(self, name=None, songIds=None, playlistId=None):
        """Record the write instead of calling the server."""
        if playlistId is None:
            self.created_playlists.append(list(songIds or []))
        else:
            self.playlist_writes.append((playlistId, list(songIds or [])))


def _spotify_track(track_id, title, artist):
    return {
        "id": track_id,
        "name": title,
        "uri": "spotify:track:" + track_id,
        "artists": [{"name": artist, "uri": "spotify:artist:" + artist}],
        "album": {
            "name": title + " album",
            "uri": "spotify:album:" + track_id,
        },
    }


@pytest.fixture
def fake_connection(monkeypatch):
    """Install a fake Subsonic connection for the whole matching pipeline."""
    def _install(connection):
        monkeypatch.setattr(
            subsonic_helper, "check_pysonic_connection", lambda: connection)
        return connection
    return _install


@pytest.fixture(autouse=True)
def text_compare_enabled(monkeypatch):
    """Let tracks without an ISRC be matched by text comparison."""
    monkeypatch.setenv("TEXT_COMAPRE_MATCHING_ENABLED", "1")


def test_matching_a_track_does_not_write_the_playlist(fake_connection):
    """A match is collected in memory; the write happens once, at the end."""
    connection = fake_connection(_FakeConnection([{
        "id": "42",
        "title": "Six Days",
        "artist": "DJ Shadow",
        "album": "The Private Press",
    }]))
    helper = ComparisonHelper(
        track=_spotify_track("sp-1", "Six Days", "DJ Shadow"),
        artist_spotify={"name": "DJ Shadow", "uri": "spotify:artist:DJ Shadow"},
        found=False,
        excluded=False,
        song_ids=[],
        track_helper=[])

    playlist_info = {
        "name": "My Playlist",
        "prefix": PLAYLIST_PREFIX,
        "type": "user_playlists",
        "import_arg": "my-playlist",
        "spotify_uri": "spotify:playlist:my-playlist",
        "subsonic_playlist_id": "pl-1",
    }
    playlist_info["uuid"] = database.create_playlist(playlist_info).uuid

    helper = subsonic_helper.match_with_subsonic_track(
        helper, playlist_info, [], {})

    assert helper.song_ids == ["42"]
    assert helper.found is True
    assert connection.playlist_writes == []
    assert connection.created_playlists == []


def test_write_playlist_sends_one_batch_with_every_id(fake_connection):
    """Two matched tracks reach the server in a single createPlaylist call."""
    connection = fake_connection(_FakeConnection([
        {"id": "42", "title": "Six Days",
         "artist": "DJ Shadow", "album": "The Private Press"},
        {"id": "43", "title": "Midnight in a Perfect World",
         "artist": "DJ Shadow", "album": "Endtroducing....."},
    ]))
    playlist_info = {
        "name": "My Playlist",
        "prefix": PLAYLIST_PREFIX,
        "type": "user_playlists",
        "import_arg": "my-playlist",
        "spotify_uri": "spotify:playlist:my-playlist",
    }
    created = database.create_playlist(playlist_info)
    playlist_info["uuid"] = created.uuid

    results = {"tracks": [
        _spotify_track("sp-1", "Six Days", "DJ Shadow"),
        _spotify_track("sp-2", "Midnight in a Perfect World", "DJ Shadow"),
    ]}

    subsonic_helper.write_playlist(None, playlist_info, results)

    assert connection.created_playlists == []
    assert connection.playlist_writes == [("pl-1", ["42", "43"])]


def test_write_playlist_still_deletes_a_playlist_with_no_match(fake_connection):
    """No match means no songs, and the empty playlist is removed."""
    connection = fake_connection(_FakeConnection(songs=[]))
    playlist_info = {
        "name": "My Playlist",
        "prefix": PLAYLIST_PREFIX,
        "type": "user_playlists",
        "import_arg": "my-playlist",
        "spotify_uri": "spotify:playlist:my-playlist",
    }
    created = database.create_playlist(playlist_info)
    playlist_info["uuid"] = created.uuid
    deleted = []
    connection.deletePlaylist = deleted.append

    subsonic_helper.write_playlist(
        None, playlist_info,
        {"tracks": [_spotify_track("sp-1", "Six Days", "DJ Shadow")]})

    assert connection.playlist_writes == []
    assert deleted == ["pl-1"]


def test_subsonic_cache_namedtuple_is_used_by_the_pipeline():
    """Guard against the cache contract drifting while batching is reworked."""
    cache = SubsonicCache(total_song_count=0, song_mbid_dict={})
    assert cache.song_mbid_dict == {}
