"""Which database the tests use. They wipe it, so it must be on this computer."""

import os
from urllib.parse import urlsplit

DATABASE_URL = os.getenv("TEST_DATABASE_URL",
                         "postgresql://postgres:postgres@127.0.0.1:5433/ndr_test")


def is_local(url: str) -> bool:
    parts = urlsplit(url)
    # A "?host=..." part or a list of hosts could point somewhere else, so both are refused.
    return (parts.hostname in ("localhost", "127.0.0.1", "::1") and not parts.query
            and "," not in parts.netloc and parts.netloc.count("@") <= 1)
