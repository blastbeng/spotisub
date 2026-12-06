"""Regression tests for unknown or missing Spotify objects.

The song/album/artist pages used to dereference the row returned by the
database without checking for ``None``. Opening a stale bookmark -- or any
``/song/<uuid>/`` URL whose uuid is no longer in the cache database -- raised
``AttributeError: 'NoneType' object has no attribute 'spotify_uri'`` and
answered HTTP 500 instead of a plain "not found" page.

The manual spotdl download had the same shape: forcing a cache lookup for a
track Spotify cannot return (deleted, region-locked, bad uri) raised ``KeyError``
from the cache dict, so the endpoint answered 500 instead of its documented
206 JSON error.
"""
import pytest

from spotisub import spotisub, routes
from spotisub.helpers import subsonic_helper


@pytest.fixture(name='client')
def fixture_client(monkeypatch):
    """A test client with login disabled, plus a no-op Spotify secret check."""
    monkeypatch.setitem(spotisub.config, 'LOGIN_DISABLED', True)
    monkeypatch.setattr(routes.spotipy_helper, 'get_secrets', lambda: None)
    return spotisub.test_client()


@pytest.mark.parametrize(
    'path',
    [
        '/song/00000000-0000-0000-0000-000000000000/',
        '/song/00000000-0000-0000-0000-000000000000/1/25/',
        '/album/00000000-0000-0000-0000-000000000000/',
        '/artist/00000000-0000-0000-0000-000000000000/',
    ],
)
def test_unknown_entity_uuid_answers_404(client, path):
    """An uuid with no database row is a missing page, not a server error."""
    response = client.get(path)

    assert response.status_code == 404
    assert 'Page not found' in response.get_data(as_text=True)


def test_force_cache_lookup_returns_none_when_object_cannot_be_cached(monkeypatch):
    """A forced lookup of an uncacheable object returns None instead of raising."""
    monkeypatch.setattr(
        subsonic_helper, 'load_spotify_object_to_cache', lambda sp, uri: None)

    result = subsonic_helper.get_spotify_object_from_cache(
        object(), 'spotify:track:not-in-cache', force=True)

    assert result is None


def test_download_song_returns_false_without_a_spotify_track(monkeypatch):
    """An unresolved track is reported as "not found", not queued, not crashed."""

    class _SpotipyHelper:
        """Only the client accessor is needed by download_song()."""

        def get_spotipy_client(self):
            """Return any object; the cache lookup is faked below."""
            return object()

    def _unexpected_submit(*args, **kwargs):
        raise AssertionError('spotdl must not be called without a track url')

    monkeypatch.setattr(
        subsonic_helper, 'get_spotify_object_from_cache',
        lambda *args, **kwargs: None)
    monkeypatch.setattr(subsonic_helper.spotdl_executor, 'submit',
                        _unexpected_submit)

    assert subsonic_helper.download_song(
        _SpotipyHelper(), 'spotify:track:missing') is False
