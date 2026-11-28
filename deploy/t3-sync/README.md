# Hivedeck T3 — isolated chat/context store (free)

T3 is a Windows binary, so it must keep a small working SQLite file on the host:
`C:\projects\hivedeck.ai\.run\t3-code-command-centre\userdata\statev2.sqlite`.
This stack makes **Postgres the durable, Docker-isolated copy**.

```
docker compose -f deploy/t3-sync/docker-compose.yml up -d --build
docker compose -f deploy/t3-sync/docker-compose.yml logs -f sync
```

- `postgres` — `postgres:16-alpine`, data in named volume `t3_pg`. No host port is
  published, so it is reachable only from this compose network.
- `sync` — mounts the T3 userdata **read-only**, takes a consistent snapshot with
  SQLite's backup API, and replaces every table in Postgres every 300 s
  (`SYNC_INTERVAL` to change). It never writes to the live SQLite file.
- `restore` — one-shot: `docker compose -f deploy/t3-sync/docker-compose.yml run --rm restore`
  writes `restored/statev2.restored.sqlite`. To use it, stop T3 first, back up the
  live file, then replace it with the restored copy and restart T3.

Tables are stored as `t3_<name>` in schema `public`, with a `t3_sync_meta` row
holding the last sync time and row counts.

## Notes

- All images and packages are free (PostgreSQL, Python slim, psycopg2-binary).
- This is additive: nothing in the running T3 server or backend is changed.
- To stop: `docker compose -f deploy/t3-sync/docker-compose.yml down`
  (add `-v` to delete the Postgres volume — that destroys the synced history).
- Keep secrets out of chat text; the host file, Postgres volume and restored file
  are not encrypted at rest.
