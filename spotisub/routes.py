"""Spotisub routes module"""
import logging
import os
import random
import threading
import json
import math
import string
import urllib
import subprocess
from threading import Lock
from time import sleep
from time import strftime
from requests import ConnectionError
from requests import ReadTimeout
from urllib3.exceptions import MaxRetryError
from werkzeug.exceptions import HTTPException
from flask import abort
from flask import Blueprint
from flask import Response
from flask import request
from flask import render_template
from flask import url_for
from flask import redirect
from flask import flash
from flask import session
from flask_restx import Api
from flask_restx import Resource
from flask_login import current_user
from flask_login import login_user
from flask_login import logout_user
from flask_login import login_required
from flask_socketio import SocketIO, emit, join_room, leave_room, close_room, rooms, disconnect
from pygtail import Pygtail
from apscheduler.jobstores.base import JobLookupError
from spotipy.exceptions import SpotifyException
from spotisub import spotisub
from spotisub import configuration_db
from spotisub.forms import LoginForm
from spotisub.forms import RegistrationForm
from spotisub import classes
from spotisub import database
from spotisub.classes import User
from spotisub import utils
from spotisub import constants
from spotisub import tenancy
from spotisub import generator
from spotisub.generator import scheduler
from spotisub.generator import subsonic_helper
from spotisub.generator import spotipy_helper
from spotisub.exceptions import SubsonicAuthException
from spotisub.exceptions import SubsonicOfflineException
from spotisub.exceptions import SpotifyApiException

reimport_all_poll_thread = None
playlist_poll_thread = None
log_poll_thread = None
tasks_poll_thread = None
thread_lock = Lock()


@spotisub.context_processor
def inject_multi_user():
    """Expose the multi-user switch to every template."""
    return {'multi_user_enabled': tenancy.multi_user_enabled()}


@spotisub.before_request
def bind_acting_user():
    """Bind the logged-in account as the acting user of the request thread."""
    user_id = None
    username = None
    try:
        if current_user is not None and current_user.is_authenticated:
            user_id = current_user.id
            username = current_user.username
    except Exception:  # pylint: disable=broad-except
        # Socket.IO may run this hook outside a login context.
        user_id = None
        username = None
    tenancy.set_current_user(user_id, username)


@spotisub.before_request
def check_session_cookie():
    """Detect stale/invalid session cookies and clear them before they cause a redirect loop.

    When the SECRET_KEY changes (e.g. after a stack restart with the old random key),
    Flask cannot decode the existing session cookie and silently returns an empty session.
    The cookie still exists in the browser, so without this check the app loops between
    a @login_required route and the login page (which sees current_user.is_authenticated
    as True from a previous valid session that it can no longer read).
    """
    skip_endpoints = {'login', 'register', 'logout', 'static', 'spotify_callback'}
    if request.endpoint in skip_endpoints or (request.path or '').startswith('/api/'):
        return
    if request.cookies.get('session') and '_user_id' not in session:
        session.clear()
        logging.warning('Stale session cookie detected, clearing and redirecting to login')
        return redirect(url_for('login'))


@spotisub.after_request
def after_request(response):
    """Excluding healthcheck endpoint from logging"""
    if not request.path.startswith('/api/v1/utils/healthcheck'):
        timestamp = strftime('[%Y-%b-%d %H:%M]')
        logging.debug(
            '%s %s %s %s %s %s',
            timestamp,
            request.remote_addr,
            request.method,
            request.scheme,
            request.full_path,
            response.status
        )
    return response


@spotisub.errorhandler(Exception)
def all_exception_handler(error):
    """Exception handler

    HTTP errors (unknown URL, wrong method, aborted request) keep their own
    status code: they are not application bugs, so they must not be reported
    as a server error. REST clients get the usual {"status": "ko"} payload.

    Anything else is a real bug: the traceback goes to the log through
    utils.write_exception() and the client receives a 500 page. The exception
    text is never rendered, it used to leak internal paths and database URIs
    to every logged-in user.
    """
    is_api = request.path.startswith('/api/')
    if isinstance(error, HTTPException):
        # 404s from link scanners are expected noise, only real server-side
        # HTTP errors are worth a warning in the log.
        logging.log(
            logging.WARNING if (error.code or 500) >= 500 else logging.DEBUG,
            'HTTP %s on %s: %s',
            error.code, request.path, error.description)
        if is_api:
            return get_response_json(
                get_json_message(
                    error.description or error.name, False),
                error.code)
        return error
    utils.write_exception()
    try:
        configuration_db.session.rollback()
    except Exception:  # pylint: disable=broad-except
        logging.warning('Session rollback after an unhandled error failed',
                        exc_info=True)
    if is_api:
        return get_response_json(
            get_json_message('Internal server error', False), 500)
    return render_template('errors/500.html',
                           title='Unexpected Error',
                           errors=[]), 500


blueprint = Blueprint('api', __name__, url_prefix='/api/v1')
api = Api(blueprint, doc='/docs/')
spotisub.register_blueprint(blueprint)

socketio = SocketIO(
    spotisub,
    async_mode=None,
    logger=False,
    engineio_logger=False)
thread = None
thread_lock = Lock()


def get_response_json(data, status):
    """Generates json response"""
    r = Response(response=data, status=status, mimetype="application/json")
    r.headers["Content-Type"] = "application/json; charset=utf-8"
    r.headers["Accept"] = "application/json"
    return r


def get_json_message(message, is_ok):
    """Generates json message"""
    data = {
        "status": "ko" if is_ok is False else "ok",
        "message": message,
    }
    return json.dumps(data)


def is_job_scheduled(job_id):
    """Whether the scheduler currently has this job registered."""
    return scheduler.get_job(job_id) is not None


def job_not_scheduled_response(job_id, remedy):
    """JSON 409 telling the caller why a scheduler job cannot be started."""
    return get_response_json(
        get_json_message(
            "The '" + job_id + "' job is not scheduled. " + remedy, False),
        409)


def run_job_in_background(job_id):
    """Run a registered scheduler job in a worker thread.

    The job can disappear between the registration check and this call (its
    playlist was deleted, the environment switch was turned off), so the
    lookup error is logged instead of escaping the thread unhandled.
    """
    def run():
        try:
            scheduler.run_job(job_id)
        except JobLookupError:
            logging.warning(
                '(%s) Scheduled job %s is no longer registered, skipping',
                str(threading.current_thread().ident), job_id)
    threading.Thread(target=run).start()


@spotisub.route('/')
@spotisub.route('/overview/')
@spotisub.route('/overview/<int:page>/')
@spotisub.route('/overview/<int:page>/<int:limit>/')
@spotisub.route('/overview/<int:page>/<int:limit>/<string:order>/')
@spotisub.route('/overview/<int:page>/<int:limit>/<string:order>/<int:asc>/')
@login_required
def overview(
        page=1,
        limit=100,
        order='playlist_info.subsonic_playlist_name',
        asc=1):
    """Overview Endpoint"""
    title = 'Overview'
    spotipy_helper.get_secrets()
    all_playlists, song_count = subsonic_helper.select_all_playlists(
        spotipy_helper, page=page - 1, limit=limit, order=order, asc=(asc == 1))
    total_pages = math.ceil(song_count / limit)
    pagination_array, prev_page, next_page = utils.get_pagination(
        page, total_pages)
    sorting_dict = {}
    sorting_dict["Playlist Name"] = "playlist_info.subsonic_playlist_name"
    sorting_dict["Type"] = "playlist_info.type"
    return render_template('overview.html',
                           title=title,
                           playlists=all_playlists,
                           pagination_array=pagination_array,
                           prev_page=prev_page,
                           next_page=next_page,
                           current_page=page,
                           total_pages=total_pages,
                           limit=limit,
                           result_size=song_count,
                           order=order,
                           asc=asc,
                           sorting_dict=sorting_dict)


@spotisub.route('/reimport_all/')
@login_required
def reimport_all(uuid=None):
    """Reimport all playlists"""
    if not generator.reimport_all():
        flash('This import process is already running, please wait for it to finish or restart Spotisub to stop it.')
    return redirect(url_for('overview'))


@spotisub.route('/reimport/<string:uuid>/')
@login_required
def reimport(uuid=None):
    """Reimport a playlist"""
    if uuid is not None and not database.is_playlist_visible(
            uuid, tenancy.get_current_user_id()):
        abort(404)
    playlist_info_running = generator.reimport(uuid)
    if playlist_info_running is not None:
        type = string.capwords(playlist_info_running.type.replace("_", " "))
        flash(
            'A ' +
            type +
            ' import process is already running, please wait for it to finish or restart Spotisub to stop it. You can check the status going to System > Tasks.')
    return redirect(url_for('playlist', uuid=uuid))


@spotisub.route('/download_song/<string:uri>/')
@login_required
def download_song(uri=None):
    """Download a Spotify song with spotdl"""
    spotipy_helper.get_secrets()
    status = subsonic_helper.download_song(spotipy_helper, uri)
    if status is False:
        return get_response_json(
            get_json_message(
                "No Spotify URL found for " + uri,
                False),
            206)
    elif status is True:
        return get_response_json(
            get_json_message(
                "Queued a download for " + uri,
                True),
            200)


@spotisub.route('/')
@spotisub.route('/overview_content/')
@spotisub.route('/overview_content/<int:page>/')
@spotisub.route('/overview_content/<int:page>/<int:limit>/')
@spotisub.route('/overview_content/<int:page>/<int:limit>/<string:order>/')
@spotisub.route('/overview_content/<int:page>/<int:limit>/<string:order>/<int:asc>/')
@login_required
def overview_content(
        page=1,
        limit=100,
        order='playlist_info.subsonic_playlist_name',
        asc=1):
    """Overview content Endpoint"""
    spotipy_helper.get_secrets()
    all_playlists, song_count = subsonic_helper.select_all_playlists(
        spotipy_helper, page=page - 1, limit=limit, order=order, asc=(asc == 1))
    sorting_dict = {}
    sorting_dict["Playlist Name"] = "playlist_info.subsonic_playlist_name"
    sorting_dict["Type"] = "playlist_info.type"
    return render_template('overview_content.html',
                           playlists=all_playlists,
                           limit=limit,
                           result_size=song_count,
                           order=order,
                           asc=asc)


@spotisub.route('/playlist/')
@spotisub.route('/playlist/<string:uuid>/')
@spotisub.route('/playlist/<string:uuid>/<int:page>/')
@spotisub.route('/playlist/<string:uuid>/<int:page>/<int:limit>/')
@spotisub.route('/playlist/<string:uuid>/<int:page>/<int:limit>/<string:order>/')
@spotisub.route('/playlist/<string:uuid>/<int:page>/<int:limit>/<string:order>/<int:asc>/')
@login_required
def playlist(uuid=None, page=1, limit=25,
             order='spotify_song.title', asc=1):
    """Playlist Endpoint"""
    title = 'Playlist'
    if uuid is not None and not database.is_playlist_visible(
            uuid, tenancy.get_current_user_id()):
        abort(404)
    playlists, song_count = subsonic_helper.select_all_songs(
        page=page - 1, limit=limit, order=order, asc=(asc == 1), playlist_uuid=uuid)
    total_pages = math.ceil(song_count / limit)
    pagination_array, prev_page, next_page = utils.get_pagination(
        page, total_pages)

    playlist_info = subsonic_helper.select_playlist_info_by_uuid(
        spotipy_helper, uuid)

    sorting_dict = {}
    sorting_dict["Status"] = "subsonic_spotify_relation.subsonic_song_id"
    sorting_dict["Spotify Song Title"] = "spotify_song.title"
    sorting_dict["Spotify Artist"] = "spotify_artist.name"
    sorting_dict["Spotify Album"] = "spotify_album.name"
    sorting_dict["Playlist Name"] = "playlist_info.subsonic_playlist_name"

    return render_template('playlist.html',
                           title=title,
                           playlists=playlists,
                           uuid=uuid,
                           pagination_array=pagination_array,
                           prev_page=prev_page,
                           next_page=next_page,
                           current_page=page,
                           total_pages=total_pages,
                           limit=limit,
                           result_size=song_count,
                           order=order,
                           asc=asc,
                           playlist_info=playlist_info,
                           sorting_dict=sorting_dict)


@spotisub.route('/playlists/')
@spotisub.route('/playlists/<int:missing_only>/')
@spotisub.route('/playlists/<int:missing_only>/<int:page>/')
@spotisub.route('/playlists/<int:missing_only>/<int:page>/<int:limit>/')
@spotisub.route('/playlists/<int:missing_only>/<int:page>/<int:limit>/<string:order>/')
@spotisub.route('/playlists/<int:missing_only>/<int:page>/<int:limit>/<string:order>/<int:asc>/')
@spotisub.route('/playlists/<int:missing_only>/<int:page>/<int:limit>/<string:order>/<int:asc>/<string:search>/')
@login_required
def playlists(missing_only=0, page=1, limit=25,
              order='spotify_song.title', asc=1, search=None):
    """Playlists Endpoint"""
    title = 'Missing' if missing_only == 1 else 'Manage'
    missing_bool = True if missing_only == 1 else False
    playlists, song_count = subsonic_helper.select_all_songs(
        missing_only=missing_bool, page=page - 1, limit=limit, order=order, asc=(asc == 1), search=search)
    total_pages = math.ceil(song_count / limit)
    pagination_array, prev_page, next_page = utils.get_pagination(
        page, total_pages)

    sorting_dict = {}
    sorting_dict["Status"] = "subsonic_spotify_relation.subsonic_song_id"
    sorting_dict["Spotify Song Title"] = "spotify_song.title"
    sorting_dict["Spotify Artist"] = "spotify_artist.name"
    sorting_dict["Spotify Album"] = "spotify_album.name"
    sorting_dict["Playlist Name"] = "playlist_info.subsonic_playlist_name"

    return render_template('playlists.html',
                           title=title,
                           playlists=playlists,
                           missing_only=missing_only,
                           pagination_array=pagination_array,
                           prev_page=prev_page,
                           next_page=next_page,
                           current_page=page,
                           total_pages=total_pages,
                           limit=limit,
                           result_size=song_count,
                           order=order,
                           asc=asc,
                           search=search,
                           sorting_dict=sorting_dict)


@spotisub.route('/song/<string:uuid>/')
@spotisub.route('/song/<string:uuid>/<int:page>/')
@spotisub.route('/song/<string:uuid>/<int:page>/<int:limit>/')
@spotisub.route('/song/<string:uuid>/<int:page>/<int:limit>/<string:order>/')
@spotisub.route('/song/<string:uuid>/<int:page>/<int:limit>/<string:order>/<int:asc>/')
@login_required
def song(uuid=None, page=1, limit=25, order='spotify_song.title', asc=1):
    """Song Endpoint"""
    title = 'Song'
    spotipy_helper.get_secrets()
    song1, songs, song_count = subsonic_helper.load_song(
        uuid, spotipy_helper, page=page - 1, limit=limit, order=order, asc=(asc == 1))
    if song1 is None:
        abort(404)
    total_pages = math.ceil(song_count / limit)
    pagination_array, prev_page, next_page = utils.get_pagination(
        page, total_pages)

    sorting_dict = {}
    sorting_dict["Status"] = "subsonic_spotify_relation.subsonic_song_id"
    sorting_dict["Spotify Song Title"] = "spotify_song.title"
    sorting_dict["Spotify Artist"] = "spotify_artist.name"
    sorting_dict["Spotify Album"] = "spotify_album.name"
    sorting_dict["Playlist Name"] = "playlist_info.subsonic_playlist_name"

    return render_template('song.html',
                           title=title,
                           song=song1,
                           uuid=uuid,
                           songs=songs,
                           pagination_array=pagination_array,
                           prev_page=prev_page,
                           next_page=next_page,
                           current_page=page,
                           total_pages=total_pages,
                           limit=limit,
                           result_size=song_count,
                           order=order,
                           asc=asc,
                           sorting_dict=sorting_dict)


@spotisub.route('/album/<string:uuid>/')
@spotisub.route('/album/<string:uuid>/<int:page>/')
@spotisub.route('/album/<string:uuid>/<int:page>/<int:limit>/')
@spotisub.route('/album/<string:uuid>/<int:page>/<int:limit>/<string:order>/')
@spotisub.route('/album/<string:uuid>/<int:page>/<int:limit>/<string:order>/<int:asc>/')
@login_required
def album(uuid=None, page=1, limit=25, order='spotify_song.title', asc=1):
    """Album Endpoint"""
    title = 'Album'
    spotipy_helper.get_secrets()
    album1, songs, song_count = subsonic_helper.load_album(
        uuid, spotipy_helper, page=page - 1, limit=limit, order=order, asc=(asc == 1))
    if album1 is None:
        abort(404)
    total_pages = math.ceil(song_count / limit)
    pagination_array, prev_page, next_page = utils.get_pagination(
        page, total_pages)
    sorting_dict = {}
    sorting_dict["Status"] = "subsonic_spotify_relation.subsonic_song_id"
    sorting_dict["Spotify Song Title"] = "spotify_song.title"
    sorting_dict["Spotify Artist"] = "spotify_artist.name"
    sorting_dict["Spotify Album"] = "spotify_album.name"
    sorting_dict["Playlist Name"] = "playlist_info.subsonic_playlist_name"
    return render_template('album.html',
                           title=title,
                           album=album1,
                           uuid=uuid,
                           songs=songs,
                           pagination_array=pagination_array,
                           prev_page=prev_page,
                           next_page=next_page,
                           current_page=page,
                           total_pages=total_pages,
                           limit=limit,
                           result_size=song_count,
                           order=order,
                           asc=asc,
                           sorting_dict=sorting_dict)


@spotisub.route('/artist/<string:uuid>/')
@spotisub.route('/artist/<string:uuid>/<int:page>/')
@spotisub.route('/artist/<string:uuid>/<int:page>/<int:limit>/')
@spotisub.route('/artist/<string:uuid>/<int:page>/<int:limit>/<string:order>/')
@spotisub.route('/artist/<string:uuid>/<int:page>/<int:limit>/<string:order>/<int:asc>/')
@login_required
def artist(uuid=None, page=1, limit=25, order='spotify_song.title', asc=1):
    """Artist Endpoint"""
    title = 'Artist'
    spotipy_helper.get_secrets()
    artist1, songs, song_count = subsonic_helper.load_artist(
        uuid, spotipy_helper, page=page - 1, limit=limit, order=order, asc=(asc == 1))
    if artist1 is None:
        abort(404)
    total_pages = math.ceil(song_count / limit)
    pagination_array, prev_page, next_page = utils.get_pagination(
        page, total_pages)
    sorting_dict = {}
    sorting_dict["Status"] = "subsonic_spotify_relation.subsonic_song_id"
    sorting_dict["Spotify Song Title"] = "spotify_song.title"
    sorting_dict["Spotify Artist"] = "spotify_artist.name"
    sorting_dict["Spotify Album"] = "spotify_album.name"
    sorting_dict["Playlist Name"] = "playlist_info.subsonic_playlist_name"
    return render_template('artist.html',
                           title=title,
                           artist=artist1,
                           uuid=uuid,
                           songs=songs,
                           pagination_array=pagination_array,
                           prev_page=prev_page,
                           next_page=next_page,
                           current_page=page,
                           total_pages=total_pages,
                           limit=limit,
                           result_size=song_count,
                           order=order,
                           asc=asc,
                           sorting_dict=sorting_dict)


@spotisub.route('/tasks')
@login_required
def tasks():
    """Tasks Endpoint"""
    title = 'Tasks'
    return render_template('tasks.html',
                           title=title,
                           tasks=generator.get_tasks())


@spotisub.route('/logs')
@login_required
def logs():
    """Logs Endpoint"""
    title = 'Logs'
    array_lines = []
    log_path = os.path.join(constants.CACHE_DIR, 'spotisub.log')
    try:
        with open(log_path, 'rt', buffering=1) as file:
            for line in file:
                array_lines.append(line.strip())
    except FileNotFoundError:
        logging.warning('Log file %s does not exist yet', log_path)
    return render_template('logs.html',
                           title=title,
                           lines=array_lines)


@socketio.event
def connect():
    global reimport_all_poll_thread
    global playlist_poll_thread
    global log_poll_thread
    global tasks_poll_thread
    with thread_lock:
        if reimport_all_poll_thread is None:
            reimport_all_poll_thread = socketio.start_background_task(
                poll_overview)
        if playlist_poll_thread is None:
            playlist_poll_thread = socketio.start_background_task(
                poll_playlist)
        if log_poll_thread is None:
            log_poll_thread = socketio.start_background_task(poll_log)
        if tasks_poll_thread is None:
            tasks_poll_thread = socketio.start_background_task(poll_tasks)
    emit('my_response', {'data': 'Connected', 'count': 0})


def poll_overview():
    """Poll Overview Endpoint"""
    with spotisub.test_request_context('/'):
        while True:
            if utils.check_thread_running_by_name("reimport_all"):
                emit('reimport_all_response',
                     {'data': 'Reimport All job is running',
                      'status': 1},
                     namespace='/',
                     broadcast=True)
            else:
                emit('reimport_all_response',
                     {'data': 'Reimport All job is not running',
                      'status': 0},
                     namespace='/',
                     broadcast=True)
            socketio.sleep(5)


def poll_playlist():
    """Poll Playlist Endpoint"""
    with spotisub.test_request_context('/'):
        while True:
            uuids = generator.poll_playlist()
            if len(uuids) > 0:
                emit('playlist_response',
                     {'data': 'Playlist import is running',
                      'uuids': uuids,
                      'status': 1},
                     namespace='/',
                     broadcast=True)
            else:
                emit('playlist_response',
                     {'data': 'Playlist import is not running',
                      'uuids': uuids,
                      'status': 0},
                     namespace='/',
                     broadcast=True)
            socketio.sleep(5)


def poll_tasks():
    """Poll Tasks Endpoint"""
    with spotisub.test_request_context('/'):
        while True:
            emit(
                'tasks_response',
                generator.get_tasks(),
                namespace='/',
                broadcast=True)
            socketio.sleep(5)


def poll_log():
    with spotisub.test_request_context('/'):
        log_path = os.path.join(constants.CACHE_DIR, 'spotisub.log')
        try:
            file = open(log_path, 'rt')
        except FileNotFoundError:
            logging.warning('Log file %s does not exist yet', log_path)
            return
        with file:
            seek = 0
            sleep_t = None

            while True:
                file.seek(seek)
                line = file.readline()
                where = file.tell()

                if line:
                    if seek != where:
                        sleep_t = None
                        emit(
                            'log_response', {
                                'data': line.strip(), 'status': 1}, namespace='/', broadcast=True)
                else:
                    sleep_t = 0.04

                seek = where

                if sleep_t:
                    sleep(sleep_t)


@spotisub.route('/ignore/<string:type>/<string:uuid>/<int:value>/')
@login_required
def ignore(type=None, uuid=None, value=None):
    """Set ignored value to an object"""
    if type == 'playlist' and uuid is not None and not database.is_playlist_visible(
            uuid, tenancy.get_current_user_id()):
        abort(404)
    subsonic_helper.set_ignore(type, uuid, value)
    return get_response_json(
        get_json_message(
            "Setting ignored to " +
            str(value) +
            " to object with uuid " +
            uuid +
            ", type: " +
            type,
            True),
        200)


@spotisub.route('/login', methods=['GET', 'POST'])
def login():
    """Login Endpoint"""
    if current_user.is_authenticated:
        return redirect(url_for('overview'))
    if not database.user_exists():
        return redirect(url_for('register'))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data).first()
        if user is None or not user.check_password(form.password.data):
            flash('Invalid username or password')
            return redirect(url_for('login'))
        login_user(user, remember=form.remember_me.data)
        return redirect(url_for('overview'))
    return render_template('login.html', title='Login', form=form)


@spotisub.route('/register', methods=['GET', 'POST'])
def register():
    """Register Endpoint"""
    if current_user.is_authenticated:
        return redirect(url_for('overview'))
    if database.user_exists() and not tenancy.multi_user_enabled():
        flash('Spotisub user already exists. Please log in to continue')
        return redirect(url_for('login'))
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(username=form.username.data)
        user.set_password(form.password.data)
        configuration_db.session.add(user)
        configuration_db.session.commit()
        flash('Spotisub user successfully created. Please log in to continue')
        return redirect(url_for('login'))
    return render_template(
        'register.html', title='Create Spotisub credentials', form=form)


@spotisub.route('/logout')
@login_required
def logout():
    """Used to log out a user"""
    tenancy.set_current_user(None)
    logout_user()
    return redirect(url_for('login'))


@spotisub.route('/settings/', methods=['GET', 'POST'])
@login_required
def settings():
    """Per-user settings: own Subsonic account and own Spotify authorisation"""
    if not tenancy.multi_user_enabled():
        flash(
            'Multi-user mode is disabled: Spotisub reads the SUBSONIC_* and '
            'Spotify credentials from the environment.')
        return redirect(url_for('overview'))
    if not getattr(current_user, 'is_authenticated', False):
        return redirect(url_for('login'))
    if request.method == 'POST':
        stored = {}
        for field in ('subsonic_host', 'subsonic_port', 'subsonic_user',
                      'subsonic_base_url'):
            value = request.form.get(field, '').strip()
            if value != '':
                stored[field] = value
            else:
                stored[field] = ''
        stored['subsonic_verify_ssl'] = request.form.get(
            'subsonic_verify_ssl') == '1'
        password = request.form.get('subsonic_password', '')
        if password:
            stored['subsonic_password'] = password
        tenancy.save_settings(current_user.id, stored)
        subsonic_helper.invalidate_user_connection(current_user.id)
        flash('Settings saved')
        return redirect(url_for('settings'))
    effective = tenancy.subsonic_settings(current_user.id)
    return render_template(
        'settings.html',
        title='Settings',
        settings=effective,
        has_password=tenancy.is_subsonic_configured(current_user.id),
        spotify_connected=tenancy.has_spotify_token(current_user.id),
        username=current_user.username)


nsgenerate = api.namespace('generate', 'Generate APIs')


RECOMMENDATIONS_GONE_MESSAGE = (
    "Spotify removed the recommendations API in December 2024, so this "
    "endpoint is retired and no playlist is generated.")


@nsgenerate.route('/artist_recommendations')
class ArtistRecommendationsClass(Resource):
    """Artist reccomendations class"""

    def get(self):
        """Artist reccomendations endpoint (retired upstream)"""
        return get_response_json(
            get_json_message(RECOMMENDATIONS_GONE_MESSAGE, False), 410)


@nsgenerate.route('/artist_top_tracks')
class ArtistTopTracksClass(Resource):
    """Artist top tracks class"""

    def get(self):
        """Artist top tracks endpoint"""
        spotipy_helper.get_secrets()
        subsonic_helper.check_pysonic_connection()
        artist_names = subsonic_helper.get_artists_array_names()
        if len(artist_names) == 0:
            return get_response_json(
                get_json_message(
                    "No artists found in your library",
                    True),
                206)
        if not is_job_scheduled(constants.JOB_ATT_ID):
            return job_not_scheduled_response(
                constants.JOB_ATT_ID,
                "Set ARTIST_PLAYLIST_ENABLED=1 and let a library scan "
                "finish so an artist top-tracks playlist exists.")
        run_job_in_background(constants.JOB_ATT_ID)
        return get_response_json(
            get_json_message(
                "Generating a random artist top tracks playlist",
                True),
            200)


@nsgenerate.route('/recommendations')
class RecommendationsClass(Resource):
    """Recommendations class"""

    def get(self):
        """Recommendations endpoint (retired upstream)"""
        return get_response_json(
            get_json_message(RECOMMENDATIONS_GONE_MESSAGE, False), 410)


nsimport = api.namespace('import', 'Generate APIs')


@nsimport.route('/user_playlist')
class UserPlaylistsClass(Resource):
    """User playlists class"""

    def get(self):
        """User playlists endpoint"""
        spotipy_helper.get_secrets()
        subsonic_helper.check_pysonic_connection()
        if not is_job_scheduled(constants.JOB_UP_ID):
            return job_not_scheduled_response(
                constants.JOB_UP_ID,
                "Let a library scan finish so Spotisub has a Spotify "
                "playlist to import.")
        run_job_in_background(constants.JOB_UP_ID)
        return get_response_json(get_json_message(
            "Importing a random playlist", True), 200)


@nsimport.route('/saved_tracks')
class SavedTracksClass(Resource):
    """Saved tracks class"""

    def get(self):
        """Saved tracks endpoint"""
        spotipy_helper.get_secrets()
        subsonic_helper.check_pysonic_connection()
        if not is_job_scheduled(constants.JOB_ST_ID):
            return job_not_scheduled_response(
                constants.JOB_ST_ID,
                "Let a library scan finish so the Saved Tracks playlist "
                "exists.")
        run_job_in_background(constants.JOB_ST_ID)
        return get_response_json(get_json_message(
            "Importing your saved tracks", True), 200)


@spotisub.route('/authenticate-spotify', methods=['POST'])
@login_required
def authenticate_spotify():
    """Generate Spotify authorization URL for user to visit"""
    try:
        import os
        from spotipy import SpotifyOAuth
        
        # Get Spotify credentials from environment
        client_id = os.environ.get("SPOTIPY_CLIENT_ID")
        client_secret = os.environ.get("SPOTIPY_CLIENT_SECRET")
        redirect_uri = os.environ.get(
            constants.SPOTIPY_REDIRECT_URI,
            constants.SPOTIPY_REDIRECT_URI_DEFAULT_VALUE)
        
        if not all([client_id, client_secret]):
            raise ValueError(
                "Missing SPOTIPY_CLIENT_ID / SPOTIPY_CLIENT_SECRET; "
                f"whitelist {redirect_uri} in the Spotify dashboard")
        
        # Create OAuth manager for authentication
        scope = spotipy_helper.SPOTIFY_SCOPE
        if tenancy.multi_user_enabled():
            cache_path = tenancy.spotify_cache_path(current_user.id)
        else:
            cache_path = os.path.join(constants.CACHE_DIR, "spotipy_cache")
        
        creds = SpotifyOAuth(
            scope=scope,
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            open_browser=False,
            cache_path=cache_path
        )
        
        # Generate authorization URL
        auth_url = creds.get_authorize_url()
        
        # Store OAuth object in session for use in callback
        session['spotify_oauth'] = {
            'client_id': client_id,
            'client_secret': client_secret,
            'redirect_uri': redirect_uri,
            'cache_path': cache_path,
            'scope': scope,
            'user_id': current_user.id if tenancy.multi_user_enabled() else None
        }
        
        logging.info("Spotify auth URL generated: %s", auth_url)
        flash(f'Opening Spotify authorization in a new tab...', 'info')
        
        # Return JSON with auth URL for JavaScript to open in new tab
        return get_response_json(
            json.dumps({'auth_url': auth_url, 'status': 'ok'}),
            200
        )
        
    except ValueError as e:
        logging.error("Spotify auth config error: %s", str(e))
        return get_response_json(
            json.dumps({'status': 'error', 'message': f'Spotify is not configured: {e}'}),
            400
        )
    except Exception as e:
        logging.error("Spotify auth error: %s", str(e))
        return get_response_json(
            json.dumps({'status': 'error', 'message': 'Error generating auth URL. Check logs for details.'}),
            400
        )


@spotisub.route('/callback')
def spotify_callback():
    """Handle Spotify OAuth callback with authorization code"""
    try:
        import os
        from spotipy import SpotifyOAuth
        
        # Get the authorization code from the query string
        code = request.args.get('code')
        if not code:
            flash('No authorization code received from Spotify', 'danger')
            return redirect(url_for('overview'))
        
        # Retrieve OAuth credentials from session
        if 'spotify_oauth' not in session:
            flash('Session expired. Please try authentication again.', 'danger')
            return redirect(url_for('overview'))
        
        oauth_data = session['spotify_oauth']
        
        # Create OAuth manager with stored credentials
        creds = SpotifyOAuth(
            scope=oauth_data['scope'],
            client_id=oauth_data['client_id'],
            client_secret=oauth_data['client_secret'],
            redirect_uri=oauth_data['redirect_uri'],
            open_browser=False,
            cache_path=oauth_data['cache_path']
        )
        
        # Exchange authorization code for access token
        # The get_access_token() method will handle the code exchange and caching
        token = creds.get_access_token(code)
        
        if token:
            logging.info("Spotify token successfully exchanged and cached")
            user_id = oauth_data.get('user_id')
            if user_id is not None:
                # Multi-user: this token belongs to one account only.
                spotipy_helper.invalidate_user_client(user_id)
            else:
                # Reload the spotipy client with the new credentials
                spotipy_helper.SP = spotipy_helper.create_sp_client()
            flash('Spotify authentication successful!', 'success')
        else:
            logging.error("Failed to exchange Spotify auth code for token")
            flash('Failed to exchange authorization code. Please try again.', 'danger')
        
        # Clear session data
        if 'spotify_oauth' in session:
            del session['spotify_oauth']
        
        return redirect(url_for('overview'))
        
    except Exception as e:
        logging.error("Spotify callback error: %s", str(e))
        flash('Error during Spotify authentication callback. Check logs for details.', 'danger')
        # Clear session data on error
        if 'spotify_oauth' in session:
            del session['spotify_oauth']
        return redirect(url_for('overview'))


@spotisub.route('/check-subsonic-status', methods=['POST'])
@login_required
def check_subsonic_status():
    """Check if Subsonic server is online"""
    if tenancy.multi_user_enabled():
        effective = tenancy.subsonic_settings(current_user.id)
        host = effective["subsonic_host"]
        user = effective["subsonic_user"]
        verify_ssl = effective["subsonic_verify_ssl"]
        port = effective["subsonic_port"]
    else:
        host = os.environ.get(constants.SUBSONIC_API_HOST, '')
        user = os.environ.get(constants.SUBSONIC_API_USER, '')
        verify_ssl = os.environ.get(
            constants.SUBSONIC_API_VERIFY_SSL,
            constants.SUBSONIC_API_VERIFY_SSL_DEFAULT_VALUE) == "1"
        port = constants.get_subsonic_port()
    try:
        subsonic_helper.check_pysonic_connection()
        logging.info("Subsonic connectivity check successful")
        return get_response_json(
            json.dumps({
                'status': 'ok',
                'message': (
                    f"Connected to {host}:{port}\n"
                    f"User: {user}\n"
                    f"Server Status: Online\n"
                    f"SSL Verification: {'Enabled' if verify_ssl else 'Disabled'}"
                )
            }),
            200)
    except SubsonicAuthException as e:
        # The server answered, it just rejected the credentials: do not call
        # it "offline", that sends operators looking in the wrong place (#98).
        logging.error("Subsonic authentication check failed: %s", str(e))
        return get_response_json(
            json.dumps({
                'status': 'error',
                'title': 'Subsonic Authentication Failed',
                'message': str(e)
            }), 200)
    except Exception as e:
        logging.error("Subsonic connectivity check failed: %s", str(e))
        return get_response_json(
            json.dumps({
                'status': 'error',
                'title': 'Subsonic Server Offline',
                'message': str(e) or 'Failed to connect to Subsonic server'
            }), 200)


nsutils = api.namespace('utils', 'Utils APIs')


@nsutils.route('/healthcheck')
class Healthcheck(Resource):
    """Healthcheck class"""

    def get(self):
        """Healthcheck endpoint"""
        return "Ok!"
