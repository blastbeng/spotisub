"""Regression tests for ARTIST_PLAYLIST_ALLOWLIST (issue #74).

A library with thousands of artists used to get a "Top Tracks" playlist for
every one of them as soon as ARTIST_PLAYLIST_ENABLED=1, leaving the operator to
ignore them one by one. The allow-list restricts automatic generation, the
scheduled refresh and Reimport All to the named artists; an empty value keeps
the previous "every artist" behaviour.
"""
from types import SimpleNamespace

from spotisub import constants, generator


def _row(import_arg, uuid='00000000-0000-0000-0000-000000000000'):
    return SimpleNamespace(import_arg=import_arg, uuid=uuid)


def test_empty_allowlist_allows_every_artist(monkeypatch):
    """No allow-list means the historical behaviour: every artist is eligible."""
    monkeypatch.delenv(constants.ARTIST_PLAYLIST_ALLOWLIST, raising=False)

    assert generator.get_artist_playlist_allowlist() == set()
    assert generator.is_artist_playlist_allowed('Anyone') is True


def test_allowlist_is_trimmed_and_case_insensitive(monkeypatch):
    """Names are compared case-insensitively, ignoring blanks and spaces."""
    monkeypatch.setenv(
        constants.ARTIST_PLAYLIST_ALLOWLIST, ' Radiohead, portishead ,,')

    assert generator.get_artist_playlist_allowlist() == {'radiohead', 'portishead'}
    assert generator.is_artist_playlist_allowed('RADIOHEAD') is True
    assert generator.is_artist_playlist_allowed(' Portishead ') is True
    assert generator.is_artist_playlist_allowed('Thom Yorke') is False


def test_scan_only_queries_allowlisted_artists(monkeypatch):
    """Skipped artists must not cost a Spotify search each."""
    monkeypatch.setenv(constants.ARTIST_PLAYLIST_ALLOWLIST, 'Allowed')
    monkeypatch.setattr(
        generator.subsonic_helper, 'get_artists_array_names',
        lambda: ['Allowed', 'Skipped'])
    queried = []

    def fake_get_artist(name):
        queried.append(name)
        return {'uri': 'spotify:artist:' + name}

    monkeypatch.setattr(generator, 'get_artist', fake_get_artist)
    generated = []
    monkeypatch.setattr(
        generator.subsonic_helper, 'generate_playlist',
        lambda playlist_info: generated.append(playlist_info))

    generator.scan_artists_top_tracks()

    assert queried == ['Allowed']
    assert [info['name'] for info in generated] == ['Allowed - Top Tracks']


def test_import_all_only_refreshes_allowlisted_playlists(monkeypatch):
    """Reimport All follows the allow-list instead of refreshing everyone."""
    monkeypatch.setenv(constants.ARTIST_PLAYLIST_ALLOWLIST, 'Allowed')
    allowed = _row('Allowed', '11111111-1111-1111-1111-111111111111')
    other = _row('Other', '22222222-2222-2222-2222-222222222222')
    def fake_select(playlist_type):  # pylint: disable=unused-argument
        return [allowed, other]

    monkeypatch.setattr(
        generator.database, 'select_playlist_info_by_type', fake_select)
    refreshed = []
    monkeypatch.setattr(
        generator, 'artist_top_tracks', lambda uuid: refreshed.append(uuid))

    generator.import_all_artists_top_tracks()

    assert refreshed == [allowed.uuid]


def test_filter_returns_every_row_without_an_allowlist(monkeypatch):
    """An empty allow-list is not a filter."""
    monkeypatch.delenv(constants.ARTIST_PLAYLIST_ALLOWLIST, raising=False)
    rows = [_row('A'), _row('B')]

    assert generator.filter_allowlisted_playlist_infos(rows) == rows
