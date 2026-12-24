"""Stops the whole test run before anything connects to a database that is not local."""

import pytest

from database import DATABASE_URL, is_local


def pytest_configure(config):
    if not is_local(DATABASE_URL):  # the address is not printed: it may hold a password
        pytest.exit("TEST_DATABASE_URL is not on localhost. The tests wipe the database.",
                    returncode=2)
