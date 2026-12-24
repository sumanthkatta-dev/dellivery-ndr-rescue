"""The guard that keeps the tests off a real database."""

import pytest

from database import is_local


@pytest.mark.parametrize("url", [
    "postgresql://postgres:postgres@127.0.0.1:5433/ndr_test",
    "postgresql://u:p@localhost/db", "postgresql://u:p@[::1]:5432/db"])
def test_local(url):
    assert is_local(url)


@pytest.mark.parametrize("url", [
    "postgresql://u:p@db.example.com:5432/db", "postgresql://u:p@localhost.example.com/db",
    "postgresql://u:p@localhost/db?host=db.example.com",
    "postgresql://u:p@db.example.com,localhost/db", "postgresql://u:p@x@localhost/db",
    "postgresql:///db", ""])
def test_not_local(url):
    assert not is_local(url)
