"""Spotipy helper"""
import os
import logging
import threading
import spotipy
from spotipy import SpotifyOAuth
from spotisub import spotisub
from spotisub import constants
from spotisub import tenancy
from spotisub.exceptions import SpotifyApiException


SP = None
SPOTIFY_SCOPE = ("user-top-read,user-library-read,"
                 "user-read-recently-played,playlist-read-private")

# One client per Spotisub account, so a job never imports another user's
# playlists. In single-user mode this stays empty and SP is used instead.
_user_clients = {}
_user_clients_lock = threading.Lock()


def get_secrets():
    """Get Spotify api keys from env vars"""
    client_id = os.environ.get(
        constants.SPOTIPY_CLIENT_ID,
        constants.SPOTIPY_CLIENT_ID_DEFAULT_VALUE)
    client_secret = os.environ.get(
        constants.SPOTIPY_CLIENT_SECRET,
        constants.SPOTIPY_CLIENT_SECRET_DEFAULT_VALUE)
    redirect_uri = os.environ.get(
        constants.SPOTIPY_REDIRECT_URI,
        constants.SPOTIPY_REDIRECT_URI_DEFAULT_VALUE)

    if (client_id != ""
        and client_secret != ""
            and redirect_uri != ""):
        secrets = {}
        secrets["client_id"] = client_id
        secrets["client_secret"] = client_secret
        secrets["redirect_uri"] = redirect_uri
        return secrets
    raise SpotifyApiException()


def create_sp_client(cache_path=None):
    """Creates the spotipy client, optionally with a per-user token cache"""
    secrets = get_secrets()
    scope = SPOTIFY_SCOPE
    if cache_path is None:
        cache_path = os.path.join(constants.CACHE_DIR, 'spotipy_cache')
    os.makedirs(os.path.dirname(cache_path) or constants.CACHE_DIR, exist_ok=True)
    
    try:
        creds = SpotifyOAuth(
            scope=scope,
            client_id=secrets["client_id"],
            client_secret=secrets["client_secret"],
            redirect_uri=secrets["redirect_uri"],
            open_browser=False,
            cache_path=cache_path)

        return spotipy.Spotify(auth_manager=creds)
    except EOFError as e:
        logging.error(
            "Failed to authenticate with Spotify in non-interactive environment. "
            "Please ensure a valid cached token exists at: %s", cache_path)
        logging.error(
            "To fix this, run Spotisub interactively once to obtain a valid token, "
            "or ensure the SPOTIPY_CACHE file is properly set up.")
        raise SpotifyApiException(
            "Spotify authentication failed in non-interactive mode. "
            "Please run Spotisub interactively first to cache a valid token.") from e


def _get_user_sp_client(user_id):
    """Return (building it once) the spotipy client of a Spotisub account"""
    with _user_clients_lock:
        client = _user_clients.get(user_id)
        if client is not None:
            return client
        if not tenancy.has_spotify_token(user_id):
            raise SpotifyApiException(
                "This account has not authorised Spotify yet: open the "
                "settings page and connect a Spotify account.")
        client = create_sp_client(
            cache_path=tenancy.spotify_cache_path(user_id))
        _user_clients[user_id] = client
        return client


def invalidate_user_client(user_id):
    """Forget the cached client of a user, after a new OAuth token was stored"""
    with _user_clients_lock:
        _user_clients.pop(user_id, None)


def get_spotipy_client():
    """Get the spotipy client of the acting user"""
    if tenancy.multi_user_enabled():
        user_id = tenancy.get_current_user_id()
        if user_id is not None:
            return _get_user_sp_client(user_id)
    return SP


def check_redirect_uri():
    """Warn when the configured redirect URI cannot reach the /callback route"""
    redirect_uri = os.environ.get(
        constants.SPOTIPY_REDIRECT_URI,
        constants.SPOTIPY_REDIRECT_URI_DEFAULT_VALUE)
    if redirect_uri.rstrip('/').endswith('/callback'):
        return
    expected = redirect_uri.rstrip('/') + '/callback'
    logging.warning(
        "SPOTIPY_REDIRECT_URI is %s but Spotisub answers the Spotify callback on "
        "/callback only: Spotify will send the browser to a page that does not "
        "exist. Set SPOTIPY_REDIRECT_URI=%s and whitelist that exact URL in the "
        "Spotify dashboard.", redirect_uri, expected)


check_redirect_uri()
SP = create_sp_client()
