"""Smoke tests: every page template renders with representative data.

The dashboard templates share one set of Jinja macros (sortable headers,
pagination, song rows). A typo in a macro or a renamed column breaks every
page at once, so render each page once inside a request context with fake
rows and assert the shared building blocks ended up in the output.
"""
import pytest
from flask import render_template

from spotisub import spotisub
from spotisub.forms import LoginForm, RegistrationForm


def _song_row(**overrides):
    """A select_all_songs-shaped row, as a plain dict (Jinja reads keys)."""
    row = {
        'uuid': 'pl-1',
        'spotify_song_uuid': 'song-1',
        'spotify_song_title': 'Song One',
        'spotify_album_uuid': 'album-1',
        'spotify_album_name': 'Album One',
        'spotify_album_ignored': 0,
        'ignored': 0,
        'ignored_pl': 0,
        'ignored_whole_pl': 0,
        'subsonic_song_id': 'sub-1',
        'relation_uuid': 'rel-1',
        'subsonic_playlist_name': 'Spotisub - Mix',
        'spotify_artist_names': 'Artist A,Artist B',
        'spotify_artist_uuids': 'art-a,art-b',
        'spotify_artist_ignored': '0,0',
    }
    row.update(overrides)
    return row


def _album_row(**overrides):
    """A select_songs_by_album_uuid-shaped row."""
    row = _song_row(
        uuid='song-2',
        title='Album Song',
        album_uuid='album-1',
        album_name='Album One',
        playlist_info_uuid='pl-1',
    )
    row.pop('spotify_song_uuid', None)
    row.pop('spotify_song_title', None)
    row.pop('spotify_album_uuid', None)
    row.pop('spotify_album_name', None)
    row.update(overrides)
    return row


def _overview_playlist(**overrides):
    row = {
        'uuid': 'pl-1',
        'subsonic_playlist_name': 'Spotisub - Mix',
        'type': 'user_playlists',
        'type_desc': 'User Playlists',
        'image': '',
        'spotify_playlist_link': 'https://open.spotify.com/playlist/pl-1',
        'total': 10,
        'matched': 7,
        'missing': 3,
        'percentage': 70,
    }
    row.update(overrides)
    return row


def _pagination(count=1):
    return {
        'pagination_array': [1, 2],
        'prev_page': 1,
        'next_page': 2,
        'current_page': 1,
        'total_pages': 2,
        'limit': 25,
        'result_size': count,
        'order': 'spotify_song.title',
        'asc': 1,
    }


def _render(path, template, enabled=True, **context):
    """Render `template` at `path` with the app shell enabled and assert basics."""
    previous = spotisub.config.get('LOGIN_DISABLED')
    spotisub.config['LOGIN_DISABLED'] = enabled
    try:
        with spotisub.test_request_context(path):
            # render_template (not jinja_env.get_template) so Flask context
            # processors such as `current_user` are injected as in production.
            html = render_template(template, **context)
    finally:
        spotisub.config['LOGIN_DISABLED'] = previous
    assert '<!DOCTYPE html>' in html
    return html


def test_overview_renders_with_rows_and_pagination():
    html = _render(
        '/overview/1/25/',
        'overview.html',
        title='Overview',
        playlists=[_overview_playlist()],
        **_pagination(),
    )
    assert 'overview_data' in html
    assert 'Spotisub - Mix' in html


def test_playlists_page_renders_sort_headers_and_rows():
    html = _render(
        '/playlists/0/1/25/',
        'playlists.html',
        title='Manage',
        missing_only=0,
        search=None,
        sorting_dict={
            'Status': 'subsonic_spotify_relation.subsonic_song_id',
            'Spotify Song Title': 'spotify_song.title',
        },
        playlists=[_song_row()],
        **_pagination(),
    )
    assert 'Song One' in html
    assert 'sort-link' in html
    assert 'cell-actions' in html


def test_playlist_page_renders_header_and_rows():
    html = _render(
        '/playlist/pl-1/1/25/',
        'playlist.html',
        title='Playlist',
        uuid='pl-1',
        playlist_info={
            'uuid': 'pl-1',
            'subsonic_playlist_name': 'Spotisub - Mix',
            'type_desc': 'User Playlists',
            'ignored': 0,
            'image': '',
        },
        sorting_dict={'Spotify Song Title': 'spotify_song.title'},
        playlists=[_song_row()],
        **_pagination(),
    )
    assert 'info-header' in html
    assert 'Spotisub - Mix' in html


def test_song_page_renders_header_and_rows():
    html = _render(
        '/song/song-1/1/25/',
        'song.html',
        title='Song',
        uuid='song-1',
        song={
            'uuid': 'song-1',
            'name': 'Song One',
            'ignored': 0,
            'url': 'https://open.spotify.com/track/song-1',
            'popularity': '42%',
            'image': '',
        },
        songs=[_song_row()],
        sorting_dict={'Spotify Song Title': 'spotify_song.title'},
        **_pagination(),
    )
    assert 'Song One' in html
    assert 'Open on Spotify' in html


@pytest.mark.parametrize(
    'path,template,entity,dictionary',
    [
        (
            '/album/album-1/1/25/',
            'album.html',
            'album',
            {
                'uuid': 'album-1',
                'name': 'Album One',
                'ignored': 0,
                'url': '',
                'image': '',
                'release_date': '2024',
            },
        ),
        (
            '/artist/art-a/1/25/',
            'artist.html',
            'artist',
            {
                'uuid': 'art-a',
                'name': 'Artist A',
                'ignored': 0,
                'url': '',
                'image': '',
                'genres': 'rock',
                'popularity': '10%',
            },
        ),
    ],
)
def test_album_and_artist_pages_render(path, template, entity, dictionary):
    html = _render(
        path,
        template,
        title=entity.capitalize(),
        uuid=dictionary['uuid'],
        songs=[_album_row()],
        sorting_dict={'Spotify Song Title': 'spotify_song.title'},
        **{entity: dictionary},
        **_pagination(),
    )
    assert dictionary['name'] in html
    assert 'Album Song' in html


def test_tasks_page_renders_job_rows():
    html = _render(
        '/tasks',
        'tasks.html',
        title='Tasks',
        tasks=[
            {
                'id': 'reimport_all',
                'running': '0',
                'type_desc': 'Reimport all',
                'uuid': '',
                'args': '',
                'interval': 'manual',
                'next_execution': '-',
            }
        ],
    )
    assert 'spinner_reimport_all' in html


def test_logs_page_renders_output_list():
    html = _render(
        '/logs',
        'logs.html',
        title='Logs',
        lines=['2026-11-29 10:00:00 INFO     started'],
    )
    assert 'output-log' in html
    assert 'started' in html


def test_auth_pages_render_standalone():
    previous = spotisub.config.get('LOGIN_DISABLED')
    spotisub.config['LOGIN_DISABLED'] = False
    try:
        with spotisub.test_request_context('/login'):
            login = render_template('login.html', title='Login', form=LoginForm())
        with spotisub.test_request_context('/register'):
            register = render_template(
                'register.html',
                title='Create Spotisub credentials',
                form=RegistrationForm())
    finally:
        spotisub.config['LOGIN_DISABLED'] = previous

    assert 'auth-card' in login
    assert 'auth-card' in register
    assert 'confirm_password' in register


@pytest.mark.parametrize('template', ['errors/404.html', 'errors/500.html'])
def test_error_pages_render(template):
    html = _render('/no-such-page/', template, title='Error')
    assert 'empty-state' in html
    assert 'Back to overview' in html or 'Go to sign in' in html


def _missing_row(**overrides):
    """A song row for a track that is not in the music library."""
    row = _song_row(subsonic_song_id=None, subsonic_artist_id=None)
    row.update(overrides)
    return row


def test_missing_track_with_a_spotify_uri_can_be_downloaded():
    """A missing track offers the SPOTDL download action, wired to its endpoint."""
    html = _render(
        '/playlist/pl-1/1/25/',
        'playlist.html',
        title='Playlist',
        uuid='pl-1',
        playlist_info={
            'uuid': 'pl-1',
            'subsonic_playlist_name': 'Spotisub - Mix',
            'type_desc': 'User Playlists',
            'ignored': 0,
            'image': '',
        },
        sorting_dict={'Spotify Song Title': 'spotify_song.title'},
        playlists=[_missing_row(spotify_song_uri='spotify:track:abc')],
        **_pagination(),
    )
    assert "downloadSong('/download_song/spotify:track:abc/')" in html


def test_album_rows_use_their_own_uri_for_the_download_action():
    """Album/artist rows expose the track URI under a different column name."""
    html = _render(
        '/album/album-1/1/25/',
        'album.html',
        title='Album',
        uuid='album-1',
        album={
            'uuid': 'album-1', 'name': 'Album One', 'ignored': 0,
            'url': '', 'image': '', 'release_date': '2024',
        },
        sorting_dict={'Spotify Song Title': 'spotify_song.title'},
        songs=[_album_row(subsonic_song_id=None, spotify_uri='spotify:track:zzz')],
        **_pagination(),
    )
    assert "downloadSong('/download_song/spotify:track:zzz/')" in html


def test_matched_track_has_no_download_action():
    """A track already in the library is not offered for download."""
    html = _render(
        '/playlist/pl-1/1/25/',
        'playlist.html',
        title='Playlist',
        uuid='pl-1',
        playlist_info={
            'uuid': 'pl-1',
            'subsonic_playlist_name': 'Spotisub - Mix',
            'type_desc': 'User Playlists',
            'ignored': 0,
            'image': '',
        },
        sorting_dict={'Spotify Song Title': 'spotify_song.title'},
        playlists=[_song_row(spotify_song_uri='spotify:track:abc')],
        **_pagination(),
    )
    assert 'downloadSong(' not in html
