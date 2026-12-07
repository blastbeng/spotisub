"""Subsonic helper"""
import logging
import os
import re
import time
import pickle
import threading
import libsonic
import string
from concurrent.futures import ThreadPoolExecutor
from expiringdict import ExpiringDict
from libsonic.errors import CredentialError, DataNotFoundError
from spotipy.exceptions import SpotifyException
from spotisub import database
from spotisub import constants
from spotisub import utils
from spotisub import tenancy
from spotisub.exceptions import (SubsonicAuthException, SubsonicDataException,
                                 SubsonicOfflineException)
from spotisub.classes import ComparisonHelper, SubsonicCache
from spotisub.helpers import musicbrainz_helper

# spotdl_helper is imported lazily: building its Spotdl client runs yt-dlp setup,
# which can fail (deprecated interpreter, missing providers) and must not keep the
# application from starting when no download is requested.
spotdl_helper = None


def _init_spotdl_helper():
    """Import spotdl_helper on first use."""
    global spotdl_helper  # pylint: disable=global-statement
    if spotdl_helper is None:
        from spotisub.helpers import spotdl_helper as module  # pylint: disable=import-outside-toplevel
        spotdl_helper = module

cache_executor = ThreadPoolExecutor(max_workers=1)
spotdl_executor = ThreadPoolExecutor(max_workers=1)

if os.environ.get(constants.SPOTDL_ENABLED,
                  constants.SPOTDL_ENABLED_DEFAULT_VALUE) == "1":
    logging.warning(
        "You have enabled SPOTDL integration, " +
        "make sure to configure the correct download " +
        "path and check that you have enough disk space " +
        "for music downloading.")

if os.environ.get(constants.LIDARR_ENABLED,
                  constants.LIDARR_ENABLED_DEFAULT_VALUE) == "1":
    from spotisub.helpers import lidarr_helper
    logging.warning(
        "You have enabled LIDARR integration, " +
        "if an artist won't be found inside the " +
        "lidarr database, the download process will be skipped.")

def _build_pysonic(legacy_auth=False):
    """Build the libsonic connection from the environment.

    `legacy_auth` switches libsonic to the pre-1.13 password authentication
    (`p` parameter) instead of the default salted token authentication.
    """
    return libsonic.Connection(
        os.environ.get(
            constants.SUBSONIC_API_HOST),
        os.environ.get(
            constants.SUBSONIC_API_USER),
        os.environ.get(
            constants.SUBSONIC_API_PASS),
        appName="Spotisub",
        serverPath=os.environ.get(
            constants.SUBSONIC_API_BASE_URL,
            constants.SUBSONIC_API_BASE_URL_DEFAULT_VALUE) +
        "/rest",
        port=constants.get_subsonic_port(),
        insecure=os.environ.get(
            constants.SUBSONIC_API_VERIFY_SSL,
            constants.SUBSONIC_API_VERIFY_SSL_DEFAULT_VALUE) == "0",
        legacyAuth=legacy_auth)


pysonic = _build_pysonic()
_auth_fallback_checked = False

# One Subsonic connection per Spotisub account: in multi-user mode every user
# points Spotisub at their own server (or their own account on a shared one).
_user_connections = {}
_user_connections_lock = threading.Lock()


def _build_user_pysonic(settings, legacy_auth=False):
    """Build the libsonic connection of a single Spotisub account."""
    base_url = settings["subsonic_base_url"] or ""
    return libsonic.Connection(
        settings["subsonic_host"],
        settings["subsonic_user"],
        settings["subsonic_password"],
        appName="Spotisub",
        serverPath=base_url + "/rest",
        port=settings["subsonic_port"],
        insecure=not settings["subsonic_verify_ssl"],
        legacyAuth=legacy_auth)


def _acting_user_id():
    """Return the user a connection must be built for, None for the env one."""
    if not tenancy.multi_user_enabled():
        return None
    return tenancy.get_current_user_id()


def _can_query_spotify():
    """True when the acting user has a Spotify token to enrich the UI with."""
    user_id = _acting_user_id()
    return user_id is None or tenancy.has_spotify_token(user_id)


def invalidate_user_connection(user_id):
    """Forget the cached connection of a user, after their settings changed."""
    with _user_connections_lock:
        _user_connections.pop(user_id, None)


def _user_connection(user_id):
    """Return (building it once) the Subsonic connection of a user."""
    settings = tenancy.subsonic_settings(user_id)
    with _user_connections_lock:
        connection = _user_connections.get(user_id)
        if connection is None:
            connection = _build_user_pysonic(settings)
            _user_connections[user_id] = connection
        return connection


def _store_user_connection(user_id, connection):
    """Replace the cached connection of a user."""
    with _user_connections_lock:
        _user_connections[user_id] = connection


def download_track(url):
    """Download a track using spotdl, initializing the helper on first use."""
    _init_spotdl_helper()
    spotdl_helper.download_track(url)


def _cache_key(user_id=None):
    """Return the cache key of the acting user, None for the install cache."""
    if user_id is not None:
        return user_id
    return _acting_user_id()


def load_subsonic_cache_from_file(user_id=None) -> SubsonicCache:
    cache = SubsonicCache(0, {})
    path = tenancy.cache_file(
        constants.SUBSONIC_CACHE_FILENAME, _cache_key(user_id))
    if os.path.exists(path):
        if os.stat(path).st_size == 0:
            os.remove(path)
        else:
            with open(path, 'rb') as f:
                cache = pickle.load(f)
    return cache


def load_spotify_cache_from_file(user_id=None):
    object = ExpiringDict(max_len=10000, max_age_seconds=43200)
    path = tenancy.cache_file(
        constants.SPOTIFY_OBJECT_CACHE_FILENAME, _cache_key(user_id))
    if os.path.exists(path):
        if os.stat(path).st_size == 0:
            os.remove(path)
        else:
            with open(path, 'rb') as f:
                old_cache_obj = pickle.load(f)
                for key, value in old_cache_obj.items():
                    object[key] = value
    return object


# caches
playlist_cache = ExpiringDict(max_len=500, max_age_seconds=300)
_caches_lock = threading.Lock()
_spotify_caches = {}
_subsonic_caches = {}


def get_spotify_cache():
    """Return the Spotify object cache of the acting user."""
    key = _cache_key()
    with _caches_lock:
        if key not in _spotify_caches:
            _spotify_caches[key] = load_spotify_cache_from_file(key)
        return _spotify_caches[key]


def get_subsonic_cache():
    """Return the Subsonic MBID cache of the acting user."""
    key = _cache_key()
    with _caches_lock:
        if key not in _subsonic_caches:
            _subsonic_caches[key] = load_subsonic_cache_from_file(key)
        return _subsonic_caches[key]


def set_subsonic_cache(cache):
    """Store the Subsonic MBID cache of the acting user."""
    key = _cache_key()
    with _caches_lock:
        _subsonic_caches[key] = cache


def save_cache_object_to_file(obj, filename: str):
    path = tenancy.cache_file(filename, _cache_key())
    os.makedirs(os.path.dirname(path) or constants.CACHE_DIR, exist_ok=True)
    with open(path, 'wb') as f:
        pickle.dump(obj, f)


def get_spotify_object_from_cache(sp, spotify_uri, force=False):
    if not spotify_uri or not spotify_uri.startswith("spotify:"):
        # ListenBrainz tracks and artists are stored with synthetic `lbz:`
        # identifiers: the Spotify API cannot resolve them and asking would
        # only raise.
        return None
    spotify_cache = get_spotify_cache()
    if not force and spotify_uri in spotify_cache:
        return spotify_cache[spotify_uri]
    elif force:
        load_spotify_object_to_cache(sp, spotify_uri)
        return spotify_cache.get(spotify_uri)
    else:
        cache_executor.submit(load_spotify_object_to_cache, sp, spotify_uri)
    return None


def load_spotify_object_to_cache(sp, spotify_uri):
    try:
        spotify_cache = get_spotify_cache()
        if spotify_uri in spotify_cache:
            return
        spotify_object = None
        if "track" in spotify_uri:
            spotify_object = sp.track(spotify_uri)
        elif "album" in spotify_uri:
            spotify_object = sp.album(spotify_uri)
        elif "artist" in spotify_uri:
            spotify_object = sp.artist(spotify_uri)
        elif "playlist" in spotify_uri:
            spotify_object = sp.playlist(spotify_uri)
        if spotify_object is not None:
            spotify_cache[spotify_uri] = spotify_object
            save_cache_object_to_file(
                spotify_cache, constants.SPOTIFY_OBJECT_CACHE_FILENAME)
    except SpotifyException:
        utils.write_exception()
        pass


def is_subsonic_cache_stale() -> bool:
    try:
        # fetch what should be the last song in the subsonic library, according
        # to the cache
        subsonic_cache = get_subsonic_cache()
        subsonic_search = check_pysonic_connection().search2(
            "",
            songCount=2,
            songOffset=subsonic_cache.total_song_count - 1,
            artistCount=0,
            albumCount=0)
        if "searchResult2" not in subsonic_search:
            raise SubsonicDataException(
                f'({threading.current_thread().ident}) search2 failed for checking subsonic cache.')

        if "song" not in subsonic_search["searchResult2"]:
            return True

        # the cache count is out of sync with the subsonic library; needs
        # rebuilding
        if len(subsonic_search["searchResult2"]["song"]) != 1:
            return True
    except Exception:
        utils.write_exception()
        return True

    return False


def build_subsonic_cache() -> SubsonicCache:
    SONG_COUNT = 500
    song_offset = 0
    total_song_count = 0
    subsonic_songs_dict = {}
    try:
        while True:
            logging.debug(
                f'Fetching {SONG_COUNT} songs from subsonic library...')
            subsonic_search = check_pysonic_connection().search2(
                "", songCount=SONG_COUNT, songOffset=song_offset, artistCount=0, albumCount=0)
            if "searchResult2" not in subsonic_search:  # this should probably be an exception
                break

            if "song" not in subsonic_search["searchResult2"]:
                # done searching
                break

            num_retrieved_songs = len(subsonic_search["searchResult2"]["song"])

            if num_retrieved_songs == 0:
                # done searching, though this shouldn't get here
                break

            song_offset += num_retrieved_songs

            if num_retrieved_songs < SONG_COUNT:
                total_song_count = song_offset

            for song in subsonic_search["searchResult2"]["song"]:
                if "musicBrainzId" in song:
                    subsonic_songs_dict[song["musicBrainzId"]] = song
    except Exception:
        utils.write_exception()
        return SubsonicCache(0, {})

    cache = SubsonicCache(total_song_count, subsonic_songs_dict)

    logging.debug(
        f'Found {cache.total_song_count} songs and {len(subsonic_songs_dict)} MBIDs in subsonic library.')

    save_cache_object_to_file(cache, constants.SUBSONIC_CACHE_FILENAME)
    set_subsonic_cache(cache)

    return cache


def check_and_get_subsonic_cache():
    if not is_subsonic_cache_stale():
        return get_subsonic_cache()

    logging.info(
        f'({threading.current_thread().ident}) subsonic cache is stale, rebuilding...')

    return build_subsonic_cache()


def _subsonic_auth_error_message(error):
    """Return an actionable, password-free message for a rejected login."""
    return (
        'Subsonic authentication failed: %s (error code 40).\n'
        'Target: %s, user: %s.\n'
        'The server is reachable but rejected the credentials, with both '
        'token and password authentication. Check SUBSONIC_API_USER and '
        'SUBSONIC_API_PASS; a "#", "$" or trailing space in a .env password '
        'is a common cause.' % (
            str(error),
            constants.get_subsonic_rest_url(),
            os.environ.get(constants.SUBSONIC_API_USER, '')))


def _retry_with_password_auth(error):
    """Fall back to password authentication once, then give up.

    Servers older than Subsonic API 1.13 reject the salted token
    authentication that libsonic uses by default, while accepting the
    password parameter (#98).  The fallback runs at most once per process so
    a genuinely wrong password cannot hammer the server's failed-login
    limiting with two requests per call; the newly built connection replaces
    `pysonic` only when it actually authenticates.
    """
    global pysonic  # pylint: disable=global-statement
    global _auth_fallback_checked  # pylint: disable=global-statement
    if _auth_fallback_checked:
        raise SubsonicAuthException(
            _subsonic_auth_error_message(error)) from error
    _auth_fallback_checked = True
    legacy_pysonic = _build_pysonic(legacy_auth=True)
    try:
        legacy_pysonic.getMusicFolders()
    except CredentialError as legacy_error:
        raise SubsonicAuthException(
            _subsonic_auth_error_message(legacy_error)) from legacy_error
    except Exception as legacy_error:  # pylint: disable=broad-except
        logging.error(
            "Subsonic password authentication fallback failed: %s",
            str(legacy_error))
        raise SubsonicOfflineException(
            'Cannot reach the Subsonic server at %s: %s' % (
                constants.get_subsonic_rest_url(), str(legacy_error))
        ) from legacy_error
    pysonic = legacy_pysonic
    logging.warning(
        "The Subsonic server rejected token authentication and accepted "
        "password authentication; using password authentication for this run.")
    return pysonic


def check_pysonic_connection():
    """Return pysonic or raise SubsonicOfflineException if server is unreachable.

    Uses getMusicFolders() instead of ping() because ping() silently swallows
    all exceptions and returns False, making it impossible to distinguish between
    a connection error and a server responding with an error status.
    getMusicFolders() raises real exceptions that can be logged and handled.

    A rejected login is reported as `SubsonicAuthException` (with the
    server's own reason) instead of "server offline", and is never retried
    blindly: only transient connection errors get one retry.

    In multi-user mode this returns the connection of the acting user.
    """
    user_id = _acting_user_id()
    if user_id is not None:
        return _check_user_pysonic_connection(user_id)
    try:
        pysonic.getMusicFolders()
        return pysonic
    except CredentialError as error:
        return _retry_with_password_auth(error)
    except Exception as e:  # pylint: disable=broad-except
        logging.debug(
            "Subsonic connection error: %s. Attempting retry...", str(e))
        try:
            pysonic.getMusicFolders()
            return pysonic
        except CredentialError as error:
            return _retry_with_password_auth(error)
        except Exception as retry_error:  # pylint: disable=broad-except
            logging.error(
                "Subsonic connection failed after retry: %s", str(retry_error))
            raise SubsonicOfflineException(
                'Cannot reach the Subsonic server at %s: %s' % (
                    constants.get_subsonic_rest_url(), str(retry_error))
            ) from retry_error


def _check_user_pysonic_connection(user_id):
    """Return the Subsonic connection of one Spotisub account.

    Same contract as `check_pysonic_connection`: a rejected login raises
    `SubsonicAuthException`, an unreachable server `SubsonicOfflineException`
    (one retry), and a pre-1.13 server is probed once with password
    authentication.
    """
    if not tenancy.is_subsonic_configured(user_id):
        raise SubsonicAuthException(
            'This account has no Subsonic credentials yet: open the settings '
            'page and save the server address, username and password.')
    settings = tenancy.subsonic_settings(user_id)
    connection = _user_connection(user_id)
    try:
        connection.getMusicFolders()
        return connection
    except CredentialError as error:
        legacy_connection = _build_user_pysonic(settings, legacy_auth=True)
        try:
            legacy_connection.getMusicFolders()
        except CredentialError as legacy_error:
            raise SubsonicAuthException(
                'Subsonic authentication failed: %s (error code 40).\n'
                'Target: %s, user: %s.\n'
                'The server is reachable but rejected these credentials; fix '
                'them on the Spotisub settings page.' % (
                    str(legacy_error),
                    tenancy.subsonic_rest_url(user_id),
                    settings["subsonic_user"])) from legacy_error
        except Exception as legacy_error:  # pylint: disable=broad-except
            raise SubsonicOfflineException(
                'Cannot reach the Subsonic server at %s: %s' % (
                    tenancy.subsonic_rest_url(user_id),
                    str(legacy_error))) from legacy_error
        _store_user_connection(user_id, legacy_connection)
        logging.warning(
            "The Subsonic server of user %s rejected token authentication "
            "and accepted password authentication.", user_id)
        return legacy_connection
    except Exception as error:  # pylint: disable=broad-except
        logging.debug(
            "Subsonic connection error: %s. Attempting retry...", str(error))
        try:
            connection.getMusicFolders()
            return connection
        except Exception as retry_error:  # pylint: disable=broad-except
            logging.error(
                "Subsonic connection failed after retry: %s", str(retry_error))
            raise SubsonicOfflineException(
                'Cannot reach the Subsonic server at %s: %s' % (
                    tenancy.subsonic_rest_url(user_id),
                    str(retry_error))) from retry_error


def get_artists_array_names():
    """get artists array names"""
    artist_names = []

    artists_from_pysonic = check_pysonic_connection().getArtists()

    if ["artists"] in artists_from_pysonic and "index" in artists_from_pysonic["artists"]:
        for index in artists_from_pysonic["artists"]["index"]:
            for artist in index["artist"]:
                if "name" in artist:
                    artist_names.append(artist["name"])

    return artist_names


def search_artist(artist_name):
    """search artist"""
    artists_from_pysonic = check_pysonic_connection().getArtists()

    if ["artists"] in artists_from_pysonic and "index" in artists_from_pysonic["artists"]:
        for index in artists_from_pysonic["artists"]["index"]:
            for artist in index["artist"]:
                if "name" in artist:
                    if artist_name.strip().lower(
                    ) == artist["name"].strip().lower():
                        return artist["name"]

    return None


def get_subsonic_search_results(text_to_search):
    """get subsonic search results"""
    result = {}
    set_searches = utils.generate_compare_array(text_to_search)
    for set_search in set_searches:
        subsonic_search = check_pysonic_connection().search2(set_search, songCount=500)
        if ("searchResult2" in subsonic_search
            and len(subsonic_search["searchResult2"]) > 0
                and "song" in subsonic_search["searchResult2"]):
            for song in subsonic_search["searchResult2"]["song"]:
                if "id" in song and song["id"] not in result:
                    result[song["id"]] = song
    return result


def get_playlist_id_by_name(playlist_name):
    """get playlist id by name"""
    playlist_id = None
    playlists_search = check_pysonic_connection().getPlaylists()
    if "playlists" in playlists_search and len(
            playlists_search["playlists"]) > 0:
        single_playlist_search = playlists_search["playlists"]
        if "playlist" in single_playlist_search and len(
                single_playlist_search["playlist"]) > 0:
            for playlist in single_playlist_search["playlist"]:
                if playlist["name"].strip() == playlist_name.strip():
                    playlist_id = playlist["id"]
                    break
    return playlist_id


def has_isrc(track):
    """check if spotify track has isrc"""
    if ("external_ids" not in track
        or track["external_ids"] is None
        or "isrc" not in track["external_ids"]
        or track["external_ids"]["isrc"] is None
            or track["external_ids"]["isrc"] == ""):
        return False
    return True


def add_missing_values_to_track(sp, track):
    """calls spotify if tracks has missing album or isrc or uri"""
    if "id" in track:
        uri = 'spotify:track:' + track['id']
        if "album" not in track or not has_isrc(track):
            spotify_track = get_spotify_object_from_cache(sp, uri)
            if spotify_track is not None:
                listenbrainz_mbid = track.get("listenbrainz_mbid")
                track = dict(spotify_track)
                if listenbrainz_mbid is not None:
                    track["listenbrainz_mbid"] = listenbrainz_mbid
            time.sleep(0.25)
        if "uri" not in track:
            track["uri"] = uri
        return track
    if track.get("listenbrainz_mbid") is not None:
        # ListenBrainz tracks have no Spotify id to enrich: they are matched
        # through their MusicBrainz recording MBID instead.
        return track
    return None


def generate_playlist(playlist_info):
    """generate empty playlist if not exists"""
    playlist_info["prefix"] = os.environ.get(
        constants.PLAYLIST_PREFIX,
        constants.PLAYLIST_PREFIX_DEFAULT_VALUE).replace(
        "\"",
        "")
    user_id = _acting_user_id()
    if user_id is not None:
        # Playlist names are unique in Spotify, not across the users of a
        # Spotisub install: scope the stored name (and so the Subsonic
        # playlist name) with the owner.
        playlist_info["owner_id"] = user_id
        playlist_info["name"] = tenancy.scoped_playlist_name(
            playlist_info["name"], user_id)
    return database.create_playlist(playlist_info)


def write_playlist(sp, playlist_info, results):
    """write playlist to subsonic db"""
    try:
        playlist_info["prefix"] = os.environ.get(
            constants.PLAYLIST_PREFIX,
            constants.PLAYLIST_PREFIX_DEFAULT_VALUE)
        user_id = _acting_user_id()
        pl_info_row = None
        if playlist_info.get("uuid") is not None:
            pl_info_row = database.select_playlist_info_by_uuid(
                playlist_info["uuid"])
        if pl_info_row is not None and pl_info_row.uuid is not None:
            if not database.is_playlist_visible(playlist_info["uuid"], user_id):
                logging.warning(
                    '(%s) Skipping playlist %s: it belongs to another user',
                    str(threading.current_thread().ident),
                    playlist_info["name"])
                return
            # The stored name is authoritative: it already carries the owner
            # prefix in multi-user mode.
            if pl_info_row.subsonic_playlist_name:
                playlist_info["name"] = pl_info_row.subsonic_playlist_name
        playlist_id = get_playlist_id_by_name(
            playlist_info["prefix"].replace("\"", "") + playlist_info["name"])
        song_ids = []
        old_song_ids = []
        if playlist_id is None:
            try:
                check_pysonic_connection().createPlaylist(
                    name=playlist_info["prefix"].replace(
                        "\"", "") + playlist_info["name"], songIds=[])
                logging.info(
                    '(%s) Creating playlist %s', str(
                        threading.current_thread().ident), playlist_info["name"])
            except Exception as e:
                logging.debug(
                    '(%s) Playlist creation failed',
                    str(threading.current_thread().ident), str(e))
            playlist_id = get_playlist_id_by_name(
                playlist_info["prefix"].replace(
                    "\"", "") + playlist_info["name"])
            database.delete_playlist_relation_by_id(playlist_id)
        else:
            old_song_ids = get_playlist_songs_ids_by_id(playlist_id)

        if playlist_id is not None:
            pl_info_db = database.select_playlist_info_by_uuid(
                playlist_info["uuid"])
            if pl_info_db is not None and pl_info_db.ignored is not None and pl_info_db.ignored == 1:
                logging.warning(
                    '(%s) Skipping playlist %s because it was marked as ignored',
                    str(threading.current_thread().ident),
                    playlist_info["name"])
            else:
                playlist_info["subsonic_playlist_id"] = playlist_id
                track_helper = []
                subsonic_cache = check_and_get_subsonic_cache()
                for track in results['tracks']:
                    track = add_missing_values_to_track(sp, track)

                    if track is None:
                        logging.error(
                            f'({threading.current_thread().ident}) track was set to None when adding missing values, skipping.')
                        continue

                    found = False
                    excluded = False
                    logging.info(
                        '(%s) Searching %s in your music library',
                        str(threading.current_thread().ident),
                        track['name'])
                    comparison_helper = ComparisonHelper(
                        track, track["artists"][0], found, excluded, song_ids, track_helper)
                    comparison_helper = match_with_subsonic_track(
                        comparison_helper,
                        playlist_info,
                        old_song_ids,
                        subsonic_cache.song_mbid_dict)

                    track = comparison_helper.track
                    artist_spotify = comparison_helper.artist_spotify
                    found = comparison_helper.found
                    excluded = comparison_helper.excluded
                    song_ids = comparison_helper.song_ids
                    track_helper = comparison_helper.track_helper
                    if not excluded:
                        if (os.environ.get(constants.SPOTDL_ENABLED,
                                           constants.SPOTDL_ENABLED_DEFAULT_VALUE) == "1"
                                and found is False):
                            if "external_urls" in track and track["external_urls"] is not None and "spotify" in track[
                                    "external_urls"] and track["external_urls"]["spotify"] is not None:
                                is_monitored = True
                                if (os.environ.get(constants.LIDARR_ENABLED,
                                                   constants.LIDARR_ENABLED_DEFAULT_VALUE) == "1"):
                                    is_monitored = lidarr_helper.is_artist_monitored(
                                        artist_spotify["name"])
                                if is_monitored:
                                    logging.warning(
                                        '(%s) Track %s - %s not found in your music ' +
                                        'library, using SPOTDL downloader',
                                        str(threading.current_thread().ident),
                                        artist_spotify["name"],
                                        track['name'])
                                    logging.warning(
                                        '(%s) This track will be available after ' +
                                        'navidrome rescans your music dir',
                                        str(threading.current_thread().ident))
                                    spotdl_executor.submit(
                                        download_track, track["external_urls"]["spotify"])
                                else:
                                    logging.warning(
                                        '(%s) Track %s - %s not found in your music library',
                                        str(threading.current_thread().ident),
                                        artist_spotify["name"],
                                        track['name'])
                                    logging.warning(
                                        '(%s) This track hasn'
                                        't been found in your Lidarr database, ' +
                                        'skipping download process',
                                        str(threading.current_thread().ident))
                        elif found is False:
                            logging.warning(
                                '(%s) Track %s - %s not found in your music library',
                                str(threading.current_thread().ident),
                                artist_spotify["name"],
                                track['name'])
                            insert_result = database.insert_song(
                                playlist_info, None, artist_spotify, track)

                if len(song_ids) > 0:
                    try:
                        check_pysonic_connection().createPlaylist(
                            playlistId=playlist_info["subsonic_playlist_id"], songIds=song_ids)
                        logging.info('(%s) Success! Created playlist %s', str(
                            threading.current_thread().ident), playlist_info["name"])
                    except Exception as e:
                        logging.debug(
                            '(%s) Adding songs to playlist failed',
                            str(threading.current_thread().ident), str(e))
                elif len(song_ids) == 0:
                    try:
                        try:
                            check_pysonic_connection().deletePlaylist(
                                playlist_info["subsonic_playlist_id"])
                            logging.info('(%s) Fail! No songs found for playlist %s', str(
                                threading.current_thread().ident), playlist_info["name"])
                        except DataNotFoundError:
                            raise  # Don't retry on DataNotFoundError
                        except Exception as e:
                            logging.debug(
                                '(%s) Deleting playlist failed',
                                str(threading.current_thread().ident), str(e))
                            time.sleep(1)
                    except DataNotFoundError:
                        pass

    except SubsonicOfflineException:
        logging.error(
            '(%s) There was an error creating a Playlist, perhaps is your Subsonic server offline?',
            str(threading.current_thread().ident))


def get_track_mbids(track) -> list:
    """Return the MusicBrainz recording MBIDs that can identify a track.

    ListenBrainz playlists already provide the recording MBID, so no
    MusicBrainz lookup is needed for them. Spotify tracks are resolved from
    their ISRC.
    """
    listenbrainz_mbid = track.get("listenbrainz_mbid")
    if listenbrainz_mbid is not None:
        return [listenbrainz_mbid]
    if not has_isrc(track):
        return []
    return musicbrainz_helper.get_mbids_from_isrc(
        track["external_ids"]["isrc"])


def get_subsonic_track_via_mbid(
        comparison_helper, subsonic_tracks_dict: dict[str, dict]) -> dict | None:
    track_mbids = get_track_mbids(comparison_helper.track)
    matched_track = None
    for mbid in track_mbids:
        if mbid in subsonic_tracks_dict:
            matched_track = subsonic_tracks_dict[mbid]
            break

    if matched_track is None:
        logging.debug(
            f'({threading.current_thread().ident}) Spotify track with mbids {track_mbids} was not found in library.')

    return matched_track


def build_text_search_query(title):
    """Turn a Spotify title into a Subsonic search query.

    Spotify titles carry a suffix after the first "(", "-" or "feat" token
    ("Silver Springs - 2004 Remaster"), which rarely appears in the local
    tags, so only the part before that token is searched.
    """
    query = (title or '').lower()
    for token in constants.SPLIT_TOKENS:
        query = query.split(token, 1)[0]
    return re.sub(r'[^\w\s]', ' ', query).strip()


def search_subsonic_tracks_by_text(comparison_helper):
    """Ask the Subsonic server for songs whose title matches the Spotify title.

    The MBID cache only holds songs that carry a musicBrainzId tag, so a
    library that was scanned without those tags (Navidrome only reads them
    from the files) can never be matched from it. Searching the server
    instead makes text comparison work on untagged libraries (issue #107).
    """
    query = build_text_search_query(comparison_helper.track["name"])
    if query == '':
        return []

    try:
        subsonic_search = check_pysonic_connection().search2(
            query, songCount=100, artistCount=0, albumCount=0)
    except SubsonicOfflineException:
        raise
    except Exception:  # pylint: disable=broad-except
        utils.write_exception()
        return []

    if "searchResult2" not in subsonic_search or "song" not in subsonic_search["searchResult2"]:
        return []

    logging.info(
        '(%s) Searching "%s" on the Subsonic server for %s - %s',
        str(threading.current_thread().ident),
        query,
        comparison_helper.artist_spotify["name"],
        comparison_helper.track["name"])

    return [song for song in subsonic_search["searchResult2"]["song"]
            if utils.compare_track_metadata(comparison_helper, song)]


def get_subsonic_track_via_string_compare(
        comparison_helper, subsonic_tracks_dict: dict[str, dict]) -> dict | None:
    matched_tracks = [s_t for s_t in subsonic_tracks_dict.values(
    ) if utils.compare_track_metadata(comparison_helper, s_t)]

    if len(matched_tracks) == 0:
        matched_tracks = search_subsonic_tracks_by_text(comparison_helper)

    if len(matched_tracks) == 0:
        logging.debug(
            f'({threading.current_thread().ident}) Spotify track {comparison_helper.track["name"]} - {comparison_helper.artist_spotify["name"]} was not found in library via string compare.')
        return

    # TODO: add some sort of UI where the user can ensure the proper track is matched if there are multiple possibilities.
    # for now just pick the first one
    matched_track = matched_tracks[0]

    if (
        utils.compare_string_to_exclusion(
            matched_track.get("title", ''),
            utils.get_excluded_words_array()) or utils.compare_string_to_exclusion(
            matched_track.get("album", ''),
            utils.get_excluded_words_array())):
        comparison_helper.excluded = True
        # NOTE: do we need to handle removing the excluded song if it was
        # previously in the playlist but is now excluded?

    return matched_track


def match_with_subsonic_track(
        comparison_helper: ComparisonHelper,
        playlist_info,
        old_song_ids,
        subsonic_tracks_dict) -> ComparisonHelper:
    """compare spotify track to subsonic one"""
    matched_track = None
    if has_isrc(comparison_helper.track) or comparison_helper.track.get(
            "listenbrainz_mbid") is not None:
        matched_track = get_subsonic_track_via_mbid(
            comparison_helper, subsonic_tracks_dict)

    if matched_track is None and os.environ.get(
            constants.TEXT_COMAPRE_MATCHING_ENABLED,
            constants.TEXT_COMAPRE_MATCHING_ENABLED_DEFAULT_VALUE) == "1":
        logging.info(
            f'({threading.current_thread().ident}) Spotify track {comparison_helper.track["name"]} - {comparison_helper.artist_spotify["name"]} not found via ISRC; searching via string comparison...')
        matched_track = get_subsonic_track_via_string_compare(
            comparison_helper, subsonic_tracks_dict)

    if matched_track is None:
        return comparison_helper

    if comparison_helper.excluded:
        logging.info(
            f'({threading.current_thread().ident}) Spotify track {comparison_helper.track["name"]} - {comparison_helper.artist_spotify["name"]} was excluded from search')
        return comparison_helper

    if matched_track["id"] in old_song_ids:
        logging.info(
            '(%s) Track with id "%s" already in playlist "%s"',
            str(threading.current_thread().ident),
            matched_track["id"],
            playlist_info["name"])
        comparison_helper.song_ids.append(matched_track["id"])
        comparison_helper.found = True
        insert_result = database.insert_song(
            playlist_info,
            matched_track,
            comparison_helper.artist_spotify,
            comparison_helper.track)
    elif (matched_track["id"] not in comparison_helper.song_ids
          and matched_track["artist"] != ''
          and comparison_helper.track['name'] != ''
          and matched_track["album"] != ''
          and matched_track["title"] != ''):

        placeholder = matched_track["artist"] + " " + \
            matched_track["title"] + " " + matched_track["album"]

        comparison_helper.track_helper.append(placeholder)
        comparison_helper.found = True
        insert_result = database.insert_song(
            playlist_info,
            matched_track,
            comparison_helper.artist_spotify,
            comparison_helper.track)
        is_ignored = check_ignored(
            insert_result, matched_track, playlist_info)
        if is_ignored is False:
            comparison_helper.song_ids.append(matched_track["id"])
            logging.info(
                '(%s) Adding song "%s - %s - %s" to playlist "%s"',
                str(threading.current_thread().ident),
                matched_track["artist"],
                matched_track["title"],
                matched_track["album"],
                playlist_info["name"])
            # The playlist is written once, with the whole id list, by
            # write_playlist() after every track has been matched. Sending the
            # growing list on every match made an import of N tracks cost N
            # API calls carrying up to N ids each, which timed out on large
            # playlists. song_ids is still the in-memory duplicate guard.

    return comparison_helper


def check_ignored(insert_result, song, playlist_info):
    if insert_result is not None:
        if insert_result["song_ignored"] is True:
            logging.info(
                '(%s) Skipping song "%s - %s - %s" because the matching song is marked as ignored "%s"',
                str(threading.current_thread().ident),
                song["artist"],
                song["title"],
                song["album"],
                playlist_info["name"])
            return True
        elif insert_result["album_ignored"] is True:
            logging.info(
                '(%s) Skipping song "%s - %s - %s" because the matching album is marked as ignored "%s"',
                str(threading.current_thread().ident),
                song["artist"],
                song["title"],
                song["album"],
                playlist_info["name"])
            return True
        elif insert_result["artist_ignored"] is True:
            logging.info(
                '(%s) Skipping song "%s - %s - %s" because the matching artist is marked as ignored "%s"',
                str(threading.current_thread().ident),
                song["artist"],
                song["title"],
                song["album"],
                playlist_info["name"])
            return True
        elif insert_result["ignored_pl"] is True:
            logging.info(
                '(%s) Skipping song "%s - %s - %s" because it is marked as ignored for playlist "%s"',
                str(threading.current_thread().ident),
                song["artist"],
                song["title"],
                song["album"],
                playlist_info["name"])
            return True
        elif insert_result["ignored_whole_pl"] is True:
            logging.info(
                '(%s) Skipping song "%s - %s - %s" because this playlist is marked as ignored"%s"',
                str(threading.current_thread().ident),
                song["artist"],
                song["title"],
                song["album"],
                playlist_info["name"])
            return True
    return False


def select_all_songs(
        missing_only=False,
        page=None,
        limit=None,
        order=None,
        asc=None,
        search=None,
        playlist_uuid=None):
    """get list of playlists and songs"""
    try:
        playlist_songs, count = database.select_all_songs(
            missing_only=missing_only,
            page=page,
            limit=limit,
            order=order,
            asc=asc,
            search=search,
            playlist_uuid=playlist_uuid,
            user_id=_acting_user_id())

        has_been_deleted = False

        ids = []
        for playlist in playlist_songs:
            if playlist.subsonic_playlist_id is not None and playlist.subsonic_playlist_id not in ids:
                ids.append(playlist.subsonic_playlist_id)

        for plid in ids:
            playlist_search, has_been_deleted = get_playlist_from_cache(plid)

        if has_been_deleted:
            return select_all_songs(
                missing_only=missing_only,
                page=page,
                limit=limit,
                order=order,
                asc=asc,
                search=search)
        return playlist_songs, count
    except SubsonicOfflineException as ex:
        raise ex


def select_all_playlists(spotipy_helper, page=None,
                         limit=None, order=None, asc=None):
    """get list of playlists"""
    user_id = _acting_user_id()
    try:
        all_playlists, count = database.select_all_playlists(
            page=page,
            limit=limit,
            order=order,
            asc=asc,
            user_id=user_id)

        has_been_deleted = False

        songs = []

        ids = []

        # Cover art is a nicety: an account that has not connected Spotify
        # yet still gets its playlist list.
        query_spotify = user_id is None or tenancy.has_spotify_token(user_id)

        for playlist in all_playlists:
            playlist["image"] = ""
            if "subsonic_playlist_id" in playlist and playlist[
                    "subsonic_playlist_id"] is not None and playlist["subsonic_playlist_id"] not in ids:
                ids.append(playlist["subsonic_playlist_id"])
            if not query_spotify:
                continue
            if playlist["type"] == constants.JOB_ATT_ID or playlist["type"] == constants.JOB_AR_ID:
                spotify_artist = get_spotify_object_from_cache(
                    spotipy_helper.get_spotipy_client(), playlist["spotify_playlist_uri"])
                if spotify_artist is not None and "images" in spotify_artist and spotify_artist["images"] is not None and len(
                        spotify_artist["images"]) > 0:
                    playlist["image"] = spotify_artist["images"][0]["url"]
            elif playlist["type"] == constants.JOB_UP_ID:
                spotify_playlist = get_spotify_object_from_cache(
                    spotipy_helper.get_spotipy_client(), playlist["spotify_playlist_uri"])
                if spotify_playlist is not None and "images" in spotify_playlist and spotify_playlist["images"] is not None and len(
                        spotify_playlist["images"]) > 0:
                    playlist["image"] = spotify_playlist["images"][0]["url"]

        for plid in ids:
            playlist_search, has_been_deleted = get_playlist_from_cache(
                plid)

        if has_been_deleted:
            return select_all_playlists(spotipy_helper, page=None,
                                        limit=None, order=None, asc=None)
        return all_playlists, count
    except SubsonicOfflineException as ex:
        raise ex


def get_playlist_from_cache(key):
    has_been_deleted = False
    if key not in playlist_cache:
        try:
            playlist_search = check_pysonic_connection().getPlaylist(key)
            playlist_cache[key] = playlist_search["playlist"]["name"]
        except DataNotFoundError:
            pass

    if key not in playlist_cache:
        logging.warning(
            '(%s) Playlist id "%s" not found, may be you deleted this playlist from Subsonic?',
            str(threading.current_thread().ident), key)
        logging.warning(
            '(%s) Deleting Playlist with id "%s" from spotisub database.',
            str(threading.current_thread().ident), key)
        database.delete_playlist_relation_by_id(key)
        has_been_deleted = True
        return None, has_been_deleted
    return playlist_cache[key], has_been_deleted


def get_playlist_songs_ids_by_id(key):
    """get playlist songs ids by id"""
    songs = []
    playlist_search = None
    try:
        playlist_search = check_pysonic_connection().getPlaylist(key)
    except SubsonicOfflineException as ex:
        raise ex
    except DataNotFoundError:
        pass
    if playlist_search is None:
        logging.warning(
            '(%s) Playlist id "%s" not found, may be you ' +
            'deleted this playlist from Subsonic?',
            str(threading.current_thread().ident), key)
        logging.warning(
            '(%s) Deleting Playlist with id "%s" from spotisub database.',
            str(threading.current_thread().ident), key)
        database.delete_playlist_relation_by_id(key)
    elif (playlist_search is not None
            and "playlist" in playlist_search
            and "entry" in playlist_search["playlist"]
            and len(playlist_search["playlist"]["entry"]) > 0):
        songs = playlist_search["playlist"]["entry"]
        for entry in playlist_search["playlist"]["entry"]:
            if "id" in entry and entry["id"] is not None and entry["id"].strip(
            ) != "":
                if not is_ignored(
                        entry["id"],
                        playlist_search["playlist"]["name"]):
                    songs.append(entry["id"])

    return songs


def is_ignored(subsonic_song_id, playlist_name):
    songs, count = database.select_all_songs(subsonic_song_id=subsonic_song_id)
    for song in songs:
        if song.ignored:
            return True
        elif song.spotify_album_ignored:
            return True
        elif song.ignored_pl and song.subsonic_playlist_name.strip().lower() == playlist_name.strip().lower():
            return True
        else:
            for artist_ignored in song.spotify_artist_ignored.split(","):
                if artist_ignored.strip().lower() == '1':
                    return True
    return False


def remove_subsonic_deleted_playlist():
    """fix user manually deleted playlists"""

    user_id = _acting_user_id()
    spotisub_playlists, count = database.select_all_playlists(user_id=user_id)
    spotisub_songs, count = database.select_all_songs(user_id=user_id)

    ids = []

    for row1 in spotisub_playlists:
        if row1["subsonic_playlist_id"] is not None and row1["subsonic_playlist_id"] not in ids:
            ids.append(row1["subsonic_playlist_id"])

    for row2 in spotisub_songs:
        if row2.subsonic_playlist_id is not None and row2.subsonic_playlist_id not in ids:
            ids.append(row2.subsonic_playlist_id)

    for key in ids:
        playlist_search = None
        try:
            playlist_search = check_pysonic_connection().getPlaylist(key)
        except SubsonicOfflineException as ex:
            raise ex
        except DataNotFoundError:
            pass
        if playlist_search is None:
            logging.warning(
                '(%s) Playlist id "%s" not found, may be you ' +
                'deleted this playlist from Subsonic?',
                str(threading.current_thread().ident), key)
            logging.warning(
                '(%s) Deleting Playlist with id "%s" from spotisub database.',
                str(threading.current_thread().ident), key)
            database.delete_playlist_relation_by_id(key)

    # DO we really need to remove spotify songs even if they are not related to any playlist?
    # This can cause errors when an import process is running
    # I will just leave spotify songs saved in Spotisub database for now


def load_artist(uuid, spotipy_helper, page=None,
                limit=None, order=None, asc=None):
    artist_db, songs, count = database.get_artist_and_songs(
        uuid, page=page, limit=limit, order=order, asc=asc)
    if artist_db is None:
        return None, [], 0
    sp = None

    spotify_artist = get_spotify_object_from_cache(
        spotipy_helper.get_spotipy_client(), artist_db.spotify_uri)

    artist = {}
    artist["uuid"] = artist_db.uuid
    artist["name"] = artist_db.name
    artist["ignored"] = artist_db.ignored
    artist["genres"] = ""
    artist["url"] = ""
    artist["image"] = ""
    artist["popularity"] = ""
    if spotify_artist is not None:
        if "genres" in spotify_artist:
            artist["genres"] = ", ".join(spotify_artist["genres"])
        if "popularity" in spotify_artist:
            artist["popularity"] = str(spotify_artist["popularity"]) + "%"
        if "external_urls" in spotify_artist and "spotify" in spotify_artist["external_urls"]:
            artist["url"] = spotify_artist["external_urls"]["spotify"]
        if "images" in spotify_artist and len(spotify_artist["images"]) > 0:
            artist["image"] = spotify_artist["images"][0]["url"]
    return artist, songs, count


def load_album(uuid, spotipy_helper, page=None,
               limit=None, order=None, asc=None):
    album_db, songs, count = database.get_album_and_songs(
        uuid, page=page, limit=limit, order=order, asc=asc)
    if album_db is None:
        return None, [], 0
    sp = None

    spotify_album = get_spotify_object_from_cache(
        spotipy_helper.get_spotipy_client(), album_db.spotify_uri)

    album = {}
    album["uuid"] = album_db.uuid
    album["name"] = album_db.name
    album["ignored"] = album_db.ignored
    album["url"] = ""
    album["image"] = ""
    album["release_date"] = ""
    if spotify_album is not None:
        if "release_date" in spotify_album:
            album["release_date"] = spotify_album["release_date"]
        if "external_urls" in spotify_album and "spotify" in spotify_album["external_urls"]:
            album["url"] = spotify_album["external_urls"]["spotify"]
        if "images" in spotify_album and len(spotify_album["images"]) > 0:
            album["image"] = spotify_album["images"][0]["url"]

    return album, songs, count


def load_song(uuid, spotipy_helper, page=None,
              limit=None, order=None, asc=None):
    song_db, songs, count = database.get_song_and_playlists(
        uuid, page=page, limit=limit, order=order, asc=asc)
    if song_db is None:
        return None, [], 0
    sp = None

    spotify_song = get_spotify_object_from_cache(
        spotipy_helper.get_spotipy_client(), song_db.spotify_uri)

    song = {}
    song["uuid"] = song_db.uuid
    song["name"] = song_db.title
    song["ignored"] = song_db.ignored
    song["url"] = ""
    song["image"] = ""
    song["popularity"] = ""
    song["preview"] = ""

    if spotify_song is not None:
        if "preview_url" in spotify_song:
            song["preview_url"] = spotify_song["preview_url"]
        if "popularity" in spotify_song:
            song["popularity"] = str(spotify_song["popularity"]) + "%"
        if "external_urls" in spotify_song and "spotify" in spotify_song["external_urls"]:
            song["url"] = spotify_song["external_urls"]["spotify"]

    if len(songs) > 0:
        spotify_album = get_spotify_object_from_cache(
            spotipy_helper.get_spotipy_client(), songs[0].spotify_album_uri)

        if spotify_album is not None:
            if "images" in spotify_album and len(spotify_album["images"]) > 0:
                song["image"] = spotify_album["images"][0]["url"]

    return song, songs, count


def select_playlist_info_by_uuid(spotipy_helper, uuid):
    playlist_info_db = database.select_playlist_info_by_uuid(uuid)
    playlist_info = {}
    playlist_info["uuid"] = playlist_info_db.uuid
    playlist_info["subsonic_playlist_id"] = playlist_info_db.subsonic_playlist_id
    playlist_info["subsonic_playlist_name"] = playlist_info_db.subsonic_playlist_name
    playlist_info["spotify_playlist_uri"] = playlist_info_db.spotify_playlist_uri
    playlist_info["ignored"] = playlist_info_db.ignored
    playlist_info["type"] = playlist_info_db.type
    playlist_info["type_desc"] = string.capwords(
        playlist_info_db.type.replace("_", " "))
    playlist_info["image"] = ""
    if not _can_query_spotify():
        return playlist_info
    if playlist_info["type"] == constants.JOB_ATT_ID or playlist_info["type"] == constants.JOB_AR_ID:
        spotify_artist = get_spotify_object_from_cache(
            spotipy_helper.get_spotipy_client(),
            playlist_info["spotify_playlist_uri"])
        if spotify_artist is not None and "images" in spotify_artist and len(
                spotify_artist["images"]) > 0:
            playlist_info["image"] = spotify_artist["images"][0]["url"]
    elif playlist_info["type"] == constants.JOB_UP_ID:
        spotify_playlist = get_spotify_object_from_cache(
            spotipy_helper.get_spotipy_client(),
            playlist_info["spotify_playlist_uri"])
        if spotify_playlist is not None and "images" in spotify_playlist and len(
                spotify_playlist["images"]) > 0:
            playlist_info["image"] = spotify_playlist["images"][0]["url"]
    return playlist_info


def set_ignore(type, uuid, value):
    if type == 'song':
        database.update_ignored_song(uuid, value)
    elif type == 'artist':
        database.update_ignored_artist(uuid, value)
    elif type == 'album':
        database.update_ignored_album(uuid, value)
    elif type == 'song_pl':
        database.update_ignored_song_pl(uuid, value)
    elif type == 'playlist':
        database.update_ignored_playlist(uuid, value)


def download_song(spotipy_helper, uri):
    sp = spotipy_helper.get_spotipy_client()
    track = get_spotify_object_from_cache(sp, uri, force=True)
    if track is not None and "external_urls" in track and track["external_urls"] is not None and "spotify" in track[
            "external_urls"] and track["external_urls"]["spotify"] is not None:
        spotdl_executor.submit(
            download_track,
            track["external_urls"]["spotify"])
        return True
    else:
        return False


