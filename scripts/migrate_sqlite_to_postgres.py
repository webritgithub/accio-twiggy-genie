"""Copy SQLite records into an empty PostgreSQL schema. No source rows are changed."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TABLES = {
    "auth_users": ("user_id", "password_hash", "password_salt", "created_at"),
    "auth_tokens": ("token_hash", "user_id", "expires_at", "created_at"),
    "profiles": ("user_id", "data", "created_at", "updated_at"),
    "carts": ("user_id", "data", "created_at", "updated_at"),
    "conversations": ("conversation_id", "user_id", "title", "created_at", "updated_at"),
    "messages": ("message_id", "conversation_id", "role", "content", "tool_calls", "created_at"),
    "previews": ("preview_id", "user_id", "status", "data", "created_at"),
    "orders": ("order_id", "user_id", "preview_id", "status", "data", "created_at"),
    "cart_change_previews": ("preview_id", "user_id", "status", "data", "created_at", "expires_at"),
}


def read_source(path):
    """Read a consistent snapshot and reject unexpected source columns."""
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as source:
        source.execute("BEGIN")
        source.row_factory = sqlite3.Row
        result = {}
        for table, columns in TABLES.items():
            actual = {row["name"] for row in source.execute(f"PRAGMA table_info({table})")}
            if actual != set(columns):
                raise ValueError("Unexpected source schema for " + table)
            fields = ", ".join(columns)
            if table == "messages":
                fields = "rowid AS sequence_no, " + fields
            result[table] = [dict(row) for row in source.execute(f"SELECT {fields} FROM {table}")]
        return result


def make_backup(source, backup):
    if source.resolve() == backup.resolve():
        raise ValueError("Backup must differ from the source.")
    backup.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation avoids overwriting an existing backup.
    with backup.open("xb"):
        pass
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as src:
        with sqlite3.connect(backup) as dst:
            src.backup(dst)


def transfer(records, url):
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row

    schema = (ROOT / "commerce_api/sql/001_initial.sql").read_text(encoding="utf-8")
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(2147483647, 12345)")
        conn.execute(schema, prepare=False)
        names = sql.SQL(", ").join(sql.Identifier(name) for name in TABLES)
        conn.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(names))
        for table in TABLES:
            count = conn.execute(
                sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table))
            ).fetchone()["n"]
            if count:
                raise ValueError("Destination contains records in " + table)

        for table, columns in TABLES.items():
            if table == "messages":
                columns = ("sequence_no",) + columns
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(table),
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(sql.Placeholder() for _ in columns),
            )
            with conn.cursor() as cursor:
                cursor.executemany(query, [tuple(row[c] for c in columns) for row in records[table]])

        conn.execute("""
            SELECT setval(pg_get_serial_sequence('messages', 'sequence_no'),
                          COALESCE(MAX(sequence_no), 1), COUNT(*) > 0)
            FROM messages
        """)
        for table, columns in TABLES.items():
            if table == "messages":
                columns = ("sequence_no",) + columns
            query = sql.SQL("SELECT {} FROM {}").format(
                sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(table)
            )
            actual = Counter(tuple(row[c] for c in columns) for row in conn.execute(query))
            expected = Counter(tuple(row[c] for c in columns) for row in records[table])
            if actual != expected:
                raise ValueError("Verification failed for " + table)
        # Connection context commits only after all tables have been verified.


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT / "data/twiggy.db")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    stage = "reading source"
    try:
        source = args.source.resolve()
        if not source.is_file():
            raise FileNotFoundError("Source database does not exist.")
        if args.apply:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = args.backup or ROOT / "backups" / ("twiggy-" + stamp + ".sqlite3")
            stage = "creating backup"
            make_backup(source, backup)
            print("Backup created:", backup)
            source = backup
        stage = "reading snapshot"
        records = read_source(source)
        for table, rows in records.items():
            print(table + ":", len(rows))
        if not args.apply:
            print("Dry run only. PostgreSQL was not contacted.")
            return
        from commerce_api.config import DATABASE_URL
        if not DATABASE_URL:
            raise ValueError("DATABASE_URL is required.")
        stage = "copying and verifying PostgreSQL records"
        transfer(records, DATABASE_URL)
        print("Migration committed and all copied rows verified.")
    except Exception as exc:
        print(f"Stopped during {stage} ({type(exc).__name__}). No destination rows were overwritten.",
              file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
