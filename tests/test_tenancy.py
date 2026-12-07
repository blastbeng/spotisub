"""Tests for the multi-user tenancy layer (#78).

Every helper here is exercised for real: the thread-local acting user, the
per-user settings file, the per-user Subsonic/Spotify connections and the
playlist/song owner filtering. No network access and no real Subsonic or
Spotify instance is involved.
"""
import os

import pytest
from sqlalchemy import insert

from spotisub import constants
from spotisub import database
from spotisub import tenancy
from spotisub.helpers import spotipy_helper
from spotisub.helpers import subsonic_helper


class _FakeConnection:
    """Stand-in for libsonic.Connection."""

    def __init__(self):
        self.calls = 0
        self.legacy_auth = False

    def getMusicFolders(self):
        """Answer like a healthy server."""
        self.calls += 1
        return {"musicFolders": {"musicFolder": []}}


@pytest.fixture
def multi_user(monkeypatch):
    """Enable multi-user mode for one test."""
    monkeypatch.setenv(constants.MULTI_USER_ENABLED, "1")
    monkeypatch.setattr(subsonic_helper, "_user_connections", {})
    monkeypatch.setattr(spotipy_helper, "_user_clients", {})
    return True


def _create_user(user_id, username):
    """Insert a Spotisub account the Core layer can see."""
    with database.dbms.db_engine.connect() as conn:
        stmt = insert(database.dbms.user).values(
            id=user_id, username=username, password_hash="not-a-hash")
        conn.execute(stmt)
        conn.commit()


def _create_playlist(name, playlist_type=constants.JOB_UP_ID):
    """Create an empty playlist for the acting user."""
    playlist_info = {
        "name": name,
        "spotify_uri": None,
        "type": playlist_type,
        "import_arg": name,
    }
    return subsonic_helper.generate_playlist(playlist_info)


def test_multi_user_is_off_by_default():
    """The historical single-tenant behaviour stays the default."""
    assert tenancy.multi_user_enabled() is False
    assert tenancy.active_user_ids() == [None]
    assert tenancy.user_cache_dir() == constants.CACHE_DIR


def test_acting_as_binds_and_restores_the_user():
    """Nested job scopes must not leak their user into the caller."""
    tenancy.set_current_user(None, None)
    with tenancy.acting_as(7, "alice"):
        assert tenancy.get_current_user_id() == 7
        assert tenancy.get_current_username() == "alice"
        with tenancy.acting_as(8, "bob"):
            assert tenancy.get_current_user_id() == 8
        assert tenancy.get_current_user_id() == 7
    assert tenancy.get_current_user_id() is None


def test_settings_are_stored_per_user_and_are_private(multi_user):
    """Credentials never end up in a world-readable file or another user."""
    tenancy.save_settings(1, {"subsonic_host": "https://a.example"})
    tenancy.save_settings(2, {"subsonic_host": "https://b.example"})

    assert tenancy.load_settings(1)["subsonic_host"] == "https://a.example"
    assert tenancy.load_settings(2)["subsonic_host"] == "https://b.example"
    path = os.path.join(tenancy.user_cache_dir(1), tenancy.SETTINGS_FILENAME)
    assert os.stat(path).st_mode & 0o777 == 0o600


def test_subsonic_settings_fall_back_to_the_environment(multi_user, monkeypatch):
    """A user only overrides the fields they actually filled in."""
    monkeypatch.setenv(constants.SUBSONIC_API_HOST, "https://shared.example")
    monkeypatch.setenv(constants.SUBSONIC_API_USER, "shared")
    monkeypatch.setenv(constants.SUBSONIC_API_PASS, "shared-pass")
    tenancy.save_settings(3, {"subsonic_user": "alice"})

    settings = tenancy.subsonic_settings(3)

    assert settings["subsonic_host"] == "https://shared.example"
    assert settings["subsonic_user"] == "alice"
    assert settings["subsonic_password"] == "shared-pass"


def test_playlist_names_are_scoped_with_the_owner(multi_user):
    """Two accounts may own a Spotify playlist with the same name."""
    _create_user(1, "alice")
    _create_user(2, "bob")

    with tenancy.acting_as(1, "alice"):
        alice_playlist = _create_playlist("Chill")
    with tenancy.acting_as(2, "bob"):
        bob_playlist = _create_playlist("Chill")

    assert alice_playlist.subsonic_playlist_name == "alice - Chill"
    assert bob_playlist.subsonic_playlist_name == "bob - Chill"
    assert alice_playlist.uuid != bob_playlist.uuid


def test_playlist_listing_is_scoped_to_the_owner(multi_user):
    """A user never sees, nor counts, another user's playlists."""
    _create_user(1, "alice")
    _create_user(2, "bob")
    with tenancy.acting_as(1, "alice"):
        alice_playlist = _create_playlist("Alice list")
    with tenancy.acting_as(2, "bob"):
        _create_playlist("Bob list")

    records, count = database.select_all_playlists(user_id=1)

    assert count == 1
    assert [record["uuid"] for record in records] == [alice_playlist.uuid]
    assert database.is_playlist_visible(alice_playlist.uuid, 1) is True


def test_unowned_playlists_stay_visible_to_everyone(multi_user):
    """Enabling multi-user must not hide a library created before it."""
    _create_user(1, "alice")
    _create_user(2, "bob")
    legacy_playlist = database.create_playlist({
        "name": "Legacy",
        "spotify_uri": None,
        "type": constants.JOB_UP_ID,
        "import_arg": "Legacy",
        "prefix": "Spotisub - ",
    })

    assert database.is_playlist_visible(legacy_playlist.uuid, 1) is True
    assert database.is_playlist_visible(legacy_playlist.uuid, 2) is True
    assert database.select_playlist_owner(legacy_playlist.uuid) is None


def test_playlist_of_another_user_is_not_visible(multi_user):
    """Visibility is per user, not per playlist name."""
    _create_user(1, "alice")
    _create_user(2, "bob")
    with tenancy.acting_as(2, "bob"):
        bob_playlist = _create_playlist("Bob list")

    assert database.is_playlist_visible(bob_playlist.uuid, 2) is True
    assert database.is_playlist_visible(bob_playlist.uuid, 1) is False
    assert database.select_playlist_info_by_type(
        constants.JOB_UP_ID, user_id=1) == []


def test_song_listing_is_scoped_to_the_owner(multi_user):
    """The Manage/Missing pages must not mix two users' tracks."""
    _create_user(1, "alice")
    _create_user(2, "bob")
    with tenancy.acting_as(1, "alice"):
        alice_playlist = _create_playlist("Alice list")
    with tenancy.acting_as(2, "bob"):
        bob_playlist = _create_playlist("Bob list")

    with database.dbms.db_engine.connect() as conn:
        for index, playlist in enumerate((alice_playlist, bob_playlist)):
            song_uuid = "song-%s" % index
            conn.execute(insert(database.dbms.spotify_song).values(
                uuid=song_uuid, album_uuid="album-%s" % index,
                title="Title %s" % index,
                spotify_uri="spotify:track:%s" % index))
            conn.execute(insert(database.dbms.subsonic_spotify_relation).values(
                uuid="relation-%s" % index, subsonic_song_id=None,
                subsonic_artist_id=None, spotify_song_uuid=song_uuid,
                playlist_info_uuid=playlist.uuid, ignored=0))
        conn.commit()

    records, count = database.select_all_songs(user_id=1)

    assert count == 1
    assert [record.spotify_song_uuid for record in records] == ["song-0"]


def test_write_playlist_skips_another_users_playlist(multi_user):
    """Defence in depth: the writer refuses rows of a different owner."""
    _create_user(1, "alice")
    _create_user(2, "bob")
    with tenancy.acting_as(2, "bob"):
        bob_playlist = _create_playlist("Bob list")

    with tenancy.acting_as(1, "alice"):
        subsonic_helper.write_playlist(None, {
            "uuid": bob_playlist.uuid,
            "name": "Bob list",
            "type": constants.JOB_UP_ID,
            "import_arg": "Bob list",
            "spotify_uri": None,
        }, {"tracks": []})
    # reaching here without touching a Subsonic server is the assertion
    assert database.select_playlist_owner(bob_playlist.uuid) == 2


def test_subsonic_connection_is_built_from_the_users_settings(
        multi_user, monkeypatch):
    """Each account talks to its own server with its own credentials."""
    _create_user(1, "alice")
    tenancy.save_settings(1, {
        "subsonic_host": "https://alice.example",
        "subsonic_port": "443",
        "subsonic_user": "alice",
        "subsonic_password": "secret",
        "subsonic_base_url": "",
        "subsonic_verify_ssl": True,
    })
    built = []

    def _build(settings, legacy_auth=False):
        built.append((settings, legacy_auth))
        return _FakeConnection()

    monkeypatch.setattr(subsonic_helper, "_build_user_pysonic", _build)

    with tenancy.acting_as(1, "alice"):
        connection = subsonic_helper.check_pysonic_connection()

    assert connection.calls == 1
    assert built[0][0]["subsonic_host"] == "https://alice.example"
    assert built[0][0]["subsonic_user"] == "alice"


def test_unconfigured_account_reports_missing_credentials(multi_user):
    """A user without credentials gets an actionable error, not a crash."""
    _create_user(1, "alice")

    with tenancy.acting_as(1, "alice"):
        with pytest.raises(Exception) as raised:
            subsonic_helper.check_pysonic_connection()

    assert "settings page" in str(raised.value)


def test_spotipy_client_uses_the_users_token_cache(multi_user, monkeypatch):
    """A job must never fall back to another account's Spotify token."""
    _create_user(1, "alice")
    token_path = tenancy.spotify_cache_path(1)
    os.makedirs(os.path.dirname(token_path), exist_ok=True)
    open(token_path, "w").close()
    client = object()
    requested = []

    def _create(cache_path=None):
        requested.append(cache_path)
        return client

    monkeypatch.setattr(spotipy_helper, "create_sp_client", _create)

    with tenancy.acting_as(1, "alice"):
        assert spotipy_helper.get_spotipy_client() is client
        # cached, so the token cache is only opened once
        assert spotipy_helper.get_spotipy_client() is client

    assert requested == [token_path]


def test_account_without_a_token_is_reported(multi_user):
    """An unconnected account is a domain error the jobs can skip."""
    _create_user(1, "alice")

    with tenancy.acting_as(1, "alice"):
        with pytest.raises(Exception) as raised:
            spotipy_helper.get_spotipy_client()

    assert "settings page" in str(raised.value)


def test_active_user_ids_needs_configured_accounts(multi_user):
    """Scheduled work only runs for accounts that can actually work."""
    _create_user(1, "alice")
    _create_user(2, "bob")

    assert tenancy.active_user_ids() == [None]

    tenancy.save_settings(2, {
        "subsonic_host": "https://bob.example",
        "subsonic_user": "bob",
        "subsonic_password": "secret",
    })

    assert tenancy.active_user_ids() == [2]


def test_settings_page_redirects_when_multi_user_is_off(monkeypatch):
    """The page is not a hidden way around the environment configuration."""
    from spotisub import spotisub as app  # pylint: disable=import-outside-toplevel

    monkeypatch.setitem(app.config, "LOGIN_DISABLED", True)

    response = app.test_client().get("/settings/")

    assert response.status_code == 302
    assert "/overview/" in response.headers["Location"]


def test_playlist_job_imports_for_each_account(multi_user, monkeypatch):
    """The scheduled import runs once per account, with that account's data."""
    from spotisub import generator  # pylint: disable=import-outside-toplevel

    class _StubScheduler:
        """Scheduler stand-in: the jobs themselves are what is under test."""

        def get_job(self, id=None):  # pylint: disable=redefined-builtin
            return None

        def modify_job(self, **kwargs):
            return None

        def remove_job(self, id=None):  # pylint: disable=redefined-builtin
            return None

    class _StubSpotify:
        """One Spotify account, with one playlist named Chill."""

        def __init__(self, owner):
            self.owner = owner

        def current_user_playlists(self, limit=50, offset=0):
            if offset >= limit:
                return {"items": []}
            return {"items": [{
                "name": "Chill",
                "uri": "spotify:playlist:%s-chill" % self.owner,
            }]}

    monkeypatch.setattr(generator, "scheduler", _StubScheduler())
    monkeypatch.setattr(
        generator, "get_playlist_tracks",
        lambda item, result, offset_tracks=0: result)
    written = []
    monkeypatch.setattr(
        generator.subsonic_helper, "write_playlist",
        lambda sp, playlist_info, results: written.append(
            (sp.owner, playlist_info["uuid"])))

    _create_user(1, "alice")
    _create_user(2, "bob")
    for user_id, name in ((1, "alice"), (2, "bob")):
        tenancy.save_settings(user_id, {
            "subsonic_host": "https://music.example",
            "subsonic_user": name,
            "subsonic_password": "secret",
        })
        with tenancy.acting_as(user_id, name):
            _create_playlist("Chill")

    def _client_for_acting_user():
        user_id = tenancy.get_current_user_id()
        return _StubSpotify(tenancy.get_current_username())

    monkeypatch.setattr(
        spotipy_helper, "get_spotipy_client", _client_for_acting_user)

    generator.get_user_playlists_run()

    assert sorted(owner for owner, _ in written) == ["alice", "bob"]
    for owner, playlist_uuid in written:
        assert database.select_playlist_owner(playlist_uuid) is not None
        assert database.select_playlist_info_by_uuid(
            playlist_uuid).subsonic_playlist_name == "%s - Chill" % owner


def test_settings_page_renders_and_saves_for_a_logged_in_account(
        multi_user, monkeypatch):
    """The form is the only supported way to give an account credentials."""
    from spotisub import routes  # pylint: disable=import-outside-toplevel
    from spotisub import spotisub as app  # pylint: disable=import-outside-toplevel

    class _FakeUser:
        """Stand-in for the Flask-Login user of the request."""

        is_authenticated = True
        id = 1
        username = "alice"

    monkeypatch.setitem(app.config, "LOGIN_DISABLED", True)
    monkeypatch.setattr(routes, "current_user", _FakeUser())

    with app.test_client() as client:
        page = client.get("/settings/")
        assert page.status_code == 200
        assert b"Subsonic" in page.data

        saved = client.post("/settings/", data={
            "subsonic_host": "https://music.example",
            "subsonic_port": "443",
            "subsonic_user": "alice",
            "subsonic_password": "secret",
            "subsonic_base_url": "",
            "subsonic_verify_ssl": "1",
        })

    assert saved.status_code == 302
    settings = tenancy.load_settings(1)
    assert settings["subsonic_host"] == "https://music.example"
    assert settings["subsonic_user"] == "alice"
    assert settings["subsonic_password"] == "secret"
