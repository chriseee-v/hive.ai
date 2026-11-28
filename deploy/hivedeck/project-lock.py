import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

DB = Path(r"C:\projects\hivedeck.ai\.run\t3-code-command-centre\userdata\statev2.sqlite")
ALLOWED = r"c:\projects\hivedeck.ai"


def main():
    if not DB.is_file():
        return
    now = datetime.now(timezone.utc).isoformat()
    for attempt in range(3):
        try:
            conn = sqlite3.connect(str(DB), timeout=10)
            conn.execute("PRAGMA busy_timeout=5000")
            rows = conn.execute(
                "select project_id, title, workspace_root from projection_projects "
                "where deleted_at is null"
            ).fetchall()
            removed = []
            for project_id, title, root in rows:
                normalized = (root or "").replace("/", "\\").rstrip("\\").lower()
                if normalized != ALLOWED:
                    conn.execute(
                        "update projection_projects set deleted_at=? where project_id=?",
                        (now, project_id),
                    )
                    removed.append(f"{title} ({root})")
            conn.commit()
            conn.close()
            for item in removed:
                print(f"archived non-Hivedeck project: {item}", flush=True)
            return
        except sqlite3.Error as exc:
            if attempt == 2:
                print(f"lock failed: {exc}", file=sys.stderr, flush=True)
            time.sleep(1)


if __name__ == "__main__":
    main()
