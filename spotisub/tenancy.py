"""Spotisub tenancy module

Holds everything that makes Spotisub work for more than one person:

* the thread-local "acting user" of the current request or scheduled job,
* the per-user cache directory used for Spotify tokens, the pickled
  Subsonic/MusicBrainz cache and the settings file,
* the per-user Subsonic credentials.

When `MULTI_USER_ENABLED` is not `1` the acting user is always `None` and
every helper below falls back to the environment credentials, which is
exactly the single-tenant behaviour Spotisub had before.
"""
import json
import logging
import os
import threading
from contextlib import contextmanager

from spotisub import constants

SETTINGS_FILENAME = "settings.json"
SETTINGS_FILE_MODE = 0o600

SUBSONIC_SETTING_KEYS = (
    "subsonic_host",
    "subsonic_port",
    "subsonic_user",
    "subsonic_password",
    "subsonic_base_url",
    "subsonic_verify_ssl",
)

_local = threading.local()


def multi_user_enabled():
    """True when Spotisub is configured to serve several users."""
    return os.environ.get(
        constants.MULTI_USER_ENABLED,
        constants.MULTI_USER_ENABLED_DEFAULT_VALUE) == "1"


def get_current_user_id():
    """Return the id of the user the current thread is acting for, if any."""
    return getattr(_local, "user_id", None)


def get_current_username():
    """Return the name of the user the current thread is acting for, if any."""
    return getattr(_local, "username", None)


def set_current_user(user_id, username=None):
    """Bind (or clear with `None`) the acting user of the current thread."""
    _local.user_id = user_id
    _local.username = username


@contextmanager
def acting_as(user_id, username=None):
    """Run a block with `user_id` as the acting user, restoring it afterwards."""
    previous_user_id = get_current_user_id()
    previous_username = get_current_username()
    if user_id is not None and username is None:
        username = user_label(user_id)
    set_current_user(user_id, username)
    try:
        yield user_id
    finally:
        set_current_user(previous_user_id, previous_username)


def user_cache_dir(user_id=None):
    """Return the cache directory that belongs to `user_id`."""
    if user_id is None or not multi_user_enabled():
        return constants.CACHE_DIR
    path = os.path.join(constants.CACHE_DIR, "users", str(user_id))
    os.makedirs(path, exist_ok=True)
    return path


def cache_file(filename, user_id=None):
    """Return the per-user path of a cache filename."""
    user_id = get_current_user_id() if user_id is None else user_id
    return os.path.join(user_cache_dir(user_id), filename)


def _settings_path(user_id=None):
    """Return the settings file path of a user, or None outside multi-user mode."""
    user_id = get_current_user_id() if user_id is None else user_id
    if user_id is None or not multi_user_enabled():
        return None
    return os.path.join(user_cache_dir(user_id), SETTINGS_FILENAME)


def load_settings(user_id=None):
    """Load the stored settings of a user, empty dict when there are none."""
    path = _settings_path(user_id)
    if path is None or not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as settings_file:
            settings = json.load(settings_file)
    except (OSError, ValueError):
        logging.warning(
            "(%s) Ignoring unreadable user settings file %s",
            str(threading.current_thread().ident), path)
        return {}
    return settings if isinstance(settings, dict) else {}


def save_settings(user_id, settings):
    """Persist the settings of a user in a file readable only by its owner."""
    path = _settings_path(user_id)
    if path is None:
        return {}
    stored = load_settings(user_id)
    stored.update(settings)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    descriptor = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, SETTINGS_FILE_MODE)
    with os.fdopen(descriptor, "w", encoding="utf-8") as settings_file:
        json.dump(stored, settings_file)
    os.chmod(path, SETTINGS_FILE_MODE)
    return stored


def delete_settings(user_id):
    """Remove the settings (and credentials) stored for a user."""
    path = _settings_path(user_id)
    if path is not None and os.path.exists(path):
        os.remove(path)


def is_subsonic_configured(user_id=None):
    """True when a user has stored Subsonic credentials."""
    settings = load_settings(user_id)
    return bool(settings.get("subsonic_host")
                and settings.get("subsonic_user")
                and settings.get("subsonic_password"))


def spotify_cache_path(user_id=None):
    """Return the spotipy token cache path used for a user."""
    return cache_file("spotipy_cache", user_id)


def has_spotify_token(user_id=None):
    """True when a user already authorised Spotisub against their Spotify account."""
    return os.path.exists(spotify_cache_path(user_id))


def subsonic_settings(user_id=None):
    """Return the effective Subsonic settings of a user.

    Per-user values win over the environment; the environment stays the
    default so a multi-user install can still share one server (only the
    credentials differ).
    """
    settings = load_settings(user_id)
    host = settings.get("subsonic_host") or os.environ.get(
        constants.SUBSONIC_API_HOST, "")
    port = str(settings.get("subsonic_port") or "").strip() or os.environ.get(
        constants.SUBSONIC_API_PORT, "").strip()
    base_url = settings.get("subsonic_base_url")
    if base_url is None:
        base_url = os.environ.get(
            constants.SUBSONIC_API_BASE_URL,
            constants.SUBSONIC_API_BASE_URL_DEFAULT_VALUE)
    verify_ssl = settings.get("subsonic_verify_ssl")
    if verify_ssl is None:
        verify_ssl = os.environ.get(
            constants.SUBSONIC_API_VERIFY_SSL,
            constants.SUBSONIC_API_VERIFY_SSL_DEFAULT_VALUE) == "1"
    return {
        "subsonic_host": host,
        "subsonic_port": get_subsonic_port(host, port),
        "subsonic_user": settings.get("subsonic_user") or os.environ.get(
            constants.SUBSONIC_API_USER, ""),
        "subsonic_password": settings.get("subsonic_password") or os.environ.get(
            constants.SUBSONIC_API_PASS, ""),
        "subsonic_base_url": base_url,
        "subsonic_verify_ssl": verify_ssl,
    }


def get_subsonic_port(host, port_str):
    """Return the Subsonic port, inferring it from the host scheme when unset."""
    if str(port_str).strip():
        return int(str(port_str).strip())
    return 443 if str(host).startswith("https://") else 80


def subsonic_rest_url(user_id=None):
    """Return the Subsonic REST URL of a user, for logs and error messages."""
    settings = subsonic_settings(user_id)
    base_url = settings["subsonic_base_url"]
    rest_path = f"{base_url}/rest" if base_url else "/rest"
    return f"{settings['subsonic_host']}:{settings['subsonic_port']}{rest_path}"


def active_user_ids():
    """Return the users a scheduled job must run for.

    Single-tenant installs (and multi-user installs where nobody configured
    their account yet) keep the historical behaviour: one run driven by the
    environment credentials.
    """
    if not multi_user_enabled():
        return [None]
    from spotisub import database  # pylint: disable=import-outside-toplevel
    user_ids = [user_id for user_id in database.select_user_ids()
                if is_subsonic_configured(user_id)]
    return user_ids if user_ids else [None]


def user_label(user_id=None):
    """Return the label that prefixes the playlists of a user."""
    user_id = get_current_user_id() if user_id is None else user_id
    if user_id is None:
        return None
    from spotisub import database  # pylint: disable=import-outside-toplevel
    return database.select_username(user_id)


def scoped_playlist_name(name, user_id=None, username=None):
    """Prefix a playlist name with its owner, so two users can share a name."""
    if not multi_user_enabled() or name is None:
        return name
    username = username or get_current_username()
    if username is None:
        username = user_label(user_id)
    if not username:
        return name
    prefix = username + " - "
    return name if name.startswith(prefix) else prefix + name
