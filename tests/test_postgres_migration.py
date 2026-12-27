"""Exercise migration with synthetic SQLite and PostgreSQL records."""
from contextlib import closing
import importlib.util
import sqlite3

import pytest

from commerce_api import database

spec = importlib.util.spec_from_file_location("migration", "scripts/migrate_sqlite_to_postgres.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def test_migration_preserves_synthetic_rows(tmp_path, pg_database):
    source = tmp_path / "source.db"
    backup = tmp_path / "snapshot.db"
    values = {
        "auth_users": ("synthetic", "hash", "salt", "2025-01-01"),
        "auth_tokens": ("token-hash", "synthetic", "2099-01-01", "2025-01-01"),
        "profiles": ("synthetic", '{"diet":"veg"}', "2025-01-01", "2025-01-01"),
        "carts": ("synthetic", '{"items":[]}', "2025-01-01", "2025-01-01"),
        "conversations": ("chat", "synthetic", "Test", "2025-01-01", "2025-01-01"),
        "messages": ("message", "chat", "user", "Hello", None, "2025-01-01"),
        "previews": ("preview", "synthetic", "awaiting_confirmation", "{}", "2025-01-01"),
        "orders": ("order", "synthetic", "preview", "placed", "{}", "2025-01-01"),
        "cart_change_previews": ("change", "synthetic", "awaiting_confirmation", "{}",
                                 "2025-01-01", "2099-01-01"),
    }
    with closing(sqlite3.connect(source)) as conn:
        for table, columns in migration.TABLES.items():
            conn.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
            conn.execute(f"INSERT INTO {table} VALUES ({', '.join('?' for _ in columns)})",
                         values[table])
        conn.commit()
    migration.make_backup(source, backup)
    records = migration.read_source(backup)
    assert records == migration.read_source(source)
    migration.transfer(records, database.DATABASE_URL)
    with database.get_connection() as conn:
        assert conn.execute("SELECT data FROM profiles WHERE user_id = %s",
                            ("synthetic",)).fetchone()["data"] == '{"diet":"veg"}'
        assert conn.execute("SELECT sequence_no FROM messages").fetchone()["sequence_no"] == 1
    with pytest.raises(ValueError, match="Destination contains records"):
        migration.transfer(records, database.DATABASE_URL)
