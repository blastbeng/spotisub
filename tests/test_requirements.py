"""Spotisub dependency pinning test"""
from pathlib import Path

_REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements.txt"
_SPECIFIERS = ("==", "~=", ">=", "<=", "!=", ">", "<")


def is_versioned(line):
    """Return True when a requirements line carries a version specifier"""
    for specifier in _SPECIFIERS:
        if specifier in line:
            return True
    return False


def test_every_requirement_is_versioned():
    """Rebuilding the same tag must install the same dependency versions"""
    unversioned = []
    for raw_line in _REQUIREMENTS.read_text().splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if line and not is_versioned(line):
            unversioned.append(line)
    assert unversioned == [], f"unpinned requirements: {unversioned}"
