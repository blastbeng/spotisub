"""CACHE_DIR is a documented setting and must move every persisted file.

`docs/configuration/environment-variables.md` advertises `CACHE_DIR` as "where
the database, token, caches and log live", and entrypoint.sh creates/chowns it,
yet the application used to keep writing to `<cwd>/cache` (and `config.py` to
`<repo>/cache`). An operator who pointed CACHE_DIR at a mounted volume got an
empty volume and a database inside the container filesystem, lost on recreate.
"""
import importlib.util
from pathlib import Path

import pytest

from spotisub import constants
from spotisub import spotisub
from spotisub.helpers import spotipy_helper

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_module(name, path):
    """Import a standalone module by path, without its package __init__ side effects."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_constants_cache_dir_honours_environment(tmp_path, monkeypatch):
    """The resolver returns CACHE_DIR verbatim when it is set."""
    monkeypatch.setenv('CACHE_DIR', str(tmp_path / 'data'))
    assert constants.get_cache_dir() == str(tmp_path / 'data')


def test_constants_cache_dir_defaults_to_cwd_cache(tmp_path, monkeypatch):
    """Without CACHE_DIR the historical <cwd>/cache default is preserved."""
    monkeypatch.delenv('CACHE_DIR', raising=False)
    monkeypatch.chdir(tmp_path)
    assert constants.get_cache_dir() == str(tmp_path / 'cache')


def test_config_and_constants_resolve_the_same_cache_dir(tmp_path, monkeypatch):
    """config.py (database) and constants.py (caches) agree on CACHE_DIR."""
    cache_dir = tmp_path / 'mounted-cache'
    monkeypatch.setenv('CACHE_DIR', str(cache_dir))
    monkeypatch.delenv('SECRET_KEY', raising=False)

    config = _load_module('config_under_test', _REPO_ROOT / 'config.py')
    constants_under_test = _load_module(
        'constants_under_test', _REPO_ROOT / 'spotisub' / 'constants.py')

    assert config.CACHE_DIR == str(cache_dir)
    assert constants_under_test.CACHE_DIR == str(cache_dir)
    assert config.Config.SQLALCHEMY_DATABASE_PATH == 'sqlite:///' + str(cache_dir)


def test_spotipy_token_is_written_into_the_cache_dir(tmp_path, monkeypatch):
    """The Spotify token cache follows CACHE_DIR, not the process cwd."""
    cache_dir = tmp_path / 'cache'
    monkeypatch.setattr(constants, 'CACHE_DIR', str(cache_dir))
    captured = {}

    class FakeOAuth:  # pylint: disable=too-few-public-methods
        """Capture the cache path handed to SpotifyOAuth."""

        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(spotipy_helper, 'SpotifyOAuth', FakeOAuth)
    monkeypatch.setattr(spotipy_helper.spotipy, 'Spotify', lambda **kwargs: object())

    spotipy_helper.create_sp_client()

    assert captured['cache_path'] == str(cache_dir / 'spotipy_cache')
    assert cache_dir.is_dir()


@pytest.fixture(name='client')
def fixture_client(monkeypatch):
    """A test client with login disabled."""
    monkeypatch.setitem(spotisub.config, 'LOGIN_DISABLED', True)
    return spotisub.test_client()


def test_logs_page_reads_from_the_configured_cache_dir(tmp_path, monkeypatch, client):
    """The Logs page must read the log from CACHE_DIR, not from cwd/cache."""
    cache_dir = tmp_path / 'cache'
    cache_dir.mkdir(exist_ok=True)
    (cache_dir / 'spotisub.log').write_text(
        'line-from-the-configured-cache-dir\n', encoding='utf-8')
    monkeypatch.setattr(constants, 'CACHE_DIR', str(cache_dir))

    response = client.get('/logs')

    assert response.status_code == 200
    assert 'line-from-the-configured-cache-dir' in response.get_data(as_text=True)


def test_logs_page_survives_a_missing_log_file(tmp_path, monkeypatch, client):
    """A fresh cache directory must render an empty Logs page, not a 500."""
    monkeypatch.setattr(constants, 'CACHE_DIR', str(tmp_path / 'empty'))

    response = client.get('/logs')

    assert response.status_code == 200
