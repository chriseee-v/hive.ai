"""One-way sync: Hivedeck T3's local SQLite -> Postgres (read-only source).

The live T3 database is never opened for writing. A consistent snapshot is taken
with SQLite's online backup API, then every table is replaced in Postgres.
"""
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

SRC = Path(os.environ.get("T3_SQLITE", "/t3data/statev2.sqlite"))
SNAPSHOT = Path(os.environ.get("T3_SNAPSHOT", "/tmp/statev2.snapshot.sqlite"))
INTERVAL = int(os.environ.get("SYNC_INTERVAL", "300"))
DSN = {
    "host": os.environ.get("PG_HOST", "postgres"),
    "port": int(os.environ.get("PG_PORT", "5432")),
    "dbname": os.environ.get("PG_DB", "t3sync"),
    "user": os.environ.get("PG_USER", "t3sync"),
    "password": os.environ.get("PG_PASSWORD", "t3sync_dev_only"),
}
SCHEMA = os.environ.get("PG_SCHEMA", "public")
PREFIX = os.environ.get("PG_PREFIX", "t3_")


def log(message):
    print(f"[{datetime.now(timezone.utc).isoformat(timespec='seconds')}] {message}", flush=True)


def snapshot_source():
    if not SRC.is_file():
        raise FileNotFoundError(f"T3 SQLite not found at {SRC}")
    source = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True, timeout=5)
    try:
        target = sqlite3.connect(str(SNAPSHOT))
        source.backup(target)
        target.close()
    finally:
        source.close()


def tables(conn):
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [row[0] for row in rows]


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def main():
    log(f"starting sync: {SRC} -> {DSN['host']}:{DSN['port']}/{DSN['dbname']} every {INTERVAL}s")
    while True:
        started = time.time()
        try:
            snapshot_source()
            source = sqlite3.connect(f"file:{SNAPSHOT}?mode=ro", uri=True)
            names = tables(source)
            conn = psycopg2.connect(**DSN)
            try:
                with conn.cursor() as cur:
                    cur.execute(f"CREATE SCHEMA IF NOT EXISTS {quote_ident(SCHEMA)}")
                    synced = 0
                    for table in names:
                        cols = [row[1] for row in source.execute(f"PRAGMA table_info({quote_ident(table)})")]
                        if not cols:
                            continue
                        dest = SCHEMA + "." + quote_ident(PREFIX + table)
                        cur.execute(f"DROP TABLE IF EXISTS {dest}")
                        col_sql = ", ".join(f"{quote_ident(c)} TEXT" for c in cols)
                        cur.execute(f"CREATE TABLE {dest} ({col_sql})")
                        rows = source.execute(
                            "SELECT " + ", ".join(quote_ident(c) for c in cols) + " FROM " + quote_ident(table)
                        ).fetchall()
                        if rows:
                            placeholders = ", ".join(["%s"] * len(cols))
                            execute_values(cur, f"INSERT INTO {dest} VALUES %s", rows, template=f"({placeholders})")
                        synced += len(rows)
                    cur.execute(
                        f"CREATE TABLE IF NOT EXISTS {SCHEMA}.{quote_ident(PREFIX + 'sync_meta')} "
                        "(id TEXT PRIMARY KEY, last_sync TEXT, tables INTEGER, rows INTEGER)"
                    )
                    cur.execute(
                        f"INSERT INTO {SCHEMA}.{quote_ident(PREFIX + 'sync_meta')} VALUES (%s,%s,%s,%s) "
                        "ON CONFLICT (id) DO UPDATE SET last_sync=EXCLUDED.last_sync, "
                        "tables=EXCLUDED.tables, rows=EXCLUDED.rows",
                        ("latest", datetime.now(timezone.utc).isoformat(), len(names), synced),
                    )
                conn.commit()
                log(f"synced {len(names)} tables / {synced} rows in {time.time() - started:.1f}s")
            finally:
                conn.close()
            source.close()
        except Exception as exc:
            log(f"sync failed: {exc}")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
