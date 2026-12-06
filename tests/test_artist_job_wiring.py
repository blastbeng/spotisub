"""Regression tests for the artist playlist jobs in spotisub.generator.

Each artist interval job re-schedules itself after every run: it picks one
playlist row of its own type and passes the uuid as the next run's argument,
or removes itself when its schedule variable is "0".

The artist top-tracks job used to gate that block on ``ARTIST_GEN_SCHED``,
the interval of the (deprecated upstream, therefore often set to 0) artist
recommendation job, instead of its own ``ARTIST_TOP_GEN_SCHED``. Disabling
the dead recommendation interval therefore stopped the top-tracks playlists
after their first run, while the docs promise ``ARTIST_TOP_GEN_SCHED`` alone
controls them. The recommendation paths used to look up top-tracks playlist
rows as well, so they would have reused the wrong playlists.
"""
import pytest

from spotisub import constants, generator


class RecordingScheduler:
    """Stand-in scheduler that records the calls a job makes on itself."""

    def __init__(self, has_job=True):
        self._has_job = has_job
        self.removed = []
        self.modified = []
        self.added = []

    def get_job(self, id=None):  # pylint: disable=redefined-builtin
        """Report the job as registered (or not) without touching a real scheduler."""
        return object() if self._has_job else None

    def remove_job(self, id=None):  # pylint: disable=redefined-builtin
        """Record a removal."""
        self.removed.append(id)

    def modify_job(self, id=None, args=None):  # pylint: disable=redefined-builtin
        """Record a reschedule."""
        self.modified.append((id, args))

    def add_job(self, **kwargs):
        """Record a registration."""
        self.added.append(kwargs)


class PlaylistInfo:
    """Minimal playlist_info row as returned by the database layer."""

    uuid = "11111111-1111-1111-1111-111111111111"
    import_arg = "Some Artist"


@pytest.fixture
def scheduler(monkeypatch):
    """Swap the module-level scheduler for a recording one."""
    recorder = RecordingScheduler()
    monkeypatch.setattr(generator, "scheduler", recorder)
    monkeypatch.setattr(generator.subsonic_helper, "get_artists_array_names",
                        lambda: ["Some Artist"])
    return recorder


def test_top_tracks_reschedules_when_only_artist_gen_sched_is_disabled(monkeypatch,
                                                                     scheduler):
    """ARTIST_GEN_SCHED belongs to the recommendation job, not to top tracks."""
    monkeypatch.setenv(constants.ARTIST_GEN_SCHED, "0")
    monkeypatch.setenv(constants.ARTIST_TOP_GEN_SCHED, "6")
    monkeypatch.setattr(generator.database, "select_playlist_info_by_type",
                        lambda playlist_type: [PlaylistInfo()])

    generator.artist_top_tracks(PlaylistInfo.uuid)

    assert scheduler.removed == []
    assert scheduler.modified == [(constants.JOB_ATT_ID, [PlaylistInfo.uuid])]


def test_top_tracks_removes_itself_when_its_own_schedule_is_disabled(monkeypatch,
                                                                     scheduler):
    """ARTIST_TOP_GEN_SCHED=0 is the documented way to disable the job."""
    monkeypatch.setenv(constants.ARTIST_GEN_SCHED, "1")
    monkeypatch.setenv(constants.ARTIST_TOP_GEN_SCHED, "0")
    monkeypatch.setattr(generator.database, "select_playlist_info_by_type",
                        lambda playlist_type: [PlaylistInfo()])

    generator.artist_top_tracks(PlaylistInfo.uuid)

    assert scheduler.removed == [constants.JOB_ATT_ID]
    assert scheduler.modified == []


def test_init_artists_recommendations_selects_recommendation_playlists(monkeypatch,
                                                                       scheduler):
    """The recommendation job must reschedule on artist_recommendations rows."""
    monkeypatch.setenv(constants.ARTIST_GEN_SCHED, "4")
    requested = []

    def record_type(playlist_type):
        requested.append(playlist_type)
        return []

    monkeypatch.setattr(generator.database, "select_playlist_info_by_type",
                        record_type)

    generator.init_artists_recommendations()

    assert requested == [constants.JOB_AR_ID]


def test_recommendation_run_selects_recommendation_playlists(monkeypatch,
                                                             scheduler):
    """After a run the recommendation job must pick the next recommendation row."""
    monkeypatch.setenv(constants.ARTIST_GEN_SCHED, "4")
    monkeypatch.setattr(generator.database, "select_playlist_info_by_uuid",
                        lambda uuid: None)
    requested = []

    def record_type(playlist_type):
        requested.append(playlist_type)
        return []

    monkeypatch.setattr(generator.database, "select_playlist_info_by_type",
                        record_type)

    generator.show_recommendations_for_artist_run(PlaylistInfo.uuid)

    assert requested == [constants.JOB_AR_ID]


def test_reimport_all_artist_top_tracks_calls_the_job(monkeypatch):
    """The Reimport All path must call the top-tracks job by its real name.

    import_all_artists_top_tracks() called artist_top_tracks_run(), a name that
    does not exist, so every Reimport All with ARTIST_PLAYLIST_ENABLED=1 raised
    NameError and never reached the user-playlist import that follows it.
    """
    generator.database.create_playlist({
        'name': 'Some Artist - Top Tracks',
        'import_arg': 'Some Artist',
        'spotify_uri': 'spotify:artist:abc',
        'type': constants.JOB_ATT_ID,
        'prefix': 'Spotisub - ',
    })
    captured = []
    monkeypatch.setattr(generator, 'artist_top_tracks', captured.append)

    generator.import_all_artists_top_tracks()

    assert len(captured) == 1
