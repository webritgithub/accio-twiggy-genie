"""Require an explicitly selected PostgreSQL test database."""
import os

import pytest

from commerce_api import database
from commerce_api.testing import isolated_database

# Tests must never fall back to the application's DATABASE_URL.
database.DATABASE_URL = ""


@pytest.fixture
def pg_database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")
    with isolated_database(url) as schema:
        yield schema
