"""Shared fixtures. Row-level test data stays inside the gitignored icu_project/output/ folder."""

import shutil
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1] / "icu_project"


@pytest.fixture(scope="session")
def scratch():
    """A scratch folder for row-level files, removed after the test session."""
    path = PROJECT / "output" / "test_tmp"
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(scope="session")
def site_dir(scratch):
    """The stand-in site: the demo with all five faults."""
    from make_site_data import build

    return build(scratch / "site")
