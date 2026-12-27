"""Isolated PostgreSQL schemas for functional tests and local evaluations."""
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from commerce_api import database


@contextmanager
def isolated_database(url):
    """Use a new schema for the duration of a test run."""
    if not url:
        raise ValueError("TEST_DATABASE_URL is required for database tests.")
    if database._pool is not None:
        raise RuntimeError("Close the existing pool before entering a test database.")

    schema = "twiggy_test_" + uuid4().hex
    old_url = database.DATABASE_URL
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            database.DATABASE_URL = make_conninfo(url, options="-c search_path=" + schema)
            database.initialize_database()
            yield schema
        finally:
            database.close_pool()
            database.DATABASE_URL = old_url
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
