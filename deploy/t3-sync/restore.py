"""One-way restore: Postgres -> a NEW SQLite file. Never touches the live T3 DB.

Run with: docker compose -f deploy/t3-sync/docker-compose.yml run --rm restore
The restored file appears in deploy/t3-sync/restored/statev2.restored.sqlite.
"""
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

OUT = Path(os.environ.get("RESTORE_OUT", "/restore/statev2.restored.sqlite"))
DSN = {
    "host": os.environ.get("PG_HOST", "postgres"),
    "port": int(os.environ.get("PG_PORT", "5432")),
    "dbname": os.environ.get("PG_DB", "t3sync"),
    "user": os.environ.get("PG_USER", "t3sync"),
    "password": os.environ.get("PG_PASSWORD", "t3sync_dev_only"),
}
SCHEMA = os.environ.get("PG_SCHEMA", "public")
PREFIX = os.environ.get("PG_PREFIX", "t3_")


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def connect_with_retry(attempts=20, delay=1.5):
    for attempt in range(attempts):
        try:
            return psycopg2.connect(**DSN)
        except psycopg2.OperationalError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    conn = connect_with_retry()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema=%s AND table_name LIKE %s ORDER BY table_name",
                (SCHEMA, PREFIX + "%"),
            )
            names = [row[0] for row in cur.fetchall() if row[0] != PREFIX + "sync_meta"]
            target = sqlite3.connect(str(OUT))
            try:
                for name in names:
                    table = name[len(PREFIX):]
                    cur.execute(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position",
                        (SCHEMA, name),
                    )
                    cols = [row[0] for row in cur.fetchall()]
                    if not cols:
                        continue
                    target.execute(f"DROP TABLE IF EXISTS {quote_ident(table)}")
                    col_sql = ", ".join(f"{quote_ident(c)} TEXT" for c in cols)
                    target.execute(f"CREATE TABLE {quote_ident(table)} ({col_sql})")
                    cur.execute(
                        f"SELECT {', '.join(quote_ident(c) for c in cols)} FROM "
                        f"{quote_ident(SCHEMA)}.{quote_ident(name)}"
                    )
                    rows = cur.fetchall()
                    if rows:
                        placeholders = ", ".join(["?"] * len(cols))
                        target.executemany(
                            f"INSERT INTO {quote_ident(table)} VALUES ({placeholders})", rows
                        )
                target.commit()
                print(
                    f"[{datetime.now(timezone.utc).isoformat(timespec='seconds')}] "
                    f"restored {len(names)} tables to {OUT}"
                )
            finally:
                target.close()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
