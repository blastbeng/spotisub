"""Regression tests for the Flask-Login user loader.

`load_user` ran `User.query.get(...)`, the legacy SQLAlchemy 1.x Query API
that is deprecated in SQLAlchemy 2.0 and removed from the 2.x line. The loader
runs on every authenticated request, so the warning (and later the failure)
would hit every page. It now uses `Session.get`, the 2.0 API: the tests pin
that call shape without needing a real database.
"""
from spotisub import configuration_db
from spotisub.classes import User, load_user


class _RecordingSession:
    """Stand-in for a SQLAlchemy Session that records `get()` calls."""

    def __init__(self, result=None):
        self.result = result
        self.calls = []

    def get(self, model, ident):
        """Record the lookup and answer with the prepared result."""
        self.calls.append((model, ident))
        return self.result


def test_load_user_reads_through_session_get(monkeypatch):
    """The loader asks the session for the User row with an int id."""
    session = _RecordingSession(result='the-user')
    monkeypatch.setattr(configuration_db, 'session', session)

    assert load_user('42') == 'the-user'
    assert session.calls == [(User, 42)]


def test_load_user_returns_none_when_the_session_finds_nothing(monkeypatch):
    """A stale session id still resolves to None, which Flask-Login handles."""
    session = _RecordingSession(result=None)
    monkeypatch.setattr(configuration_db, 'session', session)

    assert load_user('999999') is None
    assert session.calls == [(User, 999999)]
