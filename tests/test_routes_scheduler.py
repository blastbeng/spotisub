"""Regression tests for the REST endpoints in spotisub.routes.

The /api/v1/import/* and /api/v1/generate/* endpoints start a scheduler job in
a background thread. They used to reference `scheduler` without importing it,
so every call raised NameError inside the handler and returned the HTML error
page instead of a JSON response.

They also used to answer 200 for work that could never start: the retired
recommendation jobs are never registered, and the import/artist jobs only
exist after a library scan. The tests below pin the honest responses.

The handlers are called directly: the suite's flask_restx stub does not
register real routes, and the response contract lives in the handler anyway.
"""
import json
import logging
import threading
import time

import pytest

from spotisub import constants, generator, routes


class FakeScheduler:
    """Stand-in for the APScheduler instance held by spotisub.generator."""

    def __init__(self, registered=(), raises=None):
        self.registered = set(registered)
        self.raises = raises
        self.ran = []
        self.lock = threading.Lock()

    def get_job(self, job_id):
        """Mimic scheduler.get_job(): a job object or None."""
        return object() if job_id in self.registered else None

    def run_job(self, job_id):
        """Mimic scheduler.run_job(), recording the call."""
        if self.raises is not None:
            raise self.raises
        with self.lock:
            self.ran.append(job_id)


def _wait_for(predicate, timeout=2.0):
    """Wait for a background thread to reach the expected state."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


@pytest.fixture(autouse=True)
def offline_fixture(monkeypatch):
    """Stub the Spotify/Subsonic calls these handlers make before the job."""
    monkeypatch.setattr(routes.spotipy_helper, "get_secrets", lambda: None)
    monkeypatch.setattr(
        routes.subsonic_helper, "check_pysonic_connection", lambda: None)


def _use_scheduler(monkeypatch, scheduler):
    """Replace the scheduler the routes use."""
    monkeypatch.setattr(routes, "scheduler", scheduler)
    return scheduler


def _payload(response):
    """Decode the JSON body of an API response."""
    return json.loads(response.get_data(as_text=True))


def test_routes_imports_the_generator_scheduler():
    """The name the endpoints call must resolve to the running scheduler."""
    assert routes.scheduler is generator.scheduler


def test_scheduler_can_look_up_an_unregistered_job():
    """get_job() on an unknown id returns None, it must not raise.

    This is what the endpoints rely on to decide whether a job is already
    scheduled, so it also pins the APScheduler behaviour they assume.
    """
    assert routes.scheduler.get_job("no-such-job-id") is None


@pytest.mark.parametrize("resource", [
    routes.RecommendationsClass,
    routes.ArtistRecommendationsClass,
])
def test_retired_recommendation_endpoints_answer_410(resource):
    """Spotify removed /v1/recommendations: the endpoint is gone, not 'ok'."""
    response = resource().get()

    assert response.status_code == 410
    body = _payload(response)
    assert body["status"] == "ko"
    assert "December 2024" in body["message"]


def test_artist_top_tracks_reports_an_empty_library(monkeypatch):
    """An empty library is 206, not a job that starts and fails."""
    monkeypatch.setattr(
        routes.subsonic_helper, "get_artists_array_names", lambda: [])
    scheduler = _use_scheduler(monkeypatch, FakeScheduler())

    response = routes.ArtistTopTracksClass().get()

    assert response.status_code == 206
    assert scheduler.ran == []


def test_artist_top_tracks_reports_a_job_that_is_not_scheduled(
        monkeypatch):
    """Without a registered job the endpoint must say so, not answer 200."""
    monkeypatch.setattr(
        routes.subsonic_helper, "get_artists_array_names",
        lambda: ["Some Artist"])
    scheduler = _use_scheduler(monkeypatch, FakeScheduler())

    response = routes.ArtistTopTracksClass().get()

    assert response.status_code == 409
    body = _payload(response)
    assert body["status"] == "ko"
    assert "ARTIST_PLAYLIST_ENABLED" in body["message"]
    assert scheduler.ran == []


def test_artist_top_tracks_starts_a_scheduled_job(monkeypatch):
    """A registered job is started in the background and the call is a 200."""
    monkeypatch.setattr(
        routes.subsonic_helper, "get_artists_array_names",
        lambda: ["Some Artist"])
    scheduler = _use_scheduler(
        monkeypatch, FakeScheduler([constants.JOB_ATT_ID]))

    response = routes.ArtistTopTracksClass().get()

    assert response.status_code == 200
    assert _payload(response)["status"] == "ok"
    assert _wait_for(lambda: constants.JOB_ATT_ID in scheduler.ran)


@pytest.mark.parametrize("resource,job_id", [
    (routes.SavedTracksClass, constants.JOB_ST_ID),
    (routes.UserPlaylistsClass, constants.JOB_UP_ID),
])
def test_import_endpoints_report_a_job_that_is_not_scheduled(
        monkeypatch, resource, job_id):
    """The import jobs exist only after a scan: say so instead of lying."""
    scheduler = _use_scheduler(monkeypatch, FakeScheduler())

    response = resource().get()

    assert response.status_code == 409
    body = _payload(response)
    assert body["status"] == "ko"
    assert job_id in body["message"]
    assert scheduler.ran == []


@pytest.mark.parametrize("resource,job_id", [
    (routes.SavedTracksClass, constants.JOB_ST_ID),
    (routes.UserPlaylistsClass, constants.JOB_UP_ID),
])
def test_import_endpoints_start_a_scheduled_job(
        monkeypatch, resource, job_id):
    """A registered import job is started and the call is a 200."""
    scheduler = _use_scheduler(monkeypatch, FakeScheduler([job_id]))

    response = resource().get()

    assert response.status_code == 200
    assert _payload(response)["status"] == "ok"
    assert _wait_for(lambda: job_id in scheduler.ran)


def test_user_playlist_import_does_not_list_the_spotify_library(monkeypatch):
    """Starting the import must not paginate every user playlist first.

    The handler used to call count_user_playlists(0) and discard the result:
    one Spotify request per 50 playlists before the background job even started.
    """
    class _Spotipy:
        """Explodes if the handler talks to the playlist endpoints."""

        def current_user_playlists(self, **kwargs):
            """The import endpoint must not list playlists itself."""
            raise AssertionError('unexpected current_user_playlists call')

    monkeypatch.setattr(
        routes.generator.spotipy_helper, 'get_spotipy_client',
        lambda: _Spotipy())
    scheduler = _use_scheduler(
        monkeypatch, FakeScheduler([constants.JOB_UP_ID]))

    response = routes.UserPlaylistsClass().get()

    assert response.status_code == 200
    assert _wait_for(lambda: constants.JOB_UP_ID in scheduler.ran)


def test_a_job_removed_before_it_runs_is_logged_not_raised(
        monkeypatch, caplog):
    """A deleted playlist can unregister the job mid-request: log, don't crash."""
    from apscheduler.jobstores.base import JobLookupError

    _use_scheduler(
        monkeypatch, FakeScheduler(raises=JobLookupError("gone")))

    with caplog.at_level(logging.WARNING):
        routes.run_job_in_background(constants.JOB_ST_ID)
        assert _wait_for(
            lambda: "no longer registered" in caplog.text), caplog.text
