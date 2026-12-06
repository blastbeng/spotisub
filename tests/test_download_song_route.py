"""Regression tests for the spotdl download endpoint.

`/download_song/<string:uri>/` was registered with a path parameter named
`uri`, but the view function was declared as `download_song(uuid=None)` and
then used the undefined name `uri`. Flask passes path parameters as keyword
arguments, so every request raised `TypeError: download_song() got an
unexpected keyword argument 'uri'` before reaching the handler body, and even
a call with the right name would have died on `NameError`.
"""
import json

import pytest

from spotisub import spotisub, routes


@pytest.fixture(name='client', autouse=True)
def fixture_client(monkeypatch):
    """A test client with login disabled, plus a no-op Spotify secret check."""
    monkeypatch.setitem(spotisub.config, 'LOGIN_DISABLED', True)
    monkeypatch.setattr(routes.spotipy_helper, 'get_secrets', lambda: None)


def test_download_song_passes_the_uri_to_the_helper(monkeypatch):
    """The path segment reaches the helper and a started download answers 200."""
    captured = {}

    def fake_download(spotipy_helper, uri):
        captured['uri'] = uri
        return True

    monkeypatch.setattr(routes.subsonic_helper, 'download_song', fake_download)
    response = spotisub.test_client().get('/download_song/spotify:track:abc123/')

    assert response.status_code == 200
    assert json.loads(response.get_data(as_text=True)) == {
        'status': 'ok',
        'message': 'Queued a download for spotify:track:abc123',
    }
    assert captured['uri'] == 'spotify:track:abc123'


def test_download_song_without_a_url_answers_206(monkeypatch):
    """A track the helper cannot resolve is a partial-success JSON answer."""
    monkeypatch.setattr(
        routes.subsonic_helper, 'download_song',
        lambda spotipy_helper, uri: False)
    response = spotisub.test_client().get('/download_song/spotify:track:nope/')

    assert response.status_code == 206
    payload = json.loads(response.get_data(as_text=True))
    assert payload['status'] == 'ko'
    assert 'spotify:track:nope' in payload['message']
