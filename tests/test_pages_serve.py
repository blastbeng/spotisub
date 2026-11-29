"""End-to-end smoke tests for the pages the reworked UI serves.

The template render tests exercise each page in isolation; these ones go
through Flask's dispatcher and the real route handlers (against the empty
per-test database), so a missing context variable or a broken endpoint in a
view function fails here rather than in a user's browser.
"""
import pytest

from spotisub import spotisub


@pytest.fixture(name='client')
def fixture_client(monkeypatch):
    """A test client with login disabled, as when serving an authenticated UI."""
    monkeypatch.setitem(spotisub.config, 'LOGIN_DISABLED', True)
    return spotisub.test_client()


@pytest.mark.parametrize(
    'path, marker',
    [
        ('/overview/1/25/', 'No playlists yet'),
        ('/playlists/0/1/25/', 'No tracks have been imported yet'),
        ('/playlists/1/1/25/', 'No tracks have been imported yet'),
        ('/tasks', 'spinner_reimport_all'),
        ('/logs', 'output-log'),
    ],
)
def test_pages_return_200_and_render(client, path, marker):
    response = client.get(path)
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert 'page-title' in body
    assert marker in body
    assert 'css/app.css' in body
    assert 'js/app.js' in body


def test_unknown_page_renders_the_404_shell(client):
    response = client.get('/definitely-not-a-page/')
    assert response.status_code == 404
    body = response.get_data(as_text=True)
    assert 'Page not found' in body
    assert 'css/app.css' in body
