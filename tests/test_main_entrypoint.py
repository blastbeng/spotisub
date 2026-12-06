"""Regression tests for the Flask CLI/shell entry point.

`main.py` imported `User` from `spotisub.models`, a module that stopped
existing when the user model moved to `spotisub.classes`. `py_compile` only
checks syntax, the pylint gate runs with `--disable=import-error`, and no test
imported `main`, so nothing caught that `flask --app main shell` -- the command
the source-install documentation advertises -- died on
`ModuleNotFoundError: No module named 'spotisub.models'`.
"""
import main
from spotisub import configuration_db
from spotisub.classes import User


def test_shell_context_exposes_the_user_model_and_database():
    """The shell context offers the real User model and the Flask-SQLAlchemy db."""
    context = main.make_shell_context()
    assert context['User'] is User
    assert context['db'] is configuration_db


def test_entry_point_uses_the_existing_user_module():
    """`main` must import User from the module that actually declares it."""
    assert main.User is User
